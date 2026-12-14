#!/usr/bin/env python3
# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Advisory Graph hooks: inject guidance and record native agent lifecycle facts."""
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# Runtime commands must leave the reviewed payload unchanged.
sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from library import document, resolve
from graph_platform import paths, private_directory, check_private, platform_name, file_target, native_journal


def override_root():
    """Match the watcher configuration without loading its runtime."""
    config, _ = paths()
    return Path(os.environ.get(
        "VEZRYN_GRAPH_LIBRARY", str(config.parent / "library"))).expanduser()

GITHUB_LINK = re.compile(
    r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/(?:issues|pull)/[1-9][0-9]*"
)


def record(event, payload):
    """Append only minimal identifiers; never store full prompts, tool responses or secrets."""
    try:
        journal = native_journal(ROOT)
        private_directory(journal.parent)
        entry = {"event": event, "at": datetime.now(timezone.utc).isoformat()}
        entry.update({k: v[:200] for k, v in payload.items()
                      if isinstance(v, str) and v})
        for k in ("issues", "prs"):
            if isinstance(payload.get(k), list):
                entry[k] = payload[k][:12]
        file_target(journal)
        if journal.exists() or journal.is_symlink():
            check_private(journal)
        fd = os.open(journal,
                     os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
        try:
            os.write(fd, (json.dumps(entry, separators=(",", ":")) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
    except (OSError, RuntimeError):
        pass  # Observation must never gate an engineering worker.


def context(kind, message):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": kind, "additionalContext": message,
    }}))


def returned_id(response, depth=0):
    """A name-only or prose response does not establish native identity."""
    if depth > 6:
        return ''
    if isinstance(response, str):
        try:
            return returned_id(json.loads(response), depth + 1)
        except (ValueError, RecursionError):
            return ''
    if isinstance(response, dict):
        if isinstance(response.get('agent_id'), str) and response['agent_id']:
            return response['agent_id']
        response = [response.get(k) for k in ('content', 'output', 'result', 'text')]
    if isinstance(response, list):
        ids = {returned_id(value, depth + 1) for value in response[:8]} - {''}
        if len(ids) == 1:
            return ids.pop()
    return ''


def assignment(event):
    # Keep the handler as selective as both native hook matchers.
    if event.get("tool_name") not in ("spawn_agent", "Agent", "collaborationspawn_agent",
                                      "collaboration.spawn_agent"):
        return
    args = event.get("tool_input", {})
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except ValueError:
            args = {}
    if not isinstance(args, dict):
        args = {}
    parts = [args.get("message", "")]
    if isinstance(args.get("items"), list):
        parts.extend(x.get("text", "") for x in args["items"] if isinstance(x, dict))
    prompt = "\n".join(x for x in parts if isinstance(x, str))
    urls = list(dict.fromkeys(m.group(0) for m in GITHUB_LINK.finditer(prompt)))
    call = event.get("tool_use_id")
    attempted = event.get("hook_event_name") == "PreToolUse"
    result = {
        "call_digest": hashlib.sha256(call.encode()).hexdigest() if isinstance(call, str) and call else "",
        "session_id": event.get("session_id", ""),
        "turn_id": event.get("turn_id", ""),
        "agent_id": "" if attempted else returned_id(event.get("tool_response")),
        "name": args.get("task_name", "") if isinstance(args.get("task_name"), str) else "",
        "model": args.get("model", "") if isinstance(args.get("model"), str) else "",
        "effort": args.get("reasoning_effort", "") if isinstance(args.get("reasoning_effort"), str) else "",
        "source_issue": next((u for u in urls if "/issues/" in u), ""),
        "issues": [u for u in urls if "/issues/" in u],
        "prs": [u for u in urls if "/pull/" in u],
    }
    record("spawn_attempted" if attempted else "spawned", result)


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            event = {}
    except (ValueError, UnicodeError):
        event = {}
    kind = event.get("hook_event_name")
    if kind == "SessionStart":
        record("session_started", {"session_id": event.get("session_id")})
        context(kind,
            "Recover the original task, claim, owner, exact source and delivery mode. "
            "Check actual remote effects before any retry. Assigned workers follow their "
            "packet and never start a backlog. Coordinators read AGENTS.md and run "
            "python3 watcher.py library --core after startup or context loss. Use "
            "library --read POLICY#topic and library --packet for selected guidance. "
            "Only read effective paths from library. Never restore a disabled original. "
            "Native and project instructions still apply.")
    elif kind == "SubagentStart":
        record("subagent_started", {k: event.get(k) for k in
            ("session_id", "turn_id", "agent_id", "agent_type", "model")})
        try:
            principles = document(resolve(ROOT, override_root()), "policies/ENGINEERING.md")
        except (OSError, ValueError, RuntimeError):
            principles = "ENGINEERING is disabled or unavailable. Resolve with the coordinator."
        if len(principles.encode("utf-8")) > 1100:
            principles = "See the complete effective ENGINEERING in the assignment packet."
        context(kind,
            "Use the original issue, selected guidance and agreed publication limit. "
            "If the packet is missing or conflicts, ask the coordinator. Do not select "
            "other work. Native and project instructions still apply. Never restore "
            "disabled guidance.\n\n" + principles)
    elif kind == "SubagentStop":
        record("subagent_stopped", {k: event.get(k) for k in
            ("session_id", "turn_id", "agent_id", "agent_type")})
        print("{}")
    elif kind in ("PreToolUse", "PostToolUse"):
        diagnostic = assignment(event)
        if diagnostic:
            context(kind, diagnostic)
        else:
            print("{}")
    else:
        print("{}")


if __name__ == "__main__":
    main()

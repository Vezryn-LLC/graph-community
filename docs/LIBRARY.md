# Default engineering library
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

Graph Community ships 25 playbooks, 15 skills and seven policies. Native
Codex reads these as Markdown instructions. A fresh install needs no user overrides to
route feature, bug, prototype, docs, research, integration, PR repair, validation
and recovery work. See [the complete inventory and review](GUIDANCE-REVIEW.md).

## First assignment

Use the [pinned Git runtime and separate work area](../QUICKSTART.md#prepare-for-native-work).
Qualify your GitHub and Codex tools and trusted hooks. Follow the
[foreground trial](../QUICKSTART.md#one-real-issue-only-after-native-hostaccount-authorization)
to create the lifecycle labels and enroll a repository you control. Check
the queue and effective instructions before the live command.

```sh
python3 -B watcher.py repo list
python3 -B watcher.py library
python3 -B watcher.py watch --once
```

`watch --once` is live and may create real engineering work. `ci/check.py` is the
accounts-free local check. Enrollment is empty by default and limits discovery,
not credential scope or termination of active workers. No account, worker
capability or model entitlement is included.

The coordinator reads the actual ready issue and all current ownership/dependency
context. [Routing examples](../policies/ROUTING_MATRIX.md) suggest one primary
playbook and only useful skills. [Model selection](../policies/MODEL_ROUTING.md)
respects the installed client's defaults and any
[pinned native profile](INFERENCE.md). Priority is urgency, not reasoning difficulty.
For example, a scoped feature normally uses `implement-and-deliver` and
`change-aware-verification`; an observed regression uses `diagnose-and-repair`.

The worker receives the complete original issue and **literal selected Markdown**,
implements in an isolated branch/worktree, verifies actual behavior and completes
the ordinary GitHub lifecycle. Read [delegation](../policies/DELEGATION.md).
Recommendations do not guarantee quality, concurrency or successful delivery.
Native/global/project instructions and the user's authority remain applicable.

## Read and delegate

The following commands only read local files. They never consult an issue
or start a worker. The Linux, macOS and Windows commands listed in the
[quickstart](../QUICKSTART.md) also forward these library options.

```sh
python3 -B watcher.py library --core
python3 -B watcher.py library --read ISSUE_LIFECYCLE#parent-delivery
python3 -B watcher.py library --read DELEGATION#interruption-and-handoff
python3 -B watcher.py library --read CREATIVE_ROUTING
python3 -B watcher.py library --packet https://github.com/example/project/issues/7 staged implement-and-deliver change-aware-verification
```

The core reads six standing policies, lists conditional topics and names
the available methods. Creative routing is read only when relevant.
Use `--read POLICY` for the whole policy. A replacement is read in full
unless it has a single standalone `<!-- graph-on-demand -->` line outside
a fenced code block. Text before the marker stays in the core. Start
each topic with a unique `## Heading`. Lowercase the heading and join
words with hyphens to name it. Duplicate headings, multiple markers or
unassigned conditional text require inspecting the whole effective policy.
Never retrieve a disabled default to fill a missing topic.

For a large outcome read the effective `plan-large-delivery` playbook.
Verify current dependencies before qualifying the next useful child.
For example, if an interface is delivered but installation still fails,
reproduce that failure and scope the next child to restoring the install.
Keep other independent work moving. On restart inspect the same claim,
worker and PR before deciding whether anything needs to run again.

To send a worker to a different repository choose the actual issue URL,
delivery mode, one playbook and optionally skill names. The modes are
`at-merge`, `draft-only`, `staged`, `evidence-only` and `contribution`.
Check the matching DELEGATION topic against the owner's request. A new
DELEGATION replacement needs topics named `worker-instructions`, the chosen
mode and, for a primary worker, `worker-closeout`. Missing terms stop
packet rendering. If an older replacement supplies sufficient instructions
in another format, use its actual text directly within user authority.

**Keep the packet private.** It includes the issue URL, those effective
topics and the literal ENGINEERING, selected playbook and skill files with
their paths and SHA-256 digests. Selected bodies retain UTF-8 bytes and line
endings. The output has section separators and a final newline. It can
include sensitive local guidance. Pass the complete insert privately along
with the original task or access, target instructions, approved base, owner,
exact source, expected result and constraints. Never post it on a PR.
A missing, empty or unreadable selected file fails before output.

## Overrides and disable markers

The default override root is `library/` beside the selected repository config;
normally `~/.config/graph-community/library/`. `VEZRYN_GRAPH_CONFIG` selects the
config file; `VEZRYN_GRAPH_LIBRARY` explicitly selects a different library root.
Platform-specific defaults are in [PLATFORMS.md](../PLATFORMS.md). The historical
`VEZRYN_GRAPH_*` environment variable names remain compatibility inputs.

Only these shapes are read: `policies/*.md`, `playbooks/*.md`,
`skills/*/SKILL.md`. A local file at the same relative path completely replaces
its default; it is not a patch or merged prompt. New names add local guidance.

```sh
mkdir -p ~/.config/graph-community/library/playbooks
# Write your complete local replacement to this path:
$EDITOR ~/.config/graph-community/library/playbooks/implement-and-deliver.md
# Or hide an optional default (or its replacement):
touch ~/.config/graph-community/library/playbooks/rapid-prototype.md.disabled
python3 -B watcher.py library
```

Precedence is `.disabled` marker > local file > bundled file. Marker contents
are irrelevant. Delete the marker to re-enable; remove a replacement to restore
the default. Recommendations cannot resurrect disabled files. If missing
essential guidance prevents safe work, Codex explains and defers that assignment.
A library marker cannot erase standing instructions already supplied by Codex.

To see why an entry is present or absent, use the opt-in local explanation:

```sh
python3 -B watcher.py library --explain
```

This read-only JSON reports `bundled`, `overridden` (including local-only names),
`disabled`, or `missing` for each discovered logical entry. It reports a missing
override directory separately from a `.disabled` marker; a fresh installation
normally has no override directory. Invalid override locations/files and broken
marker symlinks receive diagnostics. Absolute paths and Markdown contents are
omitted. For example, a replacement plus its marker is reported as `disabled`;
removing the marker changes it to `overridden`, and removing the replacement
restores `bundled`.

A valid file symlink can supply a replacement. **Upgrade change** — a
broken replacement now makes that entry missing, and a dangling marker
still disables it. Previously either could silently restore a bundled file.
Repair or intentionally remove the broken link before expecting that entry
to return. Invalid override directories also withhold affected entries.
`override_symlink` identifies
a local symlink without exposing its target. `missing` means a discovered entry
has no effective regular file (for example, a directory named like a Markdown
file), not that an unknown name was disabled. An inspection error is reported as
`library_inspection_unavailable`, without exception text or partial conclusions.
This view does not validate Markdown content, grant permissions or change routing.
The ordinary `library` command and coordinator retain the path inventory format.

Each command resolves the current files. The coordinator prompt includes
effective paths. Session hooks point to the core and packet tools. Worker
hooks include short effective engineering text or direct the worker to
the complete packet when it exceeds the hook budget. Hooks are advisory. Drain existing work before
changing effective guidance and restart the watcher to record its new digest.
Check `graph version --json` in the service environment. Graph does not write
user overrides, install these skills globally or change Codex settings. Use
the reviewed manual installation process for runtime replacements. Preserve overrides, config and in-flight ownership during replacement.

## Verification limits

`python3 -B ci/check.py` verifies the positive payload allowlist, manifest bytes
and modes, known private-data markers, independent Git roots when Git metadata is
present, local documentation links and existing accounts-free primitive checks.
It also runs `ci/test_library.py`: a fresh synthetic home, replacement/disable
precedence, installation replacement preserving overrides, custom roots and
literal selected guidance through the launcher to a fake client process.
The tests exercise the local hook script, packet bytes, conditional topics
and all delivery boundaries. Substituted executable discovery and synthetic
events do not qualify native binary detection, model judgment, account access,
trusted hook delivery or a live GitHub task.

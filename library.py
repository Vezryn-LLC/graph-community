# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Resolve Markdown guidance paths; Codex owns selection and execution."""
import hashlib
import json
import re
from pathlib import Path

PATTERNS = ("policies/*.md", "playbooks/*.md", "skills/*/SKILL.md")


def present(path):
    """A dangling link still expresses local intent. Other errors stay unknown."""
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def resolve(root: Path, overrides: Path) -> dict[str, Path]:
    """Inspect each override directly, even if a directory glob omitted it."""
    names = {path.relative_to(base).as_posix()
             for base in (root, overrides) for pattern in PATTERNS for path in base.glob(pattern)}
    entries = {}
    for key in sorted(names):
        local = overrides / key
        try:
            # A broken section directory can hide overrides and disable markers.
            directories = [overrides, local.parent]
            if key.startswith('skills/'):
                directories.append(overrides / 'skills')
            if any(present(path) and not path.is_dir() for path in directories):
                continue
            if present(overrides / (key + '.disabled')):
                continue
            selected = local if present(local) else root / key
            if selected.is_file():
                entries[key] = selected.resolve(strict=True)
        except (OSError, RuntimeError):
            # Uncertain entries stay absent from the effective inventory.
            continue
    return entries


def explain(root: Path, overrides: Path) -> dict:
    """Explain existing resolution without reading Markdown or disclosing paths."""
    def location(path):
        if path.is_dir():
            return "available"
        return "invalid" if path.exists() or path.is_symlink() else "missing"

    try:
        roots = {"bundled_root": location(root), "override_root": location(overrides)}
        effective = resolve(root, overrides)
        names = set(effective)
        for base in (root, overrides):
            for pattern in PATTERNS:
                names.update(path.relative_to(base).as_posix() for path in base.glob(pattern))
        for pattern in PATTERNS:
            names.update(path.relative_to(overrides).as_posix().removesuffix(".disabled")
                         for path in overrides.glob(pattern + ".disabled"))
        entries = []
        for name in sorted(names):
            local = overrides / name
            marker = overrides / (name + ".disabled")
            diagnostics = []
            if (local.exists() or local.is_symlink()) and not local.is_file():
                diagnostics.append("invalid_override_file")
            if marker.is_symlink() and not marker.exists():
                diagnostics.append("broken_disable_marker")
            if marker.is_symlink() or marker.exists():
                provenance = "disabled"
            elif name not in effective:
                provenance = "missing"
            else:
                provenance = "overridden" if local.is_file() else "bundled"
            entries.append({"name": name, "provenance": provenance,
                            "override_symlink": local.is_symlink(), "diagnostics": diagnostics})
        return {"version": 1, **roots, "entries": entries}
    except (OSError, RuntimeError, ValueError):
        # Exception text may contain private absolute paths; keep it local.
        return {"version": 1, "diagnostic": "library_inspection_unavailable",
                "entries": []}


def instructions(root: Path, overrides: Path) -> str:
    entries = resolve(root, overrides)
    lines = [
        "Effective Markdown library (logical name => file path):",
        "This inventory is authoritative for guidance references, including references",
        "inside AGENTS.md and the Markdown. Read required coordinator policies before",
        "coordinator work; domain policies such as CREATIVE_ROUTING apply only to",
        "relevant objectives. Use these effective paths, not bundled fallbacks, before",
        "assigning work. Select one available playbook and only useful available skills;",
        "read their actual files and pass their literal contents to the native worker.",
        "A missing logical name is disabled or unavailable: do not load its bundled",
        "counterpart or substitute a disabled default. Explain a material missing policy",
        "or playbook and defer work if you cannot safely proceed. Local target-repository",
        "instructions and the user's authorization still apply. This library grants no",
        "additional permissions. Native/global AGENTS.md remains independently applicable:",
        "a disabled marker cannot remove instructions already supplied by Codex.",
        "Paths are JSON strings, not shell commands.",
    ]
    lines.extend(f"- {name} => {json.dumps(str(path))}" for name, path in entries.items())
    return "\n".join(lines) + "\n"


# A replacement is a whole document unless it explicitly declares topics.
STANDING = ('ISSUE_SELECTION', 'ISSUE_LIFECYCLE', 'MODEL_ROUTING',
            'ROUTING_MATRIX', 'DELEGATION', 'ENGINEERING')
MODES = ('at-merge', 'draft-only', 'staged', 'evidence-only', 'contribution')


def add_options(parser):
    options = parser.add_mutually_exclusive_group()
    options.add_argument('--explain', action='store_true', help='Provenance JSON without paths or contents')
    options.add_argument('--core', action='store_true', help='Standing guidance and available methods')
    options.add_argument('--read', metavar='POLICY[#topic]', help='One effective policy or topic')
    options.add_argument('--packet', nargs='+', metavar='ARG',
                         help='Private insert for ISSUE_URL DELIVERY PLAYBOOK [SKILL ...]')


def document(entries, key):
    if key not in entries:
        raise ValueError(f'Guidance disabled or missing: {key}')
    try:
        body = entries[key].read_bytes().decode('utf-8')
    except (OSError, UnicodeError):
        raise ValueError(f'Cannot read UTF-8 guidance: {key}') from None
    if not body.strip():
        raise ValueError(f'Empty guidance: {key}')
    return body


def sections(body):
    """Split only at a standalone marker and level-two headings outside fences."""
    core, topics = [], {}
    current = core
    fence = None
    for line in body.splitlines(keepends=True):
        if fence:
            closing = line.rstrip()
            if re.fullmatch(r' {0,3}' + fence + fence[0] + '*', closing):
                fence = None
        elif match := re.match(r'^ {0,3}(`{3,}|~{3,})', line):
            fence = match[1]
        elif line.rstrip() == '<!-- graph-on-demand -->':
            if current is not core:
                raise ValueError('Multiple guidance markers. Read the entire effective policy.')
            current = None
            continue
        elif current is not core and line.startswith('## '):
            slug = '-'.join(line[3:].lower().split())
            if not slug or slug in topics:
                raise ValueError('Empty or duplicate topic. Read the entire effective policy.')
            current = topics[slug] = []
        if current is None:
            if line.strip():
                raise ValueError('Expected a topic heading after the guidance marker.')
            continue
        current.append(line)
    if current is None:
        raise ValueError('Missing topics after the guidance marker.')
    return ''.join(core), {slug: ''.join(lines) for slug, lines in topics.items()}


def topic(topics, slug):
    if slug not in topics or not topics[slug].partition("\n")[2].strip():
        raise ValueError(f'Unavailable topic: {slug}. Inspect the entire effective policy.')
    return topics[slug]


def core(entries):
    parts = ['Read details with library --read POLICY#topic. Use only the effective guidance.']
    for policy in STANDING:
        standing, topics = sections(document(entries, f'policies/{policy}.md'))
        parts.append(standing)
        if topics:
            parts.append(f'{policy} topics: ' + ', '.join(topics))
    for family in ('policies', 'playbooks', 'skills'):
        names = [key.split('/')[1] if family == 'skills' else Path(key).stem
                 for key in entries if key.startswith(family + '/')]
        parts.append(f'Available {family}: ' + ', '.join(names))
    return '\n\n'.join(parts)


def packet(entries, args):
    """Use one effective delegation document for every role and delivery instruction."""
    if len(args) < 3 or args[1] not in MODES:
        raise ValueError('Expected ISSUE_URL DELIVERY PLAYBOOK [SKILL ...]. Choose ' + ', '.join(MODES))
    issue, mode, playbook, *skills = args
    if not re.fullmatch(r'https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+/issues/[1-9][0-9]*', issue):
        raise ValueError('Expected a full GitHub issue URL.')
    _, topics = sections(document(entries, 'policies/DELEGATION.md'))
    parts = [issue, topic(topics, 'worker-instructions'), topic(topics, mode)]
    if mode != 'contribution':
        parts.append(topic(topics, 'worker-closeout'))
    keys = ['policies/ENGINEERING.md', f'playbooks/{playbook}.md']
    keys.extend(f'skills/{skill}/SKILL.md' for skill in dict.fromkeys(skills))
    for key in keys:
        body = document(entries, key)
        digest = hashlib.sha256(body.encode('utf-8')).hexdigest()
        parts.append(f'## {key} · {json.dumps(str(entries[key]))} · sha256:{digest}\n\n{body}')
    return '\n\n'.join(parts)


def render(root, overrides, args):
    if args.explain:
        return json.dumps(explain(root, overrides), indent=2)
    if args.core or args.read is not None or args.packet:
        entries = resolve(root, overrides)
        if args.core:
            return core(entries)
        if args.packet:
            return packet(entries, args.packet)
        policy, separator, slug = args.read.partition('#')
        body = document(entries, f'policies/{policy}.md')
        return topic(sections(body)[1], slug) if separator else body
    return instructions(root, overrides)

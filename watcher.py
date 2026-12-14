#!/usr/bin/env python3
# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Tiny GitHub watcher that wakes one native Codex coordinator."""
from __future__ import annotations

import argparse
import calendar
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import platform as host_platform
import re
import stat
import subprocess
import sys
import time
import tomllib
import uuid

# Runtime commands must leave the reviewed payload unchanged.
sys.dont_write_bytecode = True
import inference
import reporting
import recovery as custody

import graph_platform as platform

import library as methods

ROOT = Path(__file__).resolve().parent
CONFIG, STATE = platform.paths()
STOP_REQUEST = STATE / "stop-request"
REF = re.compile(r"(?:https://github\.com/)?([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)(?:#|/issues/)([0-9]+)")
PR_REF = re.compile(r"https://github\.com/([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)/pull/([0-9]+)")
REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]+\Z")


def doctor() -> dict:
    """Inspect local prerequisites only; never execute tools or prepare state."""
    capabilities = platform.capabilities()
    try:
        launcher = platform.executable('codex')
        if platform.platform_name() == 'windows':
            with Path(launcher).open('rb') as file:
                if file.read(2) != b'MZ':
                    raise ValueError('Not a native Windows executable')
        native = {'status': 'available', 'diagnostic': 'Native launcher resolved; not executed or authenticated'}
    except (OSError, ValueError, RuntimeError):
        native = {'status': 'unavailable', 'diagnostic': 'Put a supported native Codex executable on PATH; script wrappers may be unsupported'}

    try:
        repos = read_enrollment()
        config = {'status': 'available', 'repository_count': len(repos)}
    except FileNotFoundError:
        config = {'status': 'not_configured', 'repository_count': None,
                  'diagnostic': 'No readable configuration found; no enrollment created'}
    except (OSError, ValueError, RuntimeError):
        config = {'status': 'unknown', 'repository_count': None,
                  'diagnostic': 'Configuration unreadable, unsafe or invalid; contents withheld'}

    try:
        overrides = Path(os.environ.get('VEZRYN_GRAPH_LIBRARY', str(CONFIG.parent / 'library'))).expanduser()
        if (overrides.exists() or overrides.is_symlink()) and not overrides.is_dir():
            raise ValueError('Override location is not a directory')
        effective = methods.resolve(ROOT, overrides)
        required = methods.STANDING
        readable = {name for name, path in effective.items() if path.is_file() and os.access(path, os.R_OK)}
        library = {'status': 'available' if len(readable) == len(effective) else 'unavailable',
                   'effective_entries': len(effective), 'readable_entries': len(readable),
                   'required_policies': {name: f'policies/{name}.md' in readable for name in required},
                   'overrides': 'present' if overrides.is_dir() else 'absent (bundled guidance applies)'}
        if not all(library['required_policies'].values()):
            library['status'] = 'unavailable'
    except (OSError, ValueError, RuntimeError):
        library = {'status': 'unknown', 'diagnostic': 'Effective library unavailable; inspect local override configuration privately'}

    return {'schema_version': 1,
            'python': {'version': host_platform.python_version(), 'supported': sys.version_info >= (3, 11)},
            'os': {'name': capabilities['platform'], 'release': host_platform.release()},
            'prerequisites': {name: capabilities['prerequisites'][name] for name in ('git', 'gh', 'codex')},
            'native_codex': native, 'configuration': config, 'library': library,
            'platform': capabilities,
            'limits': 'Local read-only preflight; authentication, permissions, trusted hooks, worker delivery and native-host qualification NOT checked'}


def print_doctor(as_json=False):
    report = doctor()
    if as_json:
        print(json.dumps(report, indent=2))
        return
    print(f"Python {report['python']['version']} | OS {report['os']['name']} {report['os']['release']}")
    for name, found in report['prerequisites'].items():
        print(f"{name}: {'found on PATH' if found else 'missing from PATH'}")
    print(f"Codex native launcher: {report['native_codex']['status']} — {report['native_codex']['diagnostic']}")
    config = report['configuration']
    print(f"Configuration: {config['status']} | repository count: {config['repository_count']}")
    if 'diagnostic' in config:
        print(config['diagnostic'])
    print('Effective library: ' + json.dumps(report['library']))
    print('Platform qualification: ' + report['platform']['qualification'])
    for name, value in report['platform']['capabilities'].items():
        print(f"  {name}: {'available' if value['available'] else 'unavailable'}" +
              (f" — {value['diagnostic']}" if value['diagnostic'] else ''))
    print(report['limits'])


def validate_repo(name: str) -> str:
    if not isinstance(name, str) or not REPO.fullmatch(name) or name.split('/')[1] in ('.', '..'):
        raise ValueError("Repository must be owner/name, e.g. example/project")
    return name


BINDING_FIELDS = ('name', 'full_name', 'owner', 'repository_id', 'database_id', 'bound_at', 'origin')


def valid_identity(binding):
    full = binding.get('full_name')
    return (isinstance(full, str) and REPO.fullmatch(full)
            and full.split('/')[1] not in ('.', '..')
            and isinstance(binding.get('owner'), str)
            and binding['owner'].lower() == full.split('/')[0].lower()
            and type(binding.get('database_id')) is int and binding['database_id'] > 0
            and isinstance(binding.get('repository_id'), str) and bool(binding['repository_id'])
            and binding['repository_id'].isascii() and binding['repository_id'].isprintable()
            and not any(c.isspace() for c in binding['repository_id']))


def enrollment_name(entry):
    if isinstance(entry, str):
        return validate_repo(entry)
    if (not isinstance(entry, dict) or set(entry) != set(BINDING_FIELDS)
            or not valid_identity(entry) or not isinstance(entry['bound_at'], str)
            or not entry['bound_at'].strip() or not entry['bound_at'].isascii()
            or not entry['bound_at'].isprintable() or entry['origin'] not in ('enrollment', 'readback')):
        raise ValueError('Invalid repository binding')
    return validate_repo(entry['name'])


def validate_entries(entries):
    if not isinstance(entries, list):
        raise ValueError('Invalid enrollment list')
    if len({enrollment_name(item).lower() for item in entries}) != len(entries):
        raise ValueError('Duplicate repository enrollment')
    bindings = [item for item in entries if isinstance(item, dict)]
    for key in ('database_id', 'repository_id'):
        if len({item[key] for item in bindings}) != len(bindings):
            raise ValueError('Duplicate repository identity. Check existing bindings for a rename.')
    return entries


def read_enrollment():
    if platform.platform_name() == 'macos':
        platform.check_private(CONFIG)
    with platform.private_read(CONFIG) as file:
        data = tomllib.load(file)
    if data.keys() - {'repositories'}:
        raise ValueError('Unknown enrollment fields. Preserve this configuration and check its format.')
    return validate_entries(data.get('repositories', []))


def enrollment_entries():
    try:
        CONFIG.lstat()
    except FileNotFoundError:
        return []
    return read_enrollment()


def enrolled() -> list[str]:
    return [enrollment_name(entry) for entry in enrollment_entries()]


def save(repos: list) -> None:
    validate_entries(repos)
    platform.require("private_state")
    platform.private_directory(CONFIG.parent)
    tmp = CONFIG.with_name(CONFIG.name + f".{os.getpid()}.tmp")
    platform.file_target(CONFIG)
    platform.file_target(tmp)
    created = False
    try:
        with tmp.open("x", encoding="utf-8") as file:
            created = True
            platform.file_permissions(tmp)
            file.write("repositories = [\n")
            for repo in repos:
                if isinstance(repo, str):
                    row = json.dumps(repo)
                else:
                    row = '{' + ', '.join(f'{k} = {json.dumps(repo[k])}' for k in BINDING_FIELDS) + '}'
                file.write(f"  {row},\n")
            file.write("]\n")
        if tmp.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('Enrollment exceeds the private reader limit')
        os.replace(tmp, CONFIG)
    finally:
        if created:
            tmp.unlink(missing_ok=True)


def manage(action: str, repo: str | None) -> None:
    if action == "list":
        current = enrolled()
        print("\n".join(current) if current else "(no enrolled repositories)")
        return
    assert repo is not None
    validate_repo(repo)
    platform.private_directory(CONFIG.parent)
    # Keep a stable lock inode beside the config: replacing/deleting the lock
    # would let another editor acquire different ownership during this write.
    with platform.open_lock(CONFIG.with_name(CONFIG.name + ".lock")) as lock:
        try:
            platform.lock_exclusive(lock)
        except BlockingIOError as error:
            raise RuntimeError("Enrollment is being edited; retry the repo command after the other editor finishes") from error
        current = enrollment_entries()
        matches = {enrollment_name(item).lower(): i for i, item in enumerate(current)}
        index = matches.get(repo.lower())
        if action == 'revoke':
            if index is None:
                print(f'Not enrolled: {repo}')
                return
            current.pop(index)
        elif action == 'add' and index is not None:
            status, detail = admission_check(current[index])
            if status != 'verified':
                raise ValueError(f'Identity {status}. {detail}')
            print(f'Already enrolled: {repo}')
            return
        else:
            if action == 'bind' and index is None:
                raise ValueError(f'{repo} is not enrolled. Use repo add to enroll a new repository.')
            previous = current[index] if index is not None else None
            live, status = lookup_identity(repo)
            if live is None:
                raise ValueError(f'Cannot verify repository identity ({status}). Check gh access and retry.')
            if isinstance(previous, dict):
                if not same_repository(previous, live):
                    raise ValueError('Repository identity changed. Preserve the original binding and reconcile ownership.')
                if live['full_name'].lower() == previous['name'].lower() == previous['full_name'].lower():
                    print(f'Binding verified: {repo}')
                    return
            elif live['full_name'].lower() != repo.lower():
                raise ValueError('Name redirects elsewhere. Verify the canonical repository before enrolling it.')
            binding = dict(live, name=live['full_name'],
                           origin='enrollment' if action == 'add' else 'readback',
                           bound_at=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
            if index is None:
                current.append(binding)
            else:
                current[index] = binding
            repo = binding['name']
            if isinstance(previous, dict):
                save_rename(current, previous['name'], repo)
                print(f'Reconciled: {previous["name"]} -> {repo}')
                return
        save(current)
    print(f"{action}: {repo} ({len(current)} enrolled)")


def save_rename(entries, old, new):
    """Do not detach a name-keyed assignment from its identity during a move."""
    platform.private_directory(STATE)
    with platform.open_lock(STATE / 'watcher.lock') as lock:
        try:
            platform.lock_exclusive(lock)
        except BlockingIOError as error:
            raise RuntimeError('Drain the watcher before reconciling a rename') from error
        state = load_run_state()
        names = {old.lower(), new.lower()}
        if (state.get('hold') or state.get('pending') or state.get('recovery_checks')
                or state.get('recovery_refs') or any(reference(k)[0] in names for k in state['issues'])):
            raise RuntimeError('Preserve both names and reconcile outstanding assignments before renaming')
        save(entries)


def lookup_identity(repo):
    data, status = repo_read(f'repos/{repo}')
    if status != 'available':
        return None, status
    if isinstance(data, dict) and isinstance(data.get('owner'), dict):
        identity = dict(owner=data['owner'].get('login'), full_name=data.get('full_name'),
                        database_id=data.get('id'), repository_id=data.get('node_id'))
        if valid_identity(identity):
            return identity, status
    return None, 'invalid_response'


def same_repository(saved, live):
    return all(saved[key] == live[key] for key in ('database_id', 'repository_id'))


def admission_check(entry):
    repo = enrollment_name(entry)
    if isinstance(entry, str):
        return 'unbound', f'Confirm the current owner and repository before running repo bind {repo}'
    live, status = lookup_identity(repo)
    if live is None:
        return 'unavailable', f'Identity read failed ({status}). Check gh access and retry.'
    if not same_repository(entry, live):
        return 'rebound', 'Repository IDs changed. Preserve the binding and reconcile ownership before re-enrolling.'
    if live['full_name'].lower() != repo.lower() or entry['full_name'].lower() != repo.lower():
        return 'renamed', f"Verify the move to {live['full_name']} before running repo bind {repo}"
    return 'verified', 'Identity verified'


def verified_scope(previous=None):
    """Keep failed identity checks separate from explicit revocations."""
    verified, held = {}, set()
    for entry in enrollment_entries():
        repo = enrollment_name(entry)
        if previous is not None and repo not in previous:
            held.add(repo.lower())
            continue
        if previous is not None and previous[repo] != entry:
            status, detail = 'changed', 'Enrollment changed during discovery. Recheck on the next scan.'
        else:
            status, detail = admission_check(entry)
        if status == 'verified':
            verified[repo] = entry
        else:
            held.add(repo.lower())
            print(f'{repo}: identity {status}. {detail}', file=sys.stderr, flush=True)
    # A revoke or rebind can finish while gh is waiting on a remote read.
    current = {enrollment_name(entry): entry for entry in enrollment_entries()}
    for repo in list(verified):
        if current.get(repo) != verified[repo]:
            del verified[repo]
            held.add(repo.lower())
    return verified, held


LIFECYCLE_LABELS = ('status:ready', 'status:in-progress', 'status:awaiting-merge', 'status:blocked')

REPO_LIMITATIONS = {
    'archived': 'Archived repositories are read-only and cannot host ordinary issue work; unarchive the repository in its settings or choose another maintained repository.',
    'disabled': 'Disabled repositories cannot host ordinary issue work; restore the repository or choose another maintained repository.',
    'issues_disabled': 'This repository has issues disabled and cannot host ordinary issue work; enable issues in repository settings or choose another maintained repository.',
}


def repo_read(endpoint):
    """Explicit GET through the existing gh integration; errors never escape raw."""
    try:
        return github('api', '--method', 'GET', endpoint), 'available'
    except subprocess.CalledProcessError as error:
        text = str(error.stderr or '').lower()
        if 'rate limit' in text or 'http 429' in text:
            status = 'rate_limited'
        elif 'http 401' in text or 'http 403' in text:
            status = 'access_denied'
        elif 'http 404' in text:
            status = 'unavailable_or_not_found'
        else:
            status = 'unavailable'
        return None, status
    except subprocess.TimeoutExpired:
        return None, 'timeout'
    except (OSError, ValueError, RuntimeError):
        return None, 'unavailable'


def repo_check_report(repository=None):
    report = {'schema_version': 1, 'source': 'Authenticated GitHub gh api GET',
              'complete': True, 'repositories': [],
              'limits': 'Read snapshot only; successful reads do not establish write/merge authority or issue eligibility. No enrollment, label changes or dispatch.'}
    try:
        repos = [validate_repo(repository)] if repository is not None else enrolled()
        report['targets'] = 'explicit' if repository is not None else 'enrolled'
    except (OSError, ValueError, RuntimeError):
        report.update(complete=False, diagnostic='Repository target or enrollment unavailable, unsafe or invalid; inspect privately')
        repos = []
    for repo in repos:
        entry = {'repository': repo, 'metadata': {'status': 'unavailable'},
                 'label_read': {'status': 'unavailable'},
                 'labels': {label: 'unknown' for label in LIFECYCLE_LABELS}}
        metadata, status = repo_read(f'repos/{repo}')
        if status == 'available':
            if (not isinstance(metadata, dict) or not isinstance(metadata.get('full_name'), str)
                    or not REPO.fullmatch(metadata['full_name'])
                    or metadata['full_name'].lower() != repo.lower()
                    or not all(type(metadata.get(key)) is bool for key in ('private', 'archived', 'disabled', 'has_issues'))):
                status = 'invalid_response'
            else:
                entry['metadata'].update({key: metadata[key] for key in ('full_name', 'private', 'archived', 'disabled', 'has_issues')})
                permissions = metadata.get('permissions', {})
                entry['metadata']['reported_permissions'] = {key: permissions[key] for key in ('pull', 'push', 'admin', 'maintain', 'triage')
                    if isinstance(permissions, dict) and type(permissions.get(key)) is bool}
        entry['metadata']['status'] = status
        found = set()
        # At most ten 100-label pages; reaching the cap remains unknown, never missing.
        for page in range(1, 11):
            labels, status = repo_read(f'repos/{repo}/labels?per_page=100&page={page}')
            if status != 'available':
                break
            if (not isinstance(labels, list) or len(labels) > 100
                    or not all(isinstance(label, dict) and isinstance(label.get('name'), str) for label in labels)):
                status = 'invalid_response'
                break
            found.update(label['name'] for label in labels)
            if len(labels) < 100:
                break
        else:
            status = 'incomplete'
        entry['label_read']['status'] = status
        entry['labels'] = {label: 'present' if label in found else 'missing' if status == 'available' else 'unknown'
                           for label in LIFECYCLE_LABELS}
        if entry['metadata']['status'] != 'available' or status != 'available':
            entry['status'] = 'read_failed'
        elif entry['metadata']['archived']:
            entry['status'] = 'archived'
        elif entry['metadata']['disabled']:
            entry['status'] = 'disabled'
        elif not entry['metadata']['has_issues']:
            entry['status'] = 'issues_disabled'
        elif 'missing' in entry['labels'].values():
            entry['status'] = 'missing_labels'
        else:
            entry['status'] = 'configured_readable'
        if entry['status'] in REPO_LIMITATIONS:
            entry['guidance'] = REPO_LIMITATIONS[entry['status']]
        report['complete'] = report['complete'] and entry['status'] == 'configured_readable'
        report['repositories'].append(entry)
    return report


def print_repo_check(repository=None, as_json=False):
    report = repo_check_report(repository)
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(report['source'])
        print(report['limits'])
        if 'diagnostic' in report:
            print(report['diagnostic'])
        elif not report['repositories']:
            print('No enrolled repositories; supply an explicit owner/name or deliberately enroll one')
        for entry in report['repositories']:
            print(f"{entry['repository']}: {entry['status']}")
            if 'guidance' in entry:
                print('  ' + entry['guidance'])
            print('  Metadata: ' + json.dumps(entry['metadata']))
            print('  Label read: ' + entry['label_read']['status'])
            for label, status in entry['labels'].items():
                print(f'  {label}: {status}')
        print('For failed reads, check gh installation/authentication and repository access privately; for missing labels, use the manual gh label create commands in QUICKSTART.md')
    return 0 if report['complete'] else 1


def ready_metadata(repo: str) -> list[dict]:
    """Shared read-only ready-label source; never fetch bodies or comments."""
    result = subprocess.run(
        [platform.executable("gh"), "issue", "list", "--repo", repo, "--state", "open",
         "--label", "status:ready", "--limit", "1000",
         "--json", "number,updatedAt,labels"],
        capture_output=True, text=True, timeout=60, check=True,
    )
    issues = json.loads(result.stdout)
    if not isinstance(issues, list):
        raise ValueError("GitHub issue response was not a list")
    for issue in issues:
        if (not isinstance(issue, dict) or type(issue.get("number")) is not int
                or issue["number"] < 1 or not isinstance(issue.get("updatedAt"), str)
                or not isinstance(issue.get("labels"), list)
                or not all(isinstance(label, dict) and isinstance(label.get("name"), str)
                           for label in issue["labels"])):
            raise ValueError("Unexpected issue data")
    return issues


def backlog(repositories: list[str]) -> tuple[list[dict], int]:
    """Only fetch issue metadata. Codex owns all task-selection decisions."""
    results, failures = [], 0
    for repo in repositories:
        try:
            for issue in ready_metadata(repo):
                labels = {label["name"] for label in issue["labels"]}
                if "status:ready" not in labels or labels.intersection(
                        {"status:blocked", "status:in-progress", "status:awaiting-merge"}):
                    continue
                results.append({"repo": repo, "number": issue["number"], "updatedAt": issue["updatedAt"]})
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError) as error:
            failures += 1
            print(f"GitHub check failed for {repo}: {error}", file=sys.stderr, flush=True)
    return results, failures


def queue_report(explain=False) -> dict:
    """Combine ready metadata with local holds, never eligibility or liveness."""
    state = load_run_state()
    excluded = custody.excluded(state)
    report = {'schema_version': 1, 'source': 'GitHub gh api identity and gh issue list (open, status:ready)',
              'complete': True, 'repositories': [],
              'dispatch': custody.dispatch(state, STOP_REQUEST),
              'limits': 'READY_LABEL_CANDIDATE only. Local exclusions are cached. Verify ownership, dependencies and source.'}
    try:
        repos = enrollment_entries()
    except (OSError, ValueError, RuntimeError):
        report.update(complete=False, configuration='unavailable',
                      diagnostic='Enrollment unreadable, unsafe or invalid; inspect configuration privately')
        repos = []
    else:
        report['configuration'] = 'available' if repos else 'no_enrolled_repositories'
    for binding in repos:
        repo = enrollment_name(binding)
        status, detail = admission_check(binding)
        entry = {'repository': repo, 'status': 'failed', 'candidates': [], 'observed_at': None,
                 'source_age_seconds': None, 'identity': status}
        if status != 'verified':
            entry['diagnostic'] = f'Identity {status}. {detail}'
            report['complete'] = False
            report['repositories'].append(entry)
            continue
        try:
            issues = ready_metadata(repo)
            entry['observed_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            entry['status'] = 'incomplete' if len(issues) >= 1000 else 'complete'
            if entry['status'] == 'incomplete':
                entry['diagnostic'] = 'Read reached the 1000-issue limit; more candidates may exist'
            for issue in issues:
                labels = {label['name'] for label in issue['labels']}
                if 'status:ready' in labels:
                    entry['candidates'].append({'number': issue['number'], 'updated_at': issue['updatedAt'],
                        'classification': 'READY_LABEL_CANDIDATE',
                        'recovery_held': f"{repo.lower()}#{issue['number']}" in excluded,
                        'lifecycle_labels': sorted(labels & {'status:ready', 'status:blocked',
                                                           'status:in-progress', 'status:awaiting-merge'})})
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError):
            # Raw tool errors may contain paths, credentials or server response text.
            entry['diagnostic'] = 'GitHub metadata unavailable; check gh installation, authentication and repository access privately'
        report['repositories'].append(entry)
        if entry['status'] != 'complete':
            report['complete'] = False
    if explain:
        explain_queue(report)
    report['generated_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    for entry in report['repositories']:
        if entry['observed_at']:
            entry['source_age_seconds'] = max(0, int(time.time() - calendar.timegm(
                time.strptime(entry['observed_at'], '%Y-%m-%dT%H:%M:%SZ'))))
    return report


def print_queue(as_json=False, explain=False) -> int:
    report = queue_report(explain=explain)
    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Queue snapshot: {report['generated_at']} | {'complete' if report['complete'] else 'INCOMPLETE'}")
        print('Source: ' + report['source'])
        print('Dispatch: ' + report['dispatch'])
        print(report['limits'])
        if 'diagnostic' in report:
            print(report['diagnostic'])
        elif not report['repositories']:
            print('No enrolled repositories; use repo add owner/name to enroll one')
        for entry in report['repositories']:
            count = 'candidate count unknown' if entry['status'] == 'failed' else f"{len(entry['candidates'])} candidates"
            print(f"{entry['repository']}: {entry['status']} | identity {entry['identity']} | {count}" +
                  (f" | source {entry['observed_at']} (age {entry['source_age_seconds']}s)" if entry['observed_at'] else ''))
            for candidate in entry['candidates']:
                print(f"  #{candidate['number']} READY_LABEL_CANDIDATE | updated {candidate['updated_at']} | " +
                      ', '.join(candidate['lifecycle_labels']) + (' | recovery held' if candidate['recovery_held'] else ''))
                if explain:
                    detail = candidate['explanation']
                    print(f"    {detail['classification']} | {', '.join(detail['reasons'])} | observed {detail['observed_at']}")
                    for link in detail['links']:
                        print('    ' + link)
            if 'diagnostic' in entry:
                print('  ' + entry['diagnostic'])
    return 0 if report['complete'] else 1


def github(*args: str):
    result = subprocess.run([platform.executable("gh"), *args], capture_output=True, text=True,
                            timeout=60, check=True)
    return json.loads(result.stdout)


DEPENDENCY_OPEN = '<!-- graph-dependencies -->'
DEPENDENCY_CLOSE = '<!-- /graph-dependencies -->'
CONNECTION = 'totalCount pageInfo{hasNextPage endCursor} nodes'
COMMENTS = 'comments(first:100){' + CONNECTION + '{body}}'
PARENT_QUERY = '''query($owner:String!,$name:String!,$cursor:String) {
 repository(owner:$owner,name:$name) { issues(first:100,after:$cursor,states:OPEN,labels:["status:blocked"]) {
 totalCount pageInfo{hasNextPage endCursor} nodes { number body
 labels(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{name}}
 COMMENTS NATIVE } } } }'''.replace('COMMENTS', COMMENTS)
REVERSE_QUERY = '''query($search:String!,$cursor:String) {
 search(query:$search,type:ISSUE,first:100,after:$cursor) {
 issueCount pageInfo{hasNextPage endCursor} nodes { ... on Issue { number body COMMENTS } } } }'''.replace('COMMENTS', COMMENTS)
CHILD_QUERY = '''query($owner:String!,$name:String!,$number:Int!) {
 repository(owner:$owner,name:$name) { issue(number:$number) { state stateReason body COMMENTS
 closedByPullRequestsReferences(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{url}} } } }'''.replace('COMMENTS', COMMENTS)


def reference(value: str) -> tuple[str, int] | None:
    """One literal issue reference, never a partial regex match."""
    if not isinstance(value, str) or len(value) > 2048:
        return None
    match = re.fullmatch(r'(?:https://github\.com/([^/]+/[^/]+)/issues/([1-9][0-9]*)|([^\s#]+/[^\s#]+)#([1-9][0-9]*))', value)
    if not match:
        return None
    repo, number = (match[1], match[2]) if match[1] else (match[3], match[4])
    try:
        return validate_repo(repo).lower(), int(number)
    except ValueError:
        return None


def dependency_declaration(body: str) -> dict:
    """The optional body declaration overrides history, including explicit None."""
    if not isinstance(body, str):
        return {'mode': 'unknown', 'refs': None, 'diagnostics': ['parent_body_unavailable']}
    reserved = re.findall(r'<!--\s*/?\s*graph-dependenc[^\n]*', body, re.I)
    if not reserved:
        return {'mode': 'legacy', 'refs': None, 'diagnostics': []}
    lines = body.splitlines()
    fence, ambiguous = None, False
    for line in lines:
        marker = re.search(r'<!--\s*/?\s*graph-dependenc', line, re.I)
        if marker and (fence or line.startswith('\t') or len(line) - len(line.lstrip(' ')) >= 4):
            ambiguous = True
        code = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$', line)
        if code:
            if fence is None:
                fence = code[1]
            elif code[1][0] == fence[0] and len(code[1]) >= len(fence) and not code[2].strip():
                fence = None
    starts = [i for i, line in enumerate(lines) if line.strip() == DEPENDENCY_OPEN]
    ends = [i for i, line in enumerate(lines) if line.strip() == DEPENDENCY_CLOSE]
    invalid = ambiguous or len(reserved) != 2 or len(starts) != 1 or len(ends) != 1 or starts[0] >= ends[0]
    content = [line.strip() for line in lines[starts[0] + 1:ends[0]]] if not invalid else []
    content = [line for line in content if line]
    refs = set()
    if not invalid and content == ['None']:
        return {'mode': 'none', 'refs': refs, 'diagnostics': []}
    if not content:
        invalid = True
    for line in content:
        match = re.fullmatch(r'Blocked by\s*:?\s+(.+)', line, re.I)
        if not match:
            invalid = True
            continue
        parts = re.split(r'\s*,\s*|\s+', match[1].strip())
        for part in parts:
            item = reference(part)
            if item is None or item in refs:
                invalid = True
            else:
                refs.add(item)
    if invalid:
        # Hash only declaration-like content, never put raw issue prose in wake receipts.
        positions = [i for i, line in enumerate(lines) if re.search(r'<!--\s*/?\s*graph-dependenc', line, re.I)]
        last = max(positions) + 1 if len(positions) > 1 else len(lines)
        marked = '\n'.join(line.strip() for line in lines[min(positions):last])
        return {'mode': 'invalid', 'refs': None, 'diagnostics': ['invalid_current_declaration'],
                'declaration_fingerprint': hashlib.sha256(marked.encode()).hexdigest()[:16]}
    return {'mode': 'references', 'refs': refs, 'diagnostics': []}


def connection(value: object) -> tuple[list, bool]:
    if not isinstance(value, dict) or not isinstance(value.get('nodes'), list):
        return [], False
    count, page = value.get('totalCount'), value.get('pageInfo')
    complete = type(count) is int and count == len(value['nodes']) and isinstance(page, dict) and page.get('hasNextPage') is False
    return value['nodes'], complete


def legacy_links(issue: dict, direction: str) -> tuple[set, bool]:
    """Compatibility discovery is a lower bound when prose/comments are incomplete."""
    refs, complete = set(), isinstance(issue.get('body'), str)
    comments, all_comments = connection(issue.get('comments'))
    complete = complete and all_comments
    texts = [issue.get('body', '')]
    for comment in comments:
        if not isinstance(comment, dict) or not isinstance(comment.get('body'), str):
            complete = False
        else:
            texts.append(comment['body'])
    for text in texts:
        if not isinstance(text, str):
            continue
        for line in text.splitlines():
            match = re.search(re.escape(direction) + r'\s*:?\s*(.*)', line, re.I)
            if not match:
                continue
            found = list(REF.finditer(match[1]))
            usable = []
            for ref in found:
                # A trailing letter/slash is a malformed reference, not issue 12 of #12oops.
                if ref.end() < len(match[1]) and (match[1][ref.end()].isalnum() or match[1][ref.end()] in '/_'):
                    complete = False
                    continue
                item = reference(ref[0])
                if item:
                    refs.add(item)
                    usable.append(ref.span())
                else:
                    complete = False
            rest = match[1]
            for start, end in reversed(usable):
                rest = rest[:start] + ' ' * (end - start) + rest[end:]
            if not usable or re.search(r'github\.com/|[\w.-]+/[\w.-]+(?:#|/issues/)|#[\w]+', rest):
                complete = False
    return refs, complete


class NativeDependencyUnsupported(ValueError):
    pass


def unsupported_dependency_field(value: object) -> bool:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return False
    errors = value.get('errors') if isinstance(value, dict) else None
    if not isinstance(errors, list) or not errors:
        return False
    for error in errors:
        if not isinstance(error, dict):
            return False
        ext = error.get('extensions') or {}
        if not isinstance(ext, dict):
            return False
        typed = ext.get('code') == 'undefinedField' and ext.get('typeName') == 'Issue' and ext.get('fieldName') == 'blockedBy'
        message = error.get('message')
        named = isinstance(message, str) and re.fullmatch(r"Field ['\"]blockedBy['\"] doesn't exist on type ['\"]Issue['\"]", message)
        if not typed and not named:
            return False
    return True


def dependency_query(query: str, native=False, **variables):
    args = ['api', 'graphql', '-f', 'query=' + query]
    for key, value in variables.items():
        if value is not None:
            args += ['-F' if type(value) is int else '-f', f'{key}={value}']
    try:
        result = github(*args)
    except subprocess.CalledProcessError as error:
        if native and unsupported_dependency_field(error.stdout):
            raise NativeDependencyUnsupported() from error
        raise
    if native and unsupported_dependency_field(result):
        raise NativeDependencyUnsupported()
    if not isinstance(result, dict) or not isinstance(result.get('errors', []), list) or result.get('errors') or not isinstance(result.get('data'), dict):
        raise ValueError('Incomplete dependency GraphQL response')
    return result['data']


def dependency_pages(repo: str, reverse=False, native=True) -> tuple[list, bool, bool]:
    owner, name = repo.split('/')
    query = REVERSE_QUERY if reverse else PARENT_QUERY.replace('NATIVE', 'blockedBy(first:100){' + CONNECTION + '{url}}' if native else '')
    rows, cursor, total = [], None, None
    for _ in range(10):
        try:
            variables = {'search': f'repo:{repo} is:issue "Unblocks" in:body,comments'} if reverse else {'owner': owner, 'name': name}
            data = dependency_query(query, native=native and not reverse, cursor=cursor, **variables)
        except NativeDependencyUnsupported:
            return dependency_pages(repo, reverse=False, native=False)
        repository = data.get('repository')
        page = data.get('search') if reverse else repository.get('issues') if isinstance(repository, dict) else None
        if not isinstance(page, dict) or not isinstance(page.get('nodes'), list):
            raise ValueError('Missing dependency index')
        count = page.get('issueCount' if reverse else 'totalCount')
        if type(count) is not int or count < 0 or total is not None and count != total:
            raise ValueError('Inconsistent dependency index')
        total = count
        incoming = page['nodes']
        if any(not isinstance(node, dict) or type(node.get('number')) is not int or node['number'] <= 0 for node in incoming):
            raise ValueError('Invalid indexed issue')
        if len({node['number'] for node in rows + incoming}) != len(rows) + len(incoming):
            raise ValueError('Duplicate indexed issues')
        rows.extend(incoming)
        info = page.get('pageInfo')
        if not isinstance(info, dict) or type(info.get('hasNextPage')) is not bool:
            raise ValueError('Missing dependency pagination')
        if info['hasNextPage'] is False:
            return rows, len(rows) == total, native
        next_cursor = info.get('endCursor')
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor == cursor:
            raise ValueError('Invalid dependency cursor')
        cursor = next_cursor
    return rows, False, native



# Opt-in only: at most 20 candidate snapshots and 20 related-object reads total.
QUEUE_EXPLAIN_LIMIT = 20
QUEUE_EXPLAIN_FIELDS = """number state updatedAt body
 labels(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{name}}
 comments(last:20){totalCount pageInfo{hasNextPage endCursor} nodes{body}}
 blockedBy(first:20){totalCount pageInfo{hasNextPage endCursor} nodes{url state}}
 closedByPullRequestsReferences(first:20){totalCount pageInfo{hasNextPage endCursor} nodes{url state}}
"""


def explain_queue(report):
    """Finite evidence projection, independent of local runtime and dispatch."""
    report['limits'] = ('Read-only observed snapshot, not authoritative live claim/eligibility, launch guarantee, '
        'permission grant or product correctness. A coordinator independently verifies custody, dependencies, '
        'worker source and authority. Reverse links, runtime and acceptance are not audited. '
        'At most 20 candidates, 20 related reads, 20 comments/dependencies/PRs and 100 labels; no pagination.')
    report['explanation_limits'] = {'candidates': 20, 'related_reads': 20}
    allowed = {entry['repository'].lower() for entry in report['repositories'] if entry['identity'] == 'verified'}
    remaining, related_remaining = QUEUE_EXPLAIN_LIMIT, QUEUE_EXPLAIN_LIMIT
    for entry in report['repositories']:
        for candidate in entry['candidates']:
            reasons, blocked, links = set(), set(), set()
            repo, number = entry['repository'], candidate['number']
            detail = {'classification': 'unknown', 'reasons': [], 'links': [], 'observed_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
            candidate['explanation'] = detail
            if not remaining:
                reasons.add('CANDIDATE_READ_CAP')
            else:
                remaining -= 1
                try:
                    owner, name = repo.split('/')
                    query = 'query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){issue(number:$number){' + QUEUE_EXPLAIN_FIELDS + '}}}'
                    data = dependency_query(query, native=True, owner=owner, name=name, number=number)
                    raw = data['repository']['issue']
                    if not isinstance(raw, dict) or raw.get('number') != number:
                        raise ValueError('Missing snapshot')
                    detail['observed_at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
                    if raw.get('updatedAt') != candidate['updated_at'] or raw.get('state') != 'OPEN':
                        reasons.add('STALE_CANDIDATE')
                    labels, complete = connection(raw.get('labels'))
                    if not complete or any(not isinstance(v, dict) or not isinstance(v.get('name'), str) for v in labels):
                        reasons.add('LABELS_INCOMPLETE')
                    else:
                        names = {v['name'] for v in labels}
                        if 'status:ready' not in names:
                            reasons.add('STALE_CANDIDATE')
                        if names & {'status:blocked', 'status:in-progress', 'status:awaiting-merge'}:
                            blocked.add('CONFLICTING_LIFECYCLE_LABELS')
                    comments, complete = connection(raw.get('comments'))
                    if not complete or any(not isinstance(v, dict) or not isinstance(v.get('body'), str) for v in comments):
                        reasons.add('COMMENTS_INCOMPLETE')
                    texts = [raw.get('body', '')] + [v['body'] for v in comments if isinstance(v, dict) and isinstance(v.get('body'), str)]
                    if any(text.startswith('Graph claimed —') for text in texts):
                        # A historical claim is not proof of an outstanding live owner.
                        reasons.add('CLAIM_REQUIRES_RECONCILIATION')
                    declaration = dependency_declaration(raw.get('body'))
                    legacy, legacy_complete = legacy_links(raw, 'Blocked by')
                    if declaration['mode'] in {'invalid', 'unknown'}:
                        reasons.add('DEPENDENCY_INTENT_UNKNOWN')
                    if declaration['mode'] == 'legacy' and not legacy_complete:
                        reasons.add('DEPENDENCY_INTENT_UNKNOWN')
                    intended = declaration['refs'] if declaration['mode'] in {'references', 'none'} else legacy
                    native_refs = set()
                    for field, kind in [('blockedBy', 'DEPENDENCY'), ('closedByPullRequestsReferences', 'CLOSING_PR')]:
                        nodes, complete = connection(raw.get(field))
                        if not complete:
                            reasons.add(kind + '_READ_INCOMPLETE')
                        for node in nodes:
                            url = node.get('url') if isinstance(node, dict) else None
                            ref = reference(url) if kind == 'DEPENDENCY' else None
                            match = PR_REF.fullmatch(url) if isinstance(url, str) else None
                            target = ref[0] if ref else match[1].lower() if match else None
                            if target not in allowed or node.get('state') not in {'OPEN', 'CLOSED', 'MERGED'}:
                                reasons.add(kind + '_READ_UNKNOWN')
                                continue
                            if ref:
                                native_refs.add(ref)
                            if node['state'] == 'OPEN':
                                blocked.add('OPEN_' + kind)
                                links.add(url)
                            elif ref:
                                reasons.add('DEPENDENCY_ACCEPTANCE_UNVERIFIED')
                    if declaration['mode'] in {'references', 'none'} and native_refs - set(intended or []):
                        reasons.add('DEPENDENCY_INTENT_MISMATCH')
                    # Current declared/legacy issue links missing from native fields need exact reads.
                    refs = [('issue', r, n) for r, n in sorted(set(intended or []) - native_refs)]
                    # Existing prose PR references are hints only until their current state is read.
                    refs += [('pr', r.lower(), int(n)) for r, n in sorted(set(PR_REF.findall('\n'.join(texts))))]
                    for kind, target, n in refs[:21]:
                        if target not in allowed:
                            reasons.add('RELATED_SCOPE_UNAVAILABLE')
                            continue
                        if related_remaining <= 0:
                            reasons.add('RELATED_READ_CAP')
                            continue
                        related_remaining -= 1
                        try:
                            row = github(kind, 'view', str(n), '--repo', target, '--json', 'state')
                            if not isinstance(row, dict) or row.get('state') not in {'OPEN', 'CLOSED', 'MERGED'}:
                                raise ValueError('Missing related state')
                            if row['state'] == 'OPEN':
                                (blocked if kind == 'issue' else reasons).add('OPEN_DEPENDENCY' if kind == 'issue' else 'REFERENCED_PR_REQUIRES_RECONCILIATION')
                                links.add(f'https://github.com/{target}/{"issues" if kind == "issue" else "pull"}/{n}')
                            elif kind == 'issue':
                                reasons.add('DEPENDENCY_ACCEPTANCE_UNVERIFIED')
                        except (OSError, subprocess.SubprocessError, ValueError):
                            reasons.add('RELATED_READ_UNAVAILABLE')
                    if len(refs) > 20:
                        reasons.add('RELATED_READ_CAP')
                except NativeDependencyUnsupported:
                    reasons.add('API_CAPABILITY_UNAVAILABLE')
                except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
                    reasons.add('SNAPSHOT_UNAVAILABLE')
            detail.update(classification='blocked' if blocked else 'unknown' if reasons else 'candidate',
                          reasons=sorted(blocked | reasons) or ['NO_OBSERVED_BLOCKER'], links=sorted(links))
            if reasons:
                report['complete'] = False


def ref_names(refs):
    return [f'{r}#{n}' for r, n in sorted(refs)]


def native_dependencies(issue, supported):
    if not supported:
        return {'read_status': 'unsupported', 'links': None, 'observed_links': []}, set()
    nodes, complete = connection(issue.get('blockedBy'))
    refs = set()
    for node in nodes:
        item = reference(node.get('url', '')) if isinstance(node, dict) else None
        if item is None or item in refs:
            complete = False
        else:
            refs.add(item)
    return {'read_status': 'complete' if complete else 'unknown', 'links': ref_names(refs) if complete else None,
            'observed_links': ref_names(refs)}, refs


def delivery(child_repo, child_number, enrolled_names, children, prs):
    name = f'{child_repo}#{child_number}'
    result = {'child': name, 'read_status': 'unknown', 'state': None, 'reason': None, 'merged_prs': []}
    if child_repo not in enrolled_names:
        result['read_status'] = 'unenrolled'
        return result
    try:
        key = child_repo, child_number
        if key not in children:
            owner, repo = child_repo.split('/')
            repository = dependency_query(CHILD_QUERY, owner=owner, name=repo, number=child_number).get('repository')
            children[key] = repository.get('issue') if isinstance(repository, dict) else None
        child = children[key]
        if not isinstance(child, dict) or child.get('state') not in {'OPEN', 'CLOSED'} or 'stateReason' not in child or child['stateReason'] not in {None, 'COMPLETED', 'NOT_PLANNED', 'REOPENED', 'DUPLICATE'}:
            raise ValueError('Invalid child metadata')
        result.update(state=child['state'], reason=child['stateReason'])
        comments, complete = connection(child.get('comments'))
        closing, all_closing = connection(child.get('closedByPullRequestsReferences'))
        complete = complete and all_closing and isinstance(child.get('body'), str)
        texts = [child.get('body', '')]
        refs = set()
        for node in closing:
            if not isinstance(node, dict) or not isinstance(node.get('url'), str) or not PR_REF.fullmatch(node['url']):
                complete = False
            else:
                refs.update((r.lower(), int(n)) for r, n in PR_REF.findall(node['url']))
        for comment in comments:
            if not isinstance(comment, dict) or not isinstance(comment.get('body'), str):
                complete = False
            else:
                texts.append(comment['body'])
        for text in texts:
            if isinstance(text, str):
                refs.update((r.lower(), int(n)) for r, n in PR_REF.findall(text))
        if len(refs) > 20:
            complete = False
        for pr_repo, number in sorted(refs)[:20]:
            if pr_repo not in enrolled_names:
                complete = False
                continue
            if (pr_repo, number) not in prs:
                prs[(pr_repo, number)] = github('pr', 'view', str(number), '--repo', pr_repo, '--json', 'mergedAt')
            pr = prs[(pr_repo, number)]
            if not isinstance(pr, dict) or 'mergedAt' not in pr or pr['mergedAt'] is not None and not isinstance(pr['mergedAt'], str):
                complete = False
            elif pr['mergedAt']:
                # GraphQL DateTime is explicit UTC/offset; malformed strings aren't merges.
                from datetime import datetime
                try:
                    at = datetime.fromisoformat(pr['mergedAt'].replace('Z', '+00:00'))
                    if at.tzinfo is None:
                        raise ValueError('Missing merge timezone')
                    result['merged_prs'].append(f'{pr_repo}#{number}')
                except ValueError:
                    complete = False
        result['read_status'] = 'complete' if complete else 'unknown'
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        pass
    return result


def stale_dependency(old):
    if not isinstance(old, dict):
        return None
    if old.get('status') == 'current':
        keys = ('mode', 'status', 'links', 'intended_links', 'native', 'evidence', 'diagnostics')
        return {'stale': True, 'observation': {k: old[k] for k in keys if k in old}}
    if 'status' not in old and isinstance(old.get('links'), list):
        refs = {item for value in old['links'][:100] if (item := reference(value)) is not None}
        return {'stale': True, 'observation': {'mode': 'legacy', 'status': 'legacy_receipt_unverified', 'links': ref_names(refs)}}
    return old.get('last_known_good')


def dependency_candidate(key, value):
    """Prompt payload is bounded; the coordinator rereads the complete parent."""
    out = {k: value[k] for k in ('mode', 'status') if k in value}
    out['parent' if not key.startswith('dependency-scan:') else 'repository'] = key.removeprefix('dependency-scan:')
    return out


def dependency_changes(repositories: list[str], previous: dict) -> tuple[dict, list[dict], int]:
    """Typed read-only observations; unknown/invalid are never empty dependency sets."""
    enrolled_names = {repo.lower() for repo in repositories}
    parents, current, children, prs, failures = {}, {}, {}, {}, 0
    for repo in repositories:
        repo = repo.lower()
        scope_key = 'dependency-scan:' + repo
        try:
            issues, complete, supported = dependency_pages(repo)
            if not complete:
                failures += 1
            current[scope_key] = {'status': 'current' if complete else 'unknown', 'diagnostics': [] if complete else ['parent_index_incomplete']}
            for issue in issues:
                if not isinstance(issue, dict) or type(issue.get('number')) is not int or issue['number'] <= 0:
                    raise ValueError('Invalid parent issue')
                key = f"{repo}#{issue['number']}"
                declaration = dependency_declaration(issue.get('body'))
                native, native_refs = native_dependencies(issue, supported)
                diagnostics = list(declaration['diagnostics'])
                labels, labels_complete = connection(issue.get('labels'))
                if not labels_complete or not any(isinstance(label, dict) and label.get('name') == 'status:blocked' for label in labels):
                    diagnostics.append('blocked_membership_unknown')
                if native['read_status'] == 'unknown':
                    diagnostics.append('native_dependencies_unknown')
                refs = declaration['refs']
                if declaration['mode'] == 'legacy':
                    refs, all_text = legacy_links(issue, 'Blocked by')
                    refs |= native_refs
                    if not all_text:
                        diagnostics.append('legacy_evidence_incomplete_or_malformed')
                parents[key] = {'mode': declaration['mode'], 'refs': refs, 'native': native, 'native_refs': native_refs,
                                'diagnostics': diagnostics, 'declaration_fingerprint': declaration.get('declaration_fingerprint')}
            if not complete:
                for key, old in previous.items():
                    if key.startswith(repo + '#') and key not in parents:
                        current[key] = {'mode': 'unknown', 'status': 'unknown', 'links': None, 'diagnostics': ['parent_index_incomplete'], 'last_known_good': stale_dependency(old)}
        except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            failures += 1
            current[scope_key] = {'status': 'unknown', 'diagnostics': ['parent_read_unavailable_or_invalid']}
            for key in list(parents):
                if key.startswith(repo + '#'):
                    del parents[key]
            for key, old in previous.items():
                if key.startswith(repo + '#'):
                    current[key] = {'mode': 'unknown', 'status': 'unknown', 'links': None, 'diagnostics': ['parent_read_unavailable_or_invalid'], 'last_known_good': stale_dependency(old)}
    legacy = {key for key, value in parents.items() if value['mode'] == 'legacy'}
    if legacy:
        for repo in repositories:
            try:
                candidates, complete, _ = dependency_pages(repo.lower(), reverse=True)
                for child in candidates:
                    if not isinstance(child, dict) or type(child.get('number')) is not int or child['number'] <= 0:
                        raise ValueError('Invalid reverse issue')
                    links, all_text = legacy_links(child, 'Unblocks')
                    complete = complete and all_text
                    for parent in ref_names(links):
                        if parent in legacy:
                            parents[parent]['refs'].add((repo.lower(), child['number']))
                if not complete:
                    raise ValueError('Incomplete reverse discovery')
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
                failures += 1
                for key in legacy:
                    parents[key]['diagnostics'].append('reverse_evidence_unknown')
    for key, parent in parents.items():
        refs = parent['refs']
        if refs is not None and len(refs) > 100:
            parent['diagnostics'].append('dependency_reference_cap')
        evidence = [delivery(r, n, enrolled_names, children, prs) for r, n in sorted(refs or [])[:100]]
        diagnostics = parent['diagnostics']
        if any(e['read_status'] != 'complete' for e in evidence):
            diagnostics.append('dependency_delivery_unknown_or_unenrolled')
        native_only = parent['native_refs'] - (refs or set()) if parent['mode'] in {'references', 'none'} else set()
        if native_only:
            diagnostics.append('native_current_discrepancy')
        status = 'invalid' if parent['mode'] == 'invalid' else 'unknown' if any(code != 'native_current_discrepancy' for code in diagnostics) else 'discrepancy' if native_only else 'current'
        if status in {'unknown', 'invalid', 'discrepancy'}:
            failures += 1
        value = {'mode': parent['mode'], 'status': status, 'links': ref_names(refs or set()) if status == 'current' else None,
                 'intended_links': ref_names(refs)[:100] if refs is not None else None, 'intended_links_omitted': max(0, len(refs or []) - 100),
                 'reference_fingerprint': hashlib.sha256(json.dumps(ref_names(refs or [])).encode()).hexdigest()[:16],
                 'native': parent['native'], 'native_only_links': ref_names(native_only),
                 'evidence': evidence, 'diagnostics': sorted(set(diagnostics)), 'declaration_fingerprint': parent['declaration_fingerprint']}
        if status != 'current':
            value['last_known_good'] = stale_dependency(previous.get(key))
        current[key] = value
    changes = []
    for key, value in sorted(current.items()):
        old = previous.get(key)
        terminal = any(e.get('state') == 'CLOSED' or e.get('merged_prs') for e in value.get('evidence', []))
        first_signal = value.get('status') != 'current' or value.get('mode') in {'references', 'none'} or terminal
        if value != old and (old is not None or first_signal):
            changes.append(dependency_candidate(key, value))
    return current, changes, failures


def activation_source() -> dict:
    """Bind reconsideration to the local payload and actual effective guidance."""
    from graph_update import snapshot
    source = snapshot()
    evidence = {key: source[key] for key in ('service', 'installed', 'running', 'dirty',
                                              'runningDirty', 'runtimeMatches')}
    if source['runtime_identity'] != 'verified' or source['service'] != 'running':
        return {'status': 'unverified', 'diagnostic': 'Unconfirmed watcher, payload, guidance or drain.',
                'next_action': 'Check graph version --json, reconcile work and drain before restarting '
                               'with a reviewed installation and the same profile.', 'evidence': evidence}
    identity = hashlib.sha256(json.dumps([source['installed'], source['source']['manifest_sha256'],
                                          source['guidance']]).encode()).hexdigest()
    return {'status': 'verified', 'identity': identity, 'running': source['running'], 'kind': source['source']['kind'],
            'guidance': source['guidance'], 'evidence': evidence}


def activation_changes(source: dict, dependencies: dict, previous: dict) -> tuple[dict, list[dict]]:
    """One bounded reconsideration per verified source identity, not per restart."""
    old = previous.get('runtime-source', {})
    receipt = dict(source, last_verified=old.get('last_verified'))
    remaining = old.get('pending_reconciliation', [])
    deferred = set(old.get('pending_repositories', []))
    if source['status'] != 'verified':
        return dict(receipt, pending_reconciliation=remaining, pending_repositories=sorted(deferred)), []
    scans = {key.split(':', 1)[1]: value.get('status') == 'current'
             for key, value in dependencies.items() if key.startswith('dependency-scan:')}
    changed = source['identity'] != old.get('last_verified')
    if changed:
        deferred.update(repo for repo in scans if not scans[repo])
    # A partial index cannot consume its source transition. Reconsider that
    # repository once its own index returns, even on the same running build.
    available = {key for key in dependencies if reference(key) and scans.get(reference(key)[0])}
    remaining = sorted(set(remaining) | {key for key in available if changed or reference(key)[0] in deferred})
    receipt.update(last_verified=source['identity'], pending_reconciliation=remaining,
                   pending_repositories=sorted(repo for repo in deferred if not scans.get(repo)))
    return receipt, [{'parent': key, 'status': 'source_activation_reconciliation'}
                     for key in remaining if key in available]


RETIREMENT_PAGE = """query($owner:String!, $name:String!, $cursor:String){
 viewer{login}
 repository(owner:$owner,name:$name){
  issues(first:20,after:$cursor,orderBy:{field:CREATED_AT,direction:DESC}){
   pageInfo{hasNextPage endCursor}
   nodes{number state stateReason
    comments(last:20){totalCount pageInfo{hasNextPage hasPreviousPage} nodes{body author{login}}}
    closedByPullRequestsReferences(first:8){totalCount pageInfo{hasNextPage} nodes{url}}
   }
  }
 }
}"""


def delivery_modes(bodies):
    modes = set()
    for body in bodies:
        if body.startswith(('Graph claimed —', 'Graph retirement pending')):
            for field in re.findall(r'^Delivery:[ \t]*(.*)$', body, re.I | re.M):
                match = re.match(r'(at-merge|draft-only|staged|evidence-only|contribution)(?![\w-])', field, re.I)
                modes.add(match[1].lower() if match else 'unknown')
    return sorted(modes)


def retirement_candidate(repo, issue, viewer):
    """A bounded discovery hint. Conflicts require full native inspection."""
    comments, complete = connection(issue['comments'])
    links, all_links = connection(issue['closedByPullRequestsReferences'])
    complete = complete and issue['comments']['pageInfo'].get('hasPreviousPage') is False
    bodies = [c['body'] for c in comments if (c.get('author') or {}).get('login') == viewer]
    markers = [b for b in bodies if b.startswith(('Graph retirement pending', 'Graph retirement complete'))]
    pending = [b for b in markers if b.startswith('Graph retirement pending')]
    if not pending:
        return None, complete and all_links
    terms = delivery_modes(bodies)
    refs = {ref for b in pending for line in b.splitlines() if line.lower().startswith('pr:')
            for ref in PR_REF.findall(line)}
    refs.update(ref for link in links for ref in PR_REF.findall(link['url']))
    conflict = not complete or not all_links or len(markers) > 1 or len(terms) > 1 or 'unknown' in terms or len(refs) > 4
    evidence = []
    for target, number in sorted(refs)[:4]:
        if target.lower() != repo.lower():
            conflict = True
            continue
        pr = github('pr', 'view', number, '--repo', repo, '--json',
                    'state,mergedAt,isDraft,headRefOid,baseRefName,reviewDecision')
        evidence.append(dict(pr, pr=f'{repo}#{number}'))
    return {'issue': f"{repo}#{issue['number']}", 'state': issue['state'], 'reason': issue.get('stateReason'),
            'marker_conflict': conflict, 'delivery_hints': terms, 'prs': evidence}, complete and all_links


def retirement_changes(repositories: list[str], previous: dict) -> tuple[dict, list[dict], int]:
    """One page per repository. Never erase unseen evidence after a partial scan."""
    current = {k: v for k, v in previous.items() if k.startswith(('retirement:', 'retirement-scan:'))}
    changes, failures = [], 0
    errors = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError)
    for repo in repositories:
        key = 'retirement-scan:' + repo.lower()
        owner, name = repo.split('/')
        try:
            data = dependency_query(RETIREMENT_PAGE, owner=owner, name=name, cursor=previous.get(key))
            viewer = data['viewer']['login']
            page = data['repository']['issues']
            cursor = page['pageInfo']['endCursor'] if page['pageInfo']['hasNextPage'] else None
            if not viewer or (page['pageInfo']['hasNextPage'] and not cursor):
                raise ValueError('Missing retirement page evidence')
            for issue in page['nodes']:
                try:
                    candidate, complete = retirement_candidate(repo, issue, viewer)
                    item = f"retirement:{repo.lower()}#{issue['number']}"
                    if not complete:
                        failures += 1
                    if candidate is None:
                        if complete:
                            current.pop(item, None)
                        continue
                    if not complete:
                        old = current.get(item, {})
                        candidate['last_complete'] = old.get('last_complete', old)
                    if candidate != previous.get(item) and (candidate['marker_conflict'] or
                            candidate['state'] == 'CLOSED' or any(p['state'] in ('CLOSED','MERGED')
                                                               for p in candidate['prs'])):
                        changes.append(candidate)
                    current[item] = candidate
                except errors:
                    failures += 1
            current[key] = cursor
        except errors:
            failures += 1
    return current, changes, failures


def save_observations(observations: dict) -> None:
    # Wake receipts only, never a worktree inventory. GitHub/session context owns closeout.
    custody.publish(STATE / 'dependency-wakes.json', observations)


RUN_FIELDS = '''number state stateReason body
 labels(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{name}}
 comments(last:20){totalCount pageInfo{hasNextPage hasPreviousPage endCursor} nodes{body url createdAt author{login}}}
 blockedBy(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{url}}
 closedByPullRequestsReferences(first:20){totalCount pageInfo{hasNextPage endCursor} nodes{url state isDraft mergedAt}}
 timelineItems(last:30,itemTypes:[LABELED_EVENT,UNLABELED_EVENT]){nodes{
 __typename ... on LabeledEvent{id createdAt label{name}} ... on UnlabeledEvent{id createdAt label{name}}
 } pageInfo{hasNextPage hasPreviousPage} totalCount}'''
RUN_STATE = 'run-disposition.json'


def issue_key(issue):
    return f"{issue['repo'].lower()}#{issue['number']}"


def retirement_ready_chronology(raw):
    """Corroborate a missing baseline; bounded/incomplete history cannot clear it."""
    comments, all_comments = connection(raw.get('comments'))
    events, all_events = connection(raw.get('timelineItems'))
    if not all_comments or raw['comments']['pageInfo'].get('hasPreviousPage') is not False:
        return 'incomplete_comments'
    if not all_events or raw['timelineItems']['pageInfo'].get('hasPreviousPage') is not False:
        return 'incomplete_label_history'
    from datetime import datetime, timezone

    def timestamp(row):
        value = row.get('createdAt')
        if not isinstance(value, str):
            raise ValueError('Missing timestamp')
        stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if stamp.tzinfo is None:
            raise ValueError('Missing timezone')
        return stamp.astimezone(timezone.utc)

    try:
        if any(not isinstance(c, dict) or not all(isinstance(c.get(k), str) for k in ('body', 'url', 'createdAt')) for c in comments):
            return 'malformed_comments'
        if any(not isinstance(e, dict) or e.get('__typename') not in {'LabeledEvent', 'UnlabeledEvent'}
               or not isinstance(e.get('id'), str) or not e['id']
               or not isinstance(e.get('label'), dict) or not isinstance(e['label'].get('name'), str) for e in events):
            return 'malformed_label_history'
        comment_times = [timestamp(c) for c in comments]
        event_times = [timestamp(e) for e in events]
        if comment_times != sorted(comment_times) or event_times != sorted(event_times):
            return 'unordered_chronology'
    except (ValueError, TypeError, OverflowError):
        return 'malformed_chronology'
    handoffs = [(c, at) for c, at in zip(comments, comment_times)
                if c['body'].startswith(('Graph retirement pending', 'Graph retirement complete'))]
    ready = [(e, at) for e, at in zip(events, event_times) if e['label']['name'] == 'status:ready']
    if not handoffs or not handoffs[-1][0]['body'].startswith('Graph retirement pending'):
        return 'missing_pending_handoff'
    if not ready or ready[-1][0]['__typename'] != 'LabeledEvent':
        return 'missing_ready_event'
    return 'verified' if ready[-1][1] > handoffs[-1][1] else 'ready_not_after_handoff'


def source_disposition(raw):
    """Observe lifecycle facts, never product correctness or worker liveness."""
    unknown = {'disposition': 'unknown', 'ready_epoch': None, 'labels': [], 'related': [], 'claim_fingerprint': None}
    if not isinstance(raw, dict) or raw.get('state') not in {'OPEN', 'CLOSED'}:
        return unknown
    labels, all_labels = connection(raw.get('labels'))
    if not all_labels or any(not isinstance(v, dict) or not isinstance(v.get('name'), str) for v in labels):
        return unknown
    names = sorted(v['name'] for v in labels)
    events, _ = connection(raw.get('timelineItems'))
    ready = [e for e in events if isinstance(e, dict) and e.get('__typename') == 'LabeledEvent' and isinstance(e.get('label'), dict) and e['label'].get('name') == 'status:ready' and isinstance(e.get('id'), str)]
    epoch = ready[-1]['id'] if ready else None
    comments, all_comments = connection(raw.get('comments'))
    all_comments = all_comments and all(isinstance(c,dict) and all(isinstance(c.get(k),str)for k in ('body','url','createdAt'))for c in comments)
    viewer = raw.get('_viewer')
    if viewer:
        # Other authors cannot release a hold or supply a worker link.
        authored = [c for c in comments if isinstance(c, dict) and (c.get('author') or {}).get('login') == viewer]
        if any(c not in authored and c.get('body', '').startswith(('Graph claimed —', 'Graph retirement'))
               for c in comments):
            all_comments = False
        comments = authored
    claims = [c for c in comments if isinstance(c, dict) and isinstance(c.get('body'), str) and c['body'].startswith('Graph claimed —') and isinstance(c.get('url'), str) and isinstance(c.get('createdAt'),str)]
    claim = claims[-1] if claims else None
    claim_hash = hashlib.sha256(json.dumps({'body': claim['body'], 'url': claim['url']}, sort_keys=True).encode()).hexdigest() if claim else None
    declaration = dependency_declaration(raw.get('body'))
    native, native_refs = native_dependencies(raw, raw.get('_native_supported',True))
    related = declaration['refs'] if declaration['mode'] in {'references','none'} else legacy_links(raw, 'Blocked by')[0]
    # Native edges are ownership context even when current intent disagrees; never delete them.
    related = set(related or []) | native_refs
    value = {'disposition': 'unknown', 'ready_epoch': epoch, 'labels': names, 'related': ref_names(related)[:100], 'claim_fingerprint': claim_hash, '_claims': claims}
    intended = declaration['refs'] if declaration['mode'] in {'references','none'} else legacy_links(raw,'Blocked by')[0]
    value['handoff_links'] = ref_names(intended or set()) if declaration['mode'] not in {'invalid','unknown'} and native['read_status']=='complete' and not (native_refs-set(intended or [])) else []
    lifecycle = set(names) & {'status:ready','status:in-progress','status:awaiting-merge','status:blocked'}
    markers = [c['body'].splitlines()[0] for c in comments if isinstance(c,dict) and
               isinstance(c.get('body'),str) and c['body'].startswith(('Graph retirement pending','Graph retirement complete'))]
    marker = markers[-1] if markers else None
    if marker and marker.startswith('Graph retirement complete') and (not all_comments or len(markers) > 1):
        marker = 'Graph retirement pending'
    if claim:
        value['claim_author'] = claim.get('author')
        value['delivery'] = delivery_modes([claim['body']])
    value['ready_recovery_chronology'] = retirement_ready_chronology(raw)
    value['retirement'] = 'complete' if marker and marker.startswith('Graph retirement complete') else 'pending' if marker else 'unknown'
    prs, complete = connection(raw.get('closedByPullRequestsReferences'))
    value['_delivery'] = reporting.observed_delivery(raw, comments, all_comments, claim, prs,
        complete and all(isinstance(p, dict) and isinstance(p.get('url'), str) and PR_REF.fullmatch(p['url'])
                         for p in prs) and len({p['url'] for p in prs}) == len(prs))
    if raw['state'] == 'CLOSED' and 'stateReason' in raw and raw.get('stateReason') in {None,'COMPLETED','NOT_PLANNED','REOPENED','DUPLICATE'}:
        value['disposition'] = 'closed'
    elif len(lifecycle) > 1:
        value['disposition'] = 'uncertain_claim_or_partial_labels'
    elif lifecycle == {'status:in-progress'}:
        worker = claim and re.search(r'\bworker(?:/session owner)?\s*:?\s+(/[A-Za-z0-9_/-]+)', claim['body'], re.I)
        value['disposition'] = 'claimed' if worker else 'uncertain_claim'
    elif lifecycle == {'status:awaiting-merge'}:
        valid=prs and all(isinstance(p,dict) and isinstance(p.get('url'),str) and PR_REF.fullmatch(p['url'])for p in prs)
        value['disposition'] = 'awaiting_merge' if complete and valid else 'unknown_awaiting_merge'
    elif lifecycle == {'status:blocked'}:
        notes = [c.get('body','') for c in comments if isinstance(c,dict) and isinstance(c.get('body'),str) and c['body'].startswith('Graph blocker —')]
        concrete = any(all(re.search(r'^'+field+r':\s*\S', body, re.M) for field in ('Owner','Current blocker','Next action','Clears when','Auto-resume')) for body in notes)
        valid_edges = declaration['mode'] not in {'invalid','unknown'} and native['read_status'] in {'complete','unsupported'} and bool(related)
        value['disposition'] = 'blocked' if concrete or valid_edges else 'unknown_blocked'
    elif lifecycle == {'status:ready'}:
        recent_claim = claim and (not ready or not isinstance(ready[-1].get('createdAt'),str) or claim['createdAt'] >= ready[-1]['createdAt'])
        value['disposition'] = 'uncertain_claim' if recent_claim else 'ready'
        body = raw.get('body')
        if not isinstance(body, str) or re.search(
                r'(?im)^\s*(?:<!-- graph-hold -->|Founder hold:\s*active\b|#+\s+Research holding ticket\s*[—-]\s*NOT eligible for autonomous dispatch)', body
        ) or set(names) & {'status:hold', 'schedule:recurring'}:
            value['disposition'] = 'held'
        if not all_comments:
            value['disposition'] = 'unknown_ready_ownership'
    elif 'status:ready' not in names:
        value['disposition'] = 'removed_from_eligible_scope'
    return value


def read_dispositions(refs):
    """One bounded post-run source check, at most32 exact issues per repository."""
    result, grouped = {}, {}
    for key in refs:
        item = reference(key)
        if item:
            grouped.setdefault(item[0], set()).add(item[1])
    for repo, numbers in grouped.items():
        ordered = sorted(numbers)
        for n in ordered[32:]:
            result[f'{repo}#{n}'] = {'disposition':'unknown_read_cap','ready_epoch':None,'labels':[],'related':[],'claim_fingerprint':None}
        owner, name = repo.split('/')
        aliases = ' '.join(f'i{n}:issue(number:{n}){{{RUN_FIELDS}}}' for n in ordered[:32])
        query = 'query($owner:String!,$name:String!){viewer{login} repository(owner:$owner,name:$name){isArchived '+aliases+'}}'
        try:
            supported=True
            try:
                data = dependency_query(query, native=True, owner=owner, name=name)
            except NativeDependencyUnsupported:
                supported=False
                query=query.replace('blockedBy(first:100){totalCount pageInfo{hasNextPage endCursor} nodes{url}}','')
                data=dependency_query(query,owner=owner,name=name)
            repository = data.get('repository')
            viewer = data['viewer']['login']
            if not viewer or not isinstance(repository, dict) or repository.get('isArchived') is not False:
                raise ValueError('Missing post-run repository')
            for n in ordered[:32]:
                raw = repository.get(f'i{n}')
                if isinstance(raw,dict):raw=dict(raw,_native_supported=supported,_viewer=viewer)
                result[f'{repo}#{n}'] = source_disposition(raw if isinstance(raw,dict) and raw.get('number')==n else None)
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError):
            for n in ordered[:32]:
                result[f'{repo}#{n}'] = {'disposition':'unknown_read','ready_epoch':None,'labels':[],'related':[],'claim_fingerprint':None}
    return result


def load_run_state():
    try:
        return custody.validate(custody.read(STATE / RUN_STATE), reference)
    except FileNotFoundError:
        return {'version': custody.VERSION, 'issues': {}, 'pending': None, 'hold': None}
    except (OSError, ValueError, RuntimeError, RecursionError):
        return {'version': custody.VERSION, 'issues': {}, 'pending': None, 'unreadable': True,
                'hold': {'reason': 'unreadable_prior_effects',
                         'next_action': 'Preserve the original profile. Verify its version and ownership before repair.'}}


def save_run_state(state):
    if state.get('unreadable'):
        return
    # Keep the same path. A v1-only reader must see an unsupported version,
    # never an empty profile or a silently ignored new obligation.
    state['version'] = custody.VERSION
    custody.validate(state, reference)
    # Optional history must never displace custody or prevent a durable admission.
    history = state.get('admission_history')
    if history:
        size = len(json.dumps(state, allow_nan=False).encode())
        while history and size > custody.record_limit(STATE / RUN_STATE):
            size -= len(json.dumps(history.pop(0)).encode()) + (2 if history else 0)
        if not history:
            del state['admission_history']
    custody.publish(STATE / RUN_STATE, state)


def rollback():
    """Only an empty, drained profile can be projected back to a v1 reader."""
    platform.prepare_state(STATE)
    with platform.open_lock(STATE / 'watcher.lock') as lock:
        platform.lock_exclusive(lock)
        state = load_run_state()
        if (state.get('unreadable') or state.get('pending') or state.get('hold') or state['issues']
                or custody.excluded(state) or (state.get('source_activation') or {}).get('pending_reconciliation')
                or state.get('last_run') or platform.native_journal(ROOT, STATE).exists()
                or (STATE / 'coordinator.jsonl').exists() or (STATE / 'worker-links').exists()
                or (STATE / 'dependency-wakes.json').exists()):
            raise RuntimeError('Existing work or evidence. Roll back only to a compatible reader with this profile intact.')
        if state['version'] != custody.VERSION or not (STATE / RUN_STATE).exists():
            raise RuntimeError('No current recovery state to roll back')
        if set(state) - {'version', 'issues', 'pending', 'hold', 'recovery_checks', 'recovery_refs'}:
            raise RuntimeError('Additional evidence requires a compatible reader')
        custody.publish(STATE / RUN_STATE, dict(state, version=1))
        print('Empty recovery state now uses v1. Enrollment and other profile files are unchanged.')


def native_session():
    try:
        with platform.private_read(STATE / 'coordinator.jsonl', limit=2**63-1) as source:
            session = None
            for line in source.read(65536).splitlines():
                try:row=json.loads(line)
                except ValueError:continue
                value=row.get('thread_id') if isinstance(row,dict) and row.get('type')=='thread.started' else None
                if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{8,128}', value):
                    if session and session != value:
                        return None
                    session = value
            return session
    except (OSError,ValueError,AttributeError,RuntimeError):
        return None


def journal_checkpoint():
    journal = platform.native_journal(ROOT, STATE)
    try:
        info=journal.stat()
        return {'inode':info.st_ino,'offset':info.st_size}
    except FileNotFoundError:
        return {'inode':None,'offset':0}


def ownership_hold(session, previous=None, repositories=None, checkpoint=None, *, state=None, proof=None):
    """Existing native hooks supply possible active ownership, never task success."""
    if not session:
        return previous
    active=set((previous or {}).get('agents',[]))
    calls = dict((previous or {}).get('calls', {}))
    started = set((previous or {}).get('started', active))
    stopped = set((previous or {}).get('stopped', []))
    proof = proof or (previous or {}).get('proof')
    cursor=(previous or {}).get('journal_cursor') or checkpoint or {'inode':None,'offset':0}
    incomplete=False
    lost=(previous or {}).get('history_lost',False)
    try:
        journal_path = platform.native_journal(ROOT, STATE)
        platform.check_private(journal_path)
        with platform.private_read(journal_path, limit=2**63-1) as journal:
            info=os.fstat(journal.fileno());size=info.st_size
            if cursor.get('inode') not in (None,info.st_ino) or size<cursor.get('offset',0):
                lost=True;cursor={'inode':info.st_ino,'offset':0}
            journal.seek(cursor.get('offset',0))
            data=journal.read(256*1024)
            # Do not consume a partial final event; reread it after append.
            if data and not data.endswith(b'\n'):
                end=data.rfind(b'\n');data=data[:end+1]if end>=0 else b''
            cursor={'inode':info.st_ino,'offset':cursor.get('offset',0)+len(data)}
            incomplete=cursor['offset']<size
            for line in data.splitlines():
                try:row=json.loads(line)
                except (ValueError,UnicodeError):lost=True;continue
                if not isinstance(row,dict):lost=True;continue
                agent=row.get('agent_id')
                if row.get('event')in {'subagent_started','subagent_stopped'} and (not isinstance(row.get('session_id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}',row['session_id'])):lost=True;continue
                if row.get('session_id')!=session:continue
                if row.get('event') in {'subagent_started','subagent_stopped'} and (not isinstance(agent,str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}',agent)):
                    lost=True;continue
                event = row.get('event')
                if event == 'subagent_started':
                    active.add(agent)
                    started.add(agent)
                    stopped.discard(agent)
                elif event == 'subagent_stopped':
                    active.discard(agent)
                    stopped.add(agent)
                elif event in ('spawn_attempted', 'spawned'):
                    # Bind only by native call digest. Names and timestamps
                    # never identify a process or establish that it started.
                    call = row.get('call_digest') or f'legacy-{len(calls)}'
                    if not isinstance(call, str):
                        lost = True
                        continue
                    info = calls.setdefault(call, {})
                    if info.get(event) or (event == 'spawn_attempted' and info.get('spawned')):
                        lost = True
                        continue
                    ref = reference(row.get('source_issue'))
                    if ref:
                        key = f'{ref[0]}#{ref[1]}'
                        if info.setdefault('issue', key) != key:
                            lost = True
                    info[event] = True
                    if event == 'spawned' and isinstance(agent, str) and agent:
                        info['agent'] = agent
    except (OSError, ValueError, RuntimeError):
        incomplete = True
    # Reuse the existing native worker-link receipt contract. A fresh exact
    # claim match scopes ownership; it does not assert the worker is alive/done.
    receipts={}
    mapped = {}
    directory=STATE/'worker-links'
    try:
        meta=directory.lstat()
        if not stat.S_ISDIR(meta.st_mode) or directory.is_symlink():
            raise ValueError('Untrusted worker-link directory')
        if platform.platform_name() == 'windows':
            platform.check_private(directory, directory=True)
        elif meta.st_uid != os.getuid() or meta.st_mode & 0o077:
            raise ValueError('Untrusted worker-link directory')
        for path in sorted(directory.glob('*.json'))[:32]:
            try:
                with platform.private_read(path, 16384) as file:receipt=json.load(file)
                agent=receipt.get('threadId')
                if set(receipt)=={'version','repository','number','threadId','claim'} and receipt.get('version')==1 and agent in active and isinstance(receipt.get('repository'),str) and REPO.fullmatch(receipt['repository']) and receipt['repository'].lower() in {r.lower()for r in repositories or []} and type(receipt.get('number'))is int and receipt['number']>0:
                    if agent in receipts:
                        lost = True
                    receipts[agent]=receipt
            except (OSError,ValueError,TypeError,AttributeError,RuntimeError):pass
    except (OSError,ValueError,RuntimeError):pass
    if receipts:
        snapshots=read_dispositions([f"{r['repository'].lower()}#{r['number']}"for r in receipts.values()])
        for agent,receipt in receipts.items():
            value=snapshots.get(f"{receipt['repository'].lower()}#{receipt['number']}",{})
            claims=value.get('_claims',[])
            current={'body':claims[-1]['body'],'url':claims[-1]['url']}if claims else None
            if set(value.get('labels',[])) & {'status:ready','status:blocked','status:awaiting-merge'}:continue
            if current and 'status:in-progress'in value.get('labels',[]) and receipt.get('claim')==current:
                mapped[agent] = f"{receipt['repository'].lower()}#{receipt['number']}"
    if state is not None and not incomplete and not lost:
        for info in calls.values():
            if info.get('agent') in active and info.get('issue'):
                if mapped.setdefault(info['agent'], info['issue']) != info['issue']:
                    lost = True
    if state is not None and not incomplete and not lost:
        if custody.lifetime(proof) == 'absent':
            # The native workers run inside this exact coordinator process.
            # This does not prove publication or authorize source removal.
            active.clear()
        # Keep the exact scoped check after the broader ownership hold lifts.
        for agent, key in mapped.items():
            active.discard(agent)
            if not any(info.get('agent') == agent and info.get('issue') == key for info in calls.values()):
                calls['receipt-' + agent] = {'agent': agent, 'issue': key}
        for call, item in calls.items():
            key = item.get('issue')
            if not key:
                continue
            agent = item.get('agent')
            kind = ('worker_stopped' if agent in stopped and agent in started else
                    'worker_started' if agent in started else
                    'spawn_returned' if item.get('spawned') else 'spawn_uncertain')
            check = dict(kind=kind, session=session, call=call, issues=[key],
                         verify_exit=True, proof=proof, agents=[agent] if agent else [])
            checks = state.setdefault('recovery_checks', [])
            if not any((r.get('session'), r.get('call')) == (session, call) for r in checks):
                checks.append(check)
        state['worker_evidence'] = {'attempts': sum(bool(c.get('spawn_attempted')) for c in calls.values()),
                                    'returns': sum(bool(c.get('spawned')) for c in calls.values()),
                                    'starts': len(started), 'stops': len(stopped)}
    return {'reason':'native_worker_history_incomplete'if incomplete or lost else'unmapped_native_worker_ownership','session':session,'agents':sorted(active),'journal_cursor':cursor,'history_lost':lost,
            'calls': calls, 'started': sorted(started), 'stopped': sorted(stopped), 'proof': proof,
            'next_action':'Graph must reconcile/resume the existing native session and worker claims; preserve workers. Complete hook reads plus matching stop/verified claim scope can resolve this ownership hold, not product correctness. If history was lost, verify actual native ownership/effects before repairing the local diagnostic.'} if active or incomplete or lost else None


def local_ownership_hold():
    # Reuse shared journal semantics; no receipt/GitHub queries during CLI control.
    state = load_run_state()
    if state.get('pending') or state.get('recovery_checks') or state.get('recovery_refs'):
        return 'Prior coordinator effects await shared-engine reconciliation'
    if state.get('hold') and not state['hold'].get('session'):
        return state['hold']['reason']  # A readable newer journal is not reconciliation of an unknown prior launch.
    log = STATE / 'coordinator.jsonl'
    try:
        journal = platform.native_journal(ROOT, STATE)
        if not log.exists() and not log.is_symlink():
            if state.get('last_run') or journal.exists() or journal.is_symlink():
                return 'Prior native ownership evidence missing; preserve installation'
            return state.get('hold', {}).get('reason') if state.get('hold') else None
        platform.check_private(log)
        with log.open('rb') as file:
            file.read(1)  # A directory/denied read must never become worker absence.
        session = native_session()
        if not session:
            return 'Prior native session identity unavailable; preserve installation'
        platform.check_private(journal)
        with journal.open('rb') as file:
            file.read(1)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return 'Prior native journal/log unreadable; worker ownership unknown'
    hold = ownership_hold(session, state.get('hold'), repositories=[])
    return hold.get('reason') if hold else None


def clean_source(value):
    return {k:v for k,v in value.items() if not k.startswith('_')}


def unresolved_record(key, observed, pending, parent=None):
    return {'issue':key,'observation':clean_source(observed),'ready_epoch':observed.get('ready_epoch') or pending.get('before',{}).get(key,{}).get('ready_epoch'),
            'quarantined':True,
            'last_checked':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'exit_status':pending.get('exit_status'),
            'coordinator_session':pending.get('native_thread_id'),'parent_scope':parent,
            'next_action':'Graph: reread actual issue/claim/child effects and native ownership; resume existing work or apply the normal concrete GitHub lifecycle. A new verified ready-label epoch permits reconsideration; timestamps, comments, restart and graph start do not.'}


def refused_before_session(pending, proof):
    """Classify one known native refusal. This never releases a hold."""
    try:
        if (pending.get('exit_status') != 1 or pending.get('launch_error')
                or pending.get('native_thread_id') or custody.lifetime(proof) != 'absent'
                or pending.get('journal_checkpoint') != journal_checkpoint()):
            return False
        with platform.private_read(STATE / 'coordinator.jsonl', 4096) as log:
            return log.read().splitlines() == [
                b'Not inside a trusted directory and --skip-git-repo-check was not specified.']
    except (OSError, ValueError, RuntimeError):
        return False


def reconcile_run(state, pending, repositories, held=()):
    proof = pending.get('process') or custody.legacy_proof(STATE, 'admission', pending.get('admission_id'))
    if (state.get('hold') or {}).get('reason') == 'native_pre_session_refusal':
        return
    if pending.get('pre_launch_failure'):
        reporting.remember(state, pending, {})
        state['pending'] = None
        state['last_launch_error'] = 'before_process_creation'
        save_run_state(state)
        return
    if pending.get('admission_id') and pending.get('exit_status') is None:
        if custody.lifetime(proof) != 'absent':
            # Preserve the complete pending admission, including its journal
            # checkpoint. Never overwrite its log while its owner may survive.
            return
    session = native_session()
    if session == pending.get('prior_session') or 'prior_session' not in pending:
        session = None
    if session:
        pending['native_thread_id'] = session
    elif not state.get('hold') and refused_before_session(pending, proof):
        state['hold'] = {'reason': 'native_pre_session_refusal',
                         'next_action': 'Preserve the admission, client log and journal. Reconcile prior effects '
                                        'with the operator and verify Git context before any recovery.'}
        save_run_state(state)
        return
    refs=pending['issues']
    scope={r.lower()for r in repositories}
    current=[key for key in refs if reference(key) and reference(key)[0]in scope]
    # Keep unrelated activation and retirement batches from exhausting the
    # per-repository read cap before the fresh claims have been checked.
    fresh = set(pending.get('ready_issues', [])) & set(current)
    observed = read_dispositions(fresh) if fresh else {}
    observed.update(read_dispositions(set(current) - fresh))
    for key in set(refs)-set(current):
        if reference(key) and reference(key)[0] in held:
            # Identity failure is not a revocation. Retain any original evidence.
            value = pending.get('before', {}).get(key, {})
            observed[key] = dict(value, disposition='unknown_identity')
            continue
        observed[key]={'disposition':'unknown_identity','ready_epoch':None,'labels':[],'related':[],'claim_fingerprint':None}
    resolved={'claimed','awaiting_merge','blocked','closed','removed_from_eligible_scope'}
    ready_scope=set(pending.get('ready_issues',refs))
    fields=('disposition','labels','claim_fingerprint','related','handoff_links')
    effects={key for key,value in observed.items() if key in ready_scope and not value['disposition'].startswith('unknown') and
             any(value.get(field)!=pending.get('before',{}).get(key,{}).get(field) for field in fields)}
    for key,value in observed.items():
        if value['disposition'] == 'unknown_identity' and key in state['issues']:
            state['issues'][key]['quarantined'] = True
            continue
        retirement_pending = (key in pending.get('retirements', []) or value.get('retirement') == 'pending'
                              or state['issues'].get(key, {}).get('observation', {}).get('disposition')
                              == 'retirement_handoff_unresolved') and value.get('retirement') != 'complete'
        if retirement_pending:
            value = dict(value,disposition='retirement_handoff_unresolved')
        if value['disposition'] in resolved:
            state['issues'].pop(key,None)
        elif pending.get('exit_status') == 0 and effects and key in ready_scope and key not in effects and value['disposition']=='ready' and pending.get('before',{}).get(key,{}).get('disposition')=='ready' and not state['issues'].get(key,{}).get('independent_reconsideration_used'):
            # Actual effects narrow this run to another scope. Do not quarantine
            # untouched unassigned B/C merely because A partially failed.
            record=unresolved_record(key,value,pending)
            record.update(quarantined=False,independent_reconsideration_used=True,
                          next_action='Unassigned ready source had no effects while another scope changed. One normal independent consideration remains; this is not product completion or a retry timer.')
            state['issues'][key]=record
        else:
            previous = state['issues'].get(key, {})
            record = {**previous, **unresolved_record(key,value,pending,previous.get('parent_scope'))}
            remember_claim(record, previous.get('observation', {}))
            remember_claim(record, pending.get('before', {}).get(key, {}))
            remember_claim(record, value)
            state['issues'][key] = record
    # A linked new ready child is not completion of an unresolved parent transition.
    related={ref:key for key,value in observed.items() if value['disposition'] not in resolved for ref in value.get('related',[]) if ref not in observed and ref not in state['issues'] and reference(ref) and reference(ref)[0] in scope}
    if related:
        extra = read_dispositions(sorted(related)[:custody.BATCH])
        for key, parent in related.items():
            value = extra.get(key, {'disposition': 'unknown_read_cap'})
            if value['disposition'] not in resolved and key not in state['issues']:
                state['issues'][key] = unresolved_record(key, value, pending, parent)
    if (platform.platform_name() == 'windows' or proof) and not session and not pending.get('pre_launch_failure'):
        state['hold'] = {'reason': 'native_session_identity_unverified',
                         'next_action': 'Reconcile prior launch and protected log. Never infer ownership from a prior session.'}
    # Never reuse an older run's worker counts when a journal is incomplete.
    state.pop('worker_evidence', None)
    if session and not state.get('hold'):
        state['hold'] = ownership_hold(session, repositories=repositories, checkpoint=pending.get('journal_checkpoint'),
                                       state=state, proof=proof)
    # Never lose a published claim just because native attribution was
    # unavailable (including a name-only return), or a source read failed.
    for key in ready_scope:
        value = observed.get(key, {})
        unread = value.get('disposition', 'unknown').startswith('unknown')
        changed = value.get('claim_fingerprint') and value.get('claim_fingerprint') != pending.get('before', {}).get(key, {}).get('claim_fingerprint')
        if key not in custody.waiting(state) and (unread or changed):
            state.setdefault('recovery_checks', []).append({
                'kind': 'claim_without_launch_evidence' if changed else 'unavailable_read',
                'issues': [key], 'session': session, 'proof': proof, 'verify_exit': bool(changed or proof)})
    # An admission for diagnosis is consumed only once its source effects
    # have been read. Unavailable reads stay separate from fresh eligibility.
    resumed = set(pending.get('recovery_issues', []))
    if resumed:
        for key in resumed:
            if observed.get(key, {}).get('disposition', 'unknown').startswith('unknown'):
                state.setdefault('recovery_checks', []).append({'kind': 'revalidate', 'issues': [key]})
        state['recovery_refs'] = sorted(set(state.get('recovery_refs', [])) - resumed)
    for item in state.get('recovery_checks', []):
        for key in item['issues']:
            first = pending.get('before', {}).get(key, {})
            latest = observed.get(key, {})
            remember_claim(item, first if first.get('claim_fingerprint') else latest)
    reporting.remember(state, pending, observed, state.get('worker_evidence'))
    state['last_run'] = {'exit_status': pending.get('exit_status'), 'session': session,
                         'observed_dispositions': {k: v['disposition'] for k, v in observed.items()},
                         'product_correctness': 'not_judged', 'launch_error': pending.get('launch_error'),
                         'admission_id': pending.get('admission_id'), 'process': proof,
                         'profile': pending.get('profile')}
    if pending.get('source_activation'):
        state['source_activation'] = pending['source_activation']
    if pending.get('wake_receipts') is not None:
        state['acknowledged'] = pending['wake_receipts']
    state['pending']=None
    save_run_state(state)
    print('Post-run source disposition: '+json.dumps(state['last_run'],sort_keys=True),flush=True)


def remember_claim(record, value):
    if value.get('claim_fingerprint') and not record.get('original_claim'):
        record['original_claim'] = {k: value[k] for k in ('claim_fingerprint', 'claim_author', 'delivery') if k in value}


def reconcile_checks(state, observed):
    """Exit and a current source read are independent gates. Never infer either."""
    remaining = []
    resume = set(state.get('recovery_refs', []))
    for check in state.get('recovery_checks', []):
        pending = []
        for key in check['issues']:
            value = observed.get(key)
            if value is None or value['disposition'].startswith('unknown'):
                pending.append(key)
                continue
            remember_claim(check, value)
            if check.get('verify_exit'):
                proof = check.get('proof') or custody.legacy_proof(STATE, 'session', check.get('session'))
                if custody.lifetime(proof) != 'absent':
                    pending.append(key)
                    continue
            entry = dict(check, issues=[key])
            history = state.setdefault('recovered', [])
            if entry not in history:
                history.append(entry)
                del history[:-128]
            if value['disposition'] not in {'closed', 'blocked', 'awaiting_merge', 'removed_from_eligible_scope', 'held'}:
                resume.add(key)
        if pending:
            remaining.append(dict(check, issues=pending))
    if state.get('recovery_checks'):
        state['recovery_checks'] = remaining
    if resume:
        state['recovery_refs'] = sorted(resume)


def request_reconciliation(state, key):
    previous = state['issues'].pop(key)
    state.setdefault('recovered', []).append({'kind': 'ready_transition', 'issues': [key],
                                              'original_claim': previous.get('original_claim'),
                                              'prior_scope': previous})
    state['recovery_refs'] = sorted(set(state.get('recovery_refs', [])) | {key})


def refresh_run_state(state, repos, held=()):
    if state.get('unreadable'):
        return False
    recovery = False
    if state.get('pending'):
        reconcile_run(state, state['pending'], repos, held)
        if state.get('pending'):
            return False
    hold = state.get('hold')
    if hold and hold.get('session'):
        state['hold'] = ownership_hold(hold['session'], hold, repos, state=state)
        recovery = state['hold'] is None
    scope = {r.lower() for r in repos}
    # Preserve revoked and temporarily unavailable scopes offline. Revocation
    # changes discovery only. Re-enrollment does not create a clean slate.
    candidates = {key for key in set(state['issues']) | custody.waiting(state)
                  if reference(key)[0] in scope}
    keys = custody.rotate(candidates, state.get('read_after', ''))
    if keys:
        state['read_after'] = keys[-1]
        observed = read_dispositions(keys)
        if not state.get('hold'):
            reconcile_checks(state, observed)
        for key,value in observed.items():
            if key not in state['issues'] or value['disposition'] == 'unknown_read_cap':
                continue
            old=state['issues'][key]
            remember_claim(old, old['observation'])
            remember_claim(old, value)
            old['last_checked']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
            disposition=value['disposition']
            if disposition!='ready' and not old.get('quarantined',True):
                old['quarantined']=True
                old['next_action']=unresolved_record(key,value,{'exit_status':old.get('exit_status')})['next_action']
            old_kind=old['observation']['disposition']
            parent=observed.get(old.get('parent_scope'),{})
            if key in custody.waiting(state):
                old['quarantined'] = True
                continue
            if disposition=='ready' and parent.get('disposition')=='blocked' and key in parent.get('handoff_links',[]) and not state.get('hold'):
                request_reconciliation(state, key)
                recovery=True
            elif (disposition=='ready' and value.get('ready_epoch')
                  and ((old.get('ready_epoch') is not None and value['ready_epoch']!=old['ready_epoch'])
                       or (old.get('ready_epoch') is None and old_kind=='retirement_handoff_unresolved'
                           and value.get('ready_recovery_chronology')=='verified'))
                  and not state.get('hold')
                  and not (old.get('parent_scope') and old['parent_scope'] in state['issues'])):
                # A fresh ready transition requests native reconciliation of the
                # existing claim/source, even while retirement remains pending.
                # It neither disposes source nor proves an old worker has exited.
                request_reconciliation(state, key)
                recovery=True
            elif old_kind=='retirement_handoff_unresolved' and value.get('retirement')!='complete':
                old['observation'] = dict(clean_source(value), disposition='retirement_handoff_unresolved')
                if old.get('ready_epoch') is None:
                    old['next_action'] = ('Graph: reconcile the existing claim/source and native ownership; '
                        'missing ready baseline requires complete comments and label history proving a ready event '
                        'strictly after the latest pending retirement handoff. Chronology: '
                        + value.get('ready_recovery_chronology', 'unavailable')
                        + '. Preserve source and unresolved effects; a wake does not prove worker exit or source retirement.')
            elif old.get('parent_scope') and old['parent_scope'] in state['issues']:
                old['observation']=clean_source(value)
            elif disposition in {'awaiting_merge','blocked','closed','removed_from_eligible_scope'}:
                state['issues'].pop(key,None)
            else:
                old['observation']=clean_source(value)
                old['last_checked']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
                if old.get('ready_epoch') is None and value.get('ready_epoch'):old['ready_epoch']=value['ready_epoch']
    save_run_state(state)
    return recovery


def status_line(text):
    """Plain, width-bounded terminal text; captured protocol never uses this."""
    import shutil
    import textwrap
    width = max(24, min(80, shutil.get_terminal_size().columns))
    print(textwrap.fill(text, width=width, subsequent_indent='  ', break_on_hyphens=False))


def active_work_status(state):
    """Cached lifecycle facts only; receipts/history cannot prove live workers."""
    observations = {key: record['observation'] for key, record in state['issues'].items()}
    for key, value in (state.get('pending') or {}).get('before', {}).items():
        if reference(key) and isinstance(value, dict):
            observations.setdefault(key, value)
    groups = {'Awaiting merge (cached)': [], 'Blocked (cached)': [],
              'Ownership unknown (cached)': []}
    for key, value in sorted(observations.items()):
        kind = value.get('disposition')
        lifecycle = set(value.get('labels', [])) & {'status:ready', 'status:in-progress', 'status:blocked', 'status:awaiting-merge'}
        if kind == 'retirement_handoff_unresolved':
            if lifecycle == {'status:awaiting-merge'}:
                kind = 'awaiting_merge'
            elif lifecycle == {'status:blocked'}:
                kind = 'blocked'
            elif lifecycle & {'status:in-progress', 'status:awaiting-merge'}:
                kind = 'uncertain_claim_or_partial_labels'
        if kind == 'awaiting_merge':
            group = 'Awaiting merge (cached)'
        elif kind == 'blocked':
            group = 'Blocked (cached)'
        elif kind in {'claimed', 'uncertain_claim', 'uncertain_claim_or_partial_labels', 'unknown_awaiting_merge'}:
            group = 'Ownership unknown (cached)'
        else:
            continue
        groups[group].append(key.split('/', 1)[-1])
    status_line('Live worker status unavailable')
    for label, keys in groups.items():
        if keys:
            more = f' (+{len(keys)-3} more)' if len(keys) > 3 else ''
            status_line(label + ': ' + ', '.join(keys[:3]) + more)


def compact_status(state, source):
    """Compose existing local evidence without reconciling or changing it."""
    evidence = source.get('evidence', {})
    revision = evidence.get('running') or evidence.get('installed')
    status_line('Source: ' + source['status'] + (f' · rev {revision[:7]}' if revision else ''))
    hold = state.get('hold')
    if hold:
        status_line('Dispatch: HOLD — ' + hold['reason'])
        # The existing holds all protect uncertain native ownership/effects.
        # Keep their complete repair instructions in the unchanged details JSON.
        status_line('Next: ' + ({
            'native_worker_history_incomplete': 'verify native ownership and effects; preserve assignments.',
            'unmapped_native_worker_ownership': 'reconcile native session and worker claims; preserve assignments.',
            'native_session_identity_unverified': 'verify native launch/session and worker claims; preserve assignments.',
            'unreadable_prior_effects': 'inspect prior native session and issue effects; preserve assignments.',
        }.get(hold['reason']) or hold['next_action']))
    elif state.get('pending'):
        status_line('Dispatch: HOLD — previous coordinator effects await reconciliation')
        status_line('Next: reconcile previous coordinator effects; preserve assignments.')
    elif source['status'] != 'verified':
        status_line('Dispatch: source unverified or watcher stopped')
    else:
        status_line('Dispatch: no hold recorded')
    if source['status'] != 'verified':
        status_line('Check source: graph version --json (watcher/source identity unverified)')
    if (state.get('last_run') or {}).get('launch_error'):
        status_line('Native launch unavailable: repair Codex access and reconcile assignments.')
    active_work_status(state)
    counts = Counter(record['observation']['disposition'] for record in state['issues'].values())
    held = sum(record.get('quarantined', True) for record in state['issues'].values())
    names = {'retirement_handoff_unresolved': 'handoffs', 'unknown_blocked': 'unknown blocked',
             'unknown_read_cap': 'read capped'}
    parts = [f"{count} {names.get(kind, kind.replace('_', ' '))}"
             for kind, count in counts.most_common(3)]
    if len(counts) > 3:
        parts.append(f'{sum(counts.values()) - sum(count for _, count in counts.most_common(3))} other')
    recovery = f'Recovery: {held} held'
    if len(state['issues']) != held:
        recovery += f" · {len(state['issues']) - held} independent consideration remaining"
    if parts:
        recovery += ' · ' + ' / '.join(parts)
    status_line(recovery)
    status_line(f'Worker checks: {len(custody.waiting(state))} · graph status --issue OWNER/REPO#N')
    status_line('Details: graph status --details · source: graph version --json')


def status_report():
    """Versioned, allowlisted projection of local receipts; no runtime probes."""
    report = {'schema_version': 1,
              'diagnostics': {'status': 'missing', 'freshness': 'unknown',
                              'freshness_window_seconds': 300, 'fresh_records': None,
                              'stale_records': None, 'scoped_blocked_count': None},
              'last_coordinator': {'status': 'unavailable', 'exit_status': None,
                                   'freshness': 'unknown', 'product_correctness': 'unknown'},
              'queue': {'status': 'unavailable', 'candidate_count': None, 'blocked_count': None},
              'source_identity': {'status': 'unavailable', 'command': 'graph version --json'},
              'live_workers': 'unknown', 'remote_delivery': 'unknown', 'native_hooks': 'unknown',
              'limits': 'Local historical diagnostics only; scoped records are not queue totals. '
                        'File timestamps do not prove observation time, elapsed runtime or liveness.'}
    try:
        state = custody.read(STATE / RUN_STATE)
        if (not isinstance(state, dict) or type(state.get('version')) is not int
                or state['version'] not in (1, custody.VERSION) or not isinstance(state.get('issues'), dict)
                or not {'pending', 'hold'} <= state.keys()):
            raise ValueError('Invalid receipt')
        custody.validate(state, reference)
        report['dispatch'] = custody.dispatch(state, STOP_REQUEST)
        report['worker_checks'] = len(custody.waiting(state))
        fresh, stale, blocked = 0, 0, 0
        now = time.time()
        for key, record in state['issues'].items():
            if (not isinstance(key, str) or not reference(key) or not isinstance(record, dict)
                    or not isinstance(record.get('observation'), dict)
                    or not isinstance(record['observation'].get('disposition'), str)):
                raise ValueError('Invalid scoped record')
            stamp = record.get('last_checked')
            if not isinstance(stamp, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z', stamp):
                raise ValueError('Invalid observation time')
            parsed = time.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ')
            if time.strftime('%Y-%m-%dT%H:%M:%SZ', parsed) != stamp:
                raise ValueError('Invalid observation time')
            age = now - calendar.timegm(parsed)
            if age < 0:
                raise ValueError('Future observation time')
            if age > 300:
                stale += 1
                continue
            fresh += 1
            blocked += record['observation']['disposition'] == 'blocked'
        report['diagnostics'].update(status='available',
            freshness=('mixed' if fresh and stale else 'stale' if stale else 'fresh' if fresh else 'unknown'),
            fresh_records=fresh, stale_records=stale,
            scoped_blocked_count=blocked if fresh else None)
        last = state.get('last_run')
        # Existing last_run receipts have no completion timestamp. Expose only
        # a valid historical exit code, never session IDs, errors or success claims.
        if isinstance(last, dict) and type(last.get('exit_status')) is int and -255 <= last['exit_status'] <= 255:
            report['last_coordinator'].update(status='last_known', exit_status=last['exit_status'])
    except FileNotFoundError:
        pass
    except (OSError, ValueError, RuntimeError, OverflowError):
        report['diagnostics'].update(status='unavailable', freshness='unknown')
    return report


def run_status(details=False, as_json=False):
    if as_json:
        print(json.dumps(status_report(), indent=2, sort_keys=True))
        return
    state=load_run_state()
    if details:
        print(json.dumps(state, indent=2, sort_keys=True))
        return
    if sys.stdout.isatty():
        compact_status(state, activation_source())
        return
    # Display current read-only evidence, not a saved activation warning from a
    # prior coordinator. Keep that receipt and every recovery gate untouched.
    source = activation_source()
    evidence = source.get('evidence', {})
    print(f"Graph current local source: {source['status']}; service={evidence.get('service', 'unknown')}; "
          f"dirty={evidence.get('dirty', 'unknown')}; runningDirty={evidence.get('runningDirty', 'unknown')}; "
          f"runtimeMatches={evidence.get('runtimeMatches', 'unknown')}")
    print('Graph revisions: '+ '; '.join(f"{label}={evidence.get(key, 'unknown')}" for label,key in
          (('installed','installed'), ('running','running'))))
    if source['status'] == 'unverified':
        print('Graph source activation unverified: '+source['diagnostic'])
        print(source['next_action'])
    if state.get('last_run'):
        print('Graph last coordinator exit: '+str(state['last_run'].get('exit_status'))+'; source dispositions observed, product correctness not judged.')
        if state['last_run'].get('launch_error'):
            print('Graph native launch unavailable: inspect the installed Codex executable/session and reconcile preserved assignments after repair. A genuine source transition can retry; unrelated eligible work remains independent.')
    if state.get('hold'):
        print('Graph dispatch hold: '+state['hold']['reason'])
        print(state['hold']['next_action'])
    else:
        print('Graph dispatch hold: prior coordinator effects await reconciliation' if state.get('pending') else 'Graph dispatch hold: none recorded')
    if state.get('pending'):print('Graph: prior coordinator effects await source reconciliation; no blind replay.')
    counts = Counter(record['observation']['disposition'] for record in state['issues'].values())
    quarantined = sum(record.get('quarantined', True) for record in state['issues'].values())
    print(f"Graph scoped diagnostics: {len(state['issues'])} total; quarantined={quarantined}; "
          f"independent consideration remaining={len(state['issues'])-quarantined}; dispositions: "
          + (', '.join(f'{kind}={count}' for kind,count in sorted(counts.items())) or 'none'))
    examples = {}
    for key,record in sorted(state['issues'].items()):
        examples.setdefault((record['observation']['disposition'], record.get('quarantined', True)), (key,record))
    actions = set()
    for key,record in list(examples.values())[:3]:
        scope='scoped suppression'if record.get('quarantined',True)else'one independent consideration remains'
        print(f"Graph unresolved {key}: {record['observation']['disposition']} ({scope}; last checked {record['last_checked']}; exit {record.get('exit_status')}, not completion)")
        if record['next_action'] not in actions:
            print(record['next_action'])
            actions.add(record['next_action'])
    print(f'Graph worker checks: {len(custody.waiting(state))}. Inspect with graph status --issue OWNER/REPO#N')
    print(f"Graph full recovery details: {(STATE / RUN_STATE).absolute()} (all records preserved; status is read-only)")


def coordinator_prompt(repos: list[str], changes: list[dict] | None = None,
                       retirements: list[dict] | None = None, run_context: dict | None = None) -> str:
    names = "\n".join(f"- {repo}" for repo in repos)
    routing = (
        "The inference_profile in the run context is pinned. Inherit its provider, model, and effort "
        "in all native workers without overrides. Never change approvals, authentication or provider. "
        "Use queue --dispatch-only before new claims and spawns. Require pending for this admitted "
        "coordinator. On any other result preserve custody and request host-side reconciliation. "
        "A configured external authority must separately "
        "approve protected operations. Unavailable or failed integration never grants approval. "
        if (run_context or {}).get('inference_profile') else
        "Choose model and reasoning effort using the Markdown policies. "
    )
    return (
        "You are the Graph Community engineering coordinator. Read AGENTS.md and run "
        "python3 watcher.py library --core before selection and after context loss. "
        "Read relevant topics with library --read POLICY#topic. Use library --packet "
        "ISSUE_URL DELIVERY PLAYBOOK [SKILL ...] for each private native assignment. "
        "Do not load a missing or replaced original. Follow the effective paths below.\n\n"
        + methods.instructions(ROOT, Path(os.environ.get(
            "VEZRYN_GRAPH_LIBRARY", str(CONFIG.parent / "library"))).expanduser()) + "\n"
        "Watcher scope — only these enrollments passed live identity checks. Before claiming, recheck the target in queue --json for verified identity and current enrollment:\n"
        f"{names}\n\n"
        "Dependency reconciliation candidates (observations, not proof of delivery):\n"
        + json.dumps(changes or [], sort_keys=True) + "\n"
        "Observation modes distinguish legacy discovery, current references, explicit None, invalid and unknown. "
        "Null links and stale last-known-good are never a current empty dependency set. "
        "Inspect each referenced CURRENT parent and ALL its prerequisites with live GitHub/source evidence. "
        "A body graph-dependencies declaration overrides historical and reverse text; invalid declarations, "
        "unknown/incomplete reads and native-only discrepancies must be reconciled before requeue. "
        "Retiring an edge requires a source-grounded reason while preserving useful history. "
        "A closed child alone, not-planned closure, draft/unmerged PR or unrelated merge is not accepted delivery. "
        "Requeue only when every blocker for the next engineering step is satisfied; retain genuine founder "
        "decisions and unenrolled dependencies. Follow ISSUE_LIFECYCLE.md for one evidence comment and "
        "blocked-to-ready transition, or state the remaining blocker only if new information warrants a comment. "
        "Never dispatch these blocked candidates directly. Then select from the normal ready queue.\n\n"

        "Source activation candidates are bounded reconsideration, never proof of an unblock. "
        "Read each current blocker, existing claim/handoff and ALL current dependencies. Verify the "
        "required effective installed guidance, actual running process/revision, clean source and live "
        "cross-repository delivery/ancestry. Remote merge or restart alone is insufficient. Keep blocked "
        "on stale/draining/unknown/mismatched/diverged source, other gates, genuine founder-only action "
        "or ambiguous in-flight ownership; record one actionable diagnostic only when evidence changes. "
        "When all next-step gates are satisfied, write one concise evidence comment and clear blocked "
        "and stale reason labels. Resume a verified existing assignment/claim with its exact preserved "
        "source and one accountable owner; keep its original claim immutable, use a separate comment and never create a competing "
        "claim, duplicate specialist work or reset completed progress. Otherwise restore ready for "
        "normal selection. This recovery needs no founder relabeling or routine approval.\n\n"

        "Retirement reconciliation candidates (observations, never deletion authority):\n"
        + json.dumps([{'issue': row['issue']} for row in retirements or []], sort_keys=True) + "\n"
        "Before selection and exit, reconcile these and known worker closeouts using ISSUE_LIFECYCLE.md "
        "and the effective worktree-retirement playbook. Read original claims/handoffs and live PR/issue "
        "outcomes; prove exact repository/branch/worktree ownership, worker/process inactivity, no dependent "
        "users, cleanliness and integration of ALL source. Preserve paused, dirty, active, shared, "
        "unmerged or uncertain work. Do not scan arbitrary old worktrees. Record one actionable reason "
        "when preservation is needed; do not repeat unchanged comments. GitHub branch deletion is not "
        "proof of safe disposal. The watcher only supplies references; native Codex owns Git actions.\n\n"

        "Post-run recovery context (source facts, not product-success judgments):\n"
        + json.dumps(run_context or {}, sort_keys=True) + "\n"
        "The prompt omits unrelated history. Before any claim check queue --json for exclusions "
        "and status --issue OWNER/REPO#N for prior custody. Never claim a quarantined scope. "
        "Respect scoped unresolved issues and preserve surviving workers. Defer awaiting_worker_reads "
        "entirely. recovery_only scopes require native and source reconciliation under the original "
        "claim. Preserve draft-only and staged terms. Verify the actual PR, base, head, checks and "
        "delivery gate. A missing publication response requires remote readback. Never promote a draft. "
        "Check queue --dispatch-only before each new claim or unrelated launch, drain on a stop. "
        "Do not blindly replay "
        "issue creation, dispatch, merges or cleanup. Reconcile actual parent/child claims and effects "
        "through existing native session/GitHub recovery before new work in those scopes. "
        "Unrelated safely independent ready candidates remain useful; no founder approval is needed "
        "for routine source investigation/recovery. A new child or delivery-note edit is not a completed "
        "planning handoff; verify actual lifecycle and next-step eligibility.\n\n"
        "Only start new assignments for open issues marked status:ready in the enrolled "
        "repositories. Never dispatch blocked, already-owned, waiting-to-merge, "
        "or wrong-repository tickets, even when they carry the ready label. "
        "You can read other GitHub issues for dependency context only. "
        "Use your native GitHub tools/gh CLI to inspect the COMPLETE issues, labels, "
        "related PRs and dependencies. Choose priority, one playbook and relevant skills. "
        + routing +
        "Verify native spawn_agent availability before claiming. No shell worker fallback. "
        "Claim each worker issue in GitHub with status:in-progress and a Pacific-time "
        "start comment as described in ISSUE_LIFECYCLE.md. Dispatch independent tasks "
        "to native Codex subagents and continue selecting work "
        "while they operate. Pass each worker the actual issue and the literal selected "
        "playbook and skill instructions. Let workers use normal Codex and GitHub tools "
        "for implementation, validation, PRs, issue comments and labels. Do not "
        "launch independent LLM reviews for routine changes. Do not build new Graph machinery.\n\n"
        "Keep track of active subagents and reconcile completion; do not exit while "
        "your own workers are still active. When no actionable tasks or workers remain, "
        "exit normally. The watcher will relaunch you after a meaningful issue change. "
        "Enrollment is a watcher-discovery filter only, not a GitHub credential or "
        "worker termination control.\n"
    )


class DispatchStopped(RuntimeError):
    pass


def launch(repos: list[str], changes: list[dict] | None = None, lock_fd: int | None = None,
           retirements: list[dict] | None = None, run_context: dict | None = None, *, state) -> int:
    try:
        platform.launch_prerequisites()
        platform.prepare_state(STATE)
        executable = platform.executable("codex")
    except (OSError, RuntimeError) as error:
        state['pending']['pre_launch_failure'] = True
        raise OSError('Launch prerequisites unavailable') from error
    with platform.open_lock(STATE / 'stop-intent.lock') as intent:
        platform.lock_exclusive(intent, blocking=platform.platform_name() == 'linux')
        if STOP_REQUEST.exists():
            raise DispatchStopped('Graph stop requested before native launch')
        # Check again after prerequisites and stop serialization. Preserve the
        # preceding log if inputs or evidence changed after durable admission.
        profile = state['pending'].get('profile')
        try:
            current = inference.admission(CONFIG, STATE, state, executable)
            if current != profile:
                raise inference.Unavailable('Inference selection changed before native launch.')
        except inference.Unavailable as error:
            state['pending']['pre_launch_failure'] = True
            raise OSError(str(error)) from None
        if STOP_REQUEST.exists():
            raise DispatchStopped('Graph stop requested during readiness check')
        identity = state['pending'].get('source_identity')
        if identity and activation_source().get('identity') != identity:
            state['pending']['pre_launch_failure'] = True
            raise OSError('Running source changed during admission. Preserve work and drain.')
        command = [executable, "exec", "--json", *inference.arguments(profile), "-C", str(ROOT), "-"]
        print("Launching native Codex coordinator", flush=True)
        log_path = STATE / 'coordinator.jsonl'
        if log_path.exists() or log_path.is_symlink():
            platform.check_private(log_path)
        environment = {**os.environ, "VEZRYN_GRAPH_ROOT": str(ROOT), "VEZRYN_GRAPH_STATE": str(STATE),
                       "VEZRYN_GRAPH_PYTHON": sys.executable}
        environment.pop('VEZRYN_GRAPH_ADMISSION_ID', None)
        if platform.platform_name() == 'linux' and (profile or {}).get('readiness') == 'native':
            environment['VEZRYN_GRAPH_ADMISSION_ID'] = state['pending']['admission_id']
        with log_path.open("w", encoding="utf-8") as log:
            platform.file_permissions(STATE / "coordinator.jsonl")
            # Preserve the existing lock if the watcher exits before its coordinator.
            with platform.coordinator_launch(lock_fd) as options:
                try:
                    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                                            **options, env=environment)
                except OSError:
                    state['pending']['pre_launch_failure'] = True
                    raise
    assert proc.stdin is not None
    try:
        state['pending']['process'] = {'pid': proc.pid, 'start': platform.process_start(proc.pid)}
        save_run_state(state)
        proc.stdin.write(coordinator_prompt(repos, changes, retirements, run_context).encode("utf-8"))
    finally:
        proc.stdin.close()
    return proc.wait()


def bounded_wakes(runs, previous, observed, changes, closeouts):
    """Replay only unacknowledged transitions. Never consume omitted work."""
    legacy = runs.get('reconciled_wakes') or {}
    acknowledged = set()
    if (isinstance(legacy, dict) and isinstance(legacy.get('admission'), str)
            and legacy['admission'] != previous.get('reconciled-admission')
            and isinstance(legacy.get('digests'), list)
            and all(isinstance(d, str) and re.fullmatch('[a-f0-9]{64}', d) for d in legacy['digests'])):
        acknowledged.update(legacy['digests'])
        observed['reconciled-admission'] = legacy['admission']
    elif 'reconciled-admission' in previous:
        observed['reconciled-admission'] = previous['reconciled-admission']

    def batch(items, key_for):
        result = []
        for item in items:
            key = key_for(item)
            if key in observed and acknowledged:
                encoded = json.dumps([key, observed[key]], sort_keys=True).encode()
                if hashlib.sha256(encoded).hexdigest() in acknowledged:
                    continue
            if len(result) < custody.BATCH:
                result.append(item)
            elif key in previous:
                observed[key] = previous[key]
            else:
                observed.pop(key, None)
        return result

    return (batch(changes, lambda row: row.get('parent') or 'dependency-scan:' + row['repository']),
            batch(closeouts, lambda row: 'retirement:' + row['issue'].lower()))


def acknowledge(runs, observations):
    # If the watcher died after reconciliation, finish only the receipt write.
    # Idempotent even when that write succeeded but the second commit failed.
    if 'acknowledged' in runs:
        observations = runs['acknowledged']
        save_observations(observations)
        del runs['acknowledged']
        save_run_state(runs)
    return observations


def watch(interval: int, once: bool) -> None:
    platform.require("runtime_lock")
    platform.prepare_state(STATE)
    platform.native_journal(ROOT, STATE)  # Refuse unresolved source-local history.
    with platform.open_lock(STATE / "watcher.lock") as lock:
        try:
            platform.lock_exclusive(lock)
        except BlockingIOError as error:
            raise RuntimeError("Graph watcher is already running") from error
        runs = load_run_state()
        if runs.get('unreadable'):
            raise RuntimeError(runs['hold']['next_action'])
        # Preserve the v1 reader's only recovery path until the operator
        # verifies old work and explicitly adopts a qualified selection.
        if runs['version'] == 1 and inference.legacy_selection(STATE, runs):
            raise inference.Unavailable(inference.TRANSITION)
        from graph_update import record_launch
        record_launch()
        try:
            observations = custody.read(STATE / 'dependency-wakes.json')
            if not isinstance(observations, dict):
                raise ValueError("Invalid dependency wake receipts")
        except FileNotFoundError:
            observations = {}
        while True:
            if STOP_REQUEST.exists():
                print("Graph stopping: no new assignments", flush=True)
                return
            bindings, held = verified_scope()
            repos = list(bindings)
            recovery = refresh_run_state(runs, repos, held)
            if runs.get('pending'):
                print('Prior host active or unverified. Retain pending admission and inspect its lifetime.', flush=True)
                if once:
                    return
                for _ in range(interval):
                    if STOP_REQUEST.exists():
                        return
                    time.sleep(1)
                continue
            observations = acknowledge(runs, observations)
            issues, failures = backlog(repos)
            dependencies, changes, dependency_failures = dependency_changes(repos, observations)
            retirements, closeouts, retirement_failures = retirement_changes(repos, observations)
            if retirement_failures:
                print(f'Retirement reads incomplete: {retirement_failures}. Preserve existing source.', flush=True)
            # Do not mark a partial blocked index fully reconciled.
            for name in held:
                dependencies['dependency-scan:' + name] = {'status': 'unknown'}
            previous_source = runs.get('source_activation') or observations.get('runtime-source', {})
            current_source = activation_source()
            activation, source_changes = activation_changes(current_source, dependencies, {'runtime-source': previous_source})
            deferred = custody.waiting(runs)
            source_changes = [c for c in source_changes if c['parent'] not in deferred][:custody.BATCH]
            # Keep wake receipts for temporarily inaccessible scopes, but never
            # pass those stale retirements to the coordinator.
            retained = {k: v for k, v in observations.items()
                        if k.removeprefix('retirement:').split('#')[0] in held}
            observed = {**retained, **dependencies, **retirements, 'runtime-source': activation}
            scope = {repo.lower() for repo in repos}
            resume = {k for k in runs.get('recovery_refs', []) if reference(k)[0] in scope} - deferred
            recovery = recovery or bool(resume)
            changes = [change for change in changes if change.get('parent') not in deferred]
            closeouts = [item for item in closeouts if item['issue'].lower() not in deferred]
            changes, closeouts = bounded_wakes(runs, observations, observed, changes, closeouts)
            changes.extend(source_changes)
            retirements = {item['issue'].lower(): item for item in closeouts}
            for key in deferred:
                for name in (key, 'retirement:' + key):
                    if name in observations:
                        observed[name] = observations[name]
                    else:
                        observed.pop(name, None)
            if activation != observations.get('runtime-source') and activation['status'] == 'unverified':
                print('Source activation unverified: '+activation['diagnostic']+'; '+activation['next_action'], flush=True)
            if runs.get('source_activation') != activation:
                runs['source_activation'] = activation
                save_run_state(runs)
            if source_changes:
                # Remove only admitted parents. The unabridged list remains on
                # disk until the corresponding admission is reconciled.
                admitted = {change['parent'] for change in source_changes}
                activation = dict(activation, pending_reconciliation=[
                    key for key in activation['pending_reconciliation'] if key not in admitted])
                observed['runtime-source'] = activation
            if dependency_failures:
                print(f'Dependency observations incomplete: {dependency_failures}; unknown/stale, never cleared', flush=True)
            if STOP_REQUEST.exists():
                print("Graph stopping: no new assignments", flush=True)
                return
            excluded = custody.excluded(runs)
            eligible = [issue for issue in issues if issue_key(issue) not in excluded]
            if repos and not runs.get('hold') and (eligible or changes or closeouts or recovery):
                # The scan can be long. Check both the live namespace and the
                # exact local binding again before persisting a launch.
                # Rotate fresh and recovery reads independently so a prefix
                # of failed reads cannot starve the rest of either queue.
                fresh = custody.rotate({issue_key(i) for i in eligible}, runs.get('ready_after', ''))
                if fresh:
                    runs['ready_after'] = fresh[-1]
                recovery_batch = custody.rotate(resume, runs.get('resume_after', ''))
                if recovery_batch:
                    runs['resume_after'] = recovery_batch[-1]
                before = read_dispositions(fresh)
                before.update(read_dispositions(recovery_batch))
                eligible = [i for i in eligible if before.get(issue_key(i), {}).get('disposition') == 'ready'
                            and before[issue_key(i)].get('retirement') != 'pending'
                            and not before[issue_key(i)].get('claim_fingerprint')]
                resume = {key for key in recovery_batch
                          if not before.get(key, {}).get('disposition', 'unknown').startswith('unknown')}
                # Existing claims or pending source are never new assignments.
                resume.update(key for key in fresh if before.get(key, {}).get('disposition') == 'ready'
                              and (before[key].get('claim_fingerprint') or before[key].get('retirement') == 'pending'))
                recovery = bool(resume)
                refs = {issue_key(i) for i in eligible} | resume | set(retirements)
                refs.update(change['parent'] for change in changes if reference(change.get('parent', '')))
                before.update(read_dispositions(refs - before.keys()))
                before = {k: v for k, v in before.items() if k in refs}
                save_run_state(runs)
                confirmed, _ = verified_scope(bindings)
                if confirmed != bindings:
                    # Dependency and retirement evidence can span repositories.
                    # Rebuild it next scan. Independent ready work can proceed.
                    observed = observations
                    repos = list(confirmed)
                    scope = {repo.lower() for repo in repos}
                    eligible = [issue for issue in eligible if issue['repo'] in confirmed]
                    refs = {issue_key(issue) for issue in eligible}
                    before = {k: v for k, v in before.items() if k in refs}
                    changes, source_changes, closeouts, retirements, recovery, resume = [], [], [], {}, False, set()
            outage = None
            work = repos and (eligible or changes or closeouts or recovery)
            if current_source['status'] != 'verified':
                outage = 'Running source changed or unknown. Preserve work and inspect graph version --json.'
            elif (work and (runs.get('selection') or {}).get('readiness') == 'native'
                  and current_source.get('kind') == 'archive'):
                outage = 'Native execution requires a verified Git checkout. Preserve the archive and follow the install guide.'
            elif work and not runs.get('hold'):
                if STOP_REQUEST.exists():
                    print('Graph stopping: no new assignments', flush=True)
                    return
                try:
                    profile = inference.admission(CONFIG, STATE, runs)
                except inference.Unavailable as error:
                    outage = str(error)
            if runs.get('hold'):
                print('Dispatch held: '+runs['hold']['reason']+'; workers preserved; use graph status',flush=True)
            elif outage:
                print(f'Dispatch held. {outage}', flush=True)
            elif work:
                # One gate with the idle updater. Never create pending effects or
                # launch after an automatic/manual stop wins this boundary.
                with platform.open_lock(STATE / 'dispatch.lock') as dispatch:
                    try:
                        platform.lock_exclusive(dispatch)
                    except BlockingIOError:
                        print('Dispatch gate busy; no coordinator launched', flush=True)
                    else:
                        if STOP_REQUEST.exists():
                            print('Graph stopping: no new assignments', flush=True)
                            return
                        pending = {'admission_id': uuid.uuid4().hex, 'source_identity': current_source['identity'],
                                   'admitted_at': int(time.time()), 'profile': profile, 'recovery_issues': sorted(resume),
                                   'issues':sorted(refs), 'repositories':repos, 'prior_session':native_session(),
                                   'ready_issues':[issue_key(i)for i in eligible],
                                   'source_activation':activation if source_changes else None,
                                   'wake_receipts': observed,
                                   'journal_checkpoint':journal_checkpoint(),
                                   'before':{k:clean_source(v) for k,v in before.items()},
                                   'retirements':[item['issue'].lower() for item in retirements.values() if reference(item.get('issue',''))],
                                   'exit_status':None}
                        if len(json.dumps(observed, sort_keys=True, allow_nan=False).encode()) > custody.LIMIT:
                            raise RuntimeError('Wake records exceed the private file limit. Preserve existing custody.')
                        if (profile or {}).get('readiness') == 'native':
                            pending['watcher'] = {'pid': os.getpid(), 'start': platform.process_start(os.getpid())}
                        runs['pending'] = pending
                        save_run_state(runs)  # Durable before launch: restart must reconcile, never blindly replay.
                        context = {'inference_profile': profile, 'ready_candidates':[issue_key(i) for i in eligible],
                                   'scoped_unresolved': sorted(refs & excluded),
                                   'excluded_count': len(excluded),
                                   'resume_existing_session':(runs.get('last_run') or {}).get('session'),
                                   'source_activation': {k: activation[k] for k in ('status', 'identity', 'running', 'guidance')
                                                         if k in activation},
                                   'recovery_only': sorted(resume),
                                   'awaiting_worker_reads': sorted(k for k in deferred if reference(k)[0] in scope)[:custody.BATCH],
                                   'awaiting_worker_read_count': len(deferred),
                                   'source_recovery_event':recovery}
                        try:
                            pending['exit_status'] = launch(repos, changes, lock.fileno(), list(retirements.values()), context, state=runs)
                        except DispatchStopped:
                            runs['pending'] = None  # No launch/log replacement occurred.
                            save_run_state(runs)
                            print('Graph stopping: no new assignments', flush=True)
                            return
                        except OSError as error:
                            pending['launch_error'] = 'native_launch_unavailable'
                            print(f'Native coordinator launch unavailable: {error}', file=sys.stderr, flush=True)
                        save_run_state(runs)
                        verified, unavailable = verified_scope(confirmed)
                        reconcile_run(runs, pending, list(verified), unavailable)
                        # Receipt acknowledgment records a checked source/diagnostic, never semantic success.
                        observations = acknowledge(runs, observations)
                        print(f"Coordinator exit diagnostic: {pending.get('exit_status')} (not completion)",flush=True)
            elif not issues and failures == 0 and not held:
                print('No status:ready issues in enrolled repositories',flush=True)
            elif not eligible and issues:
                print('Ready work has scoped unresolved dispositions; independent new work remains eligible; use graph status',flush=True)
            if not outage and not changes and not closeouts and not runs.get('pending') and observations != observed:
                observations = observed
                save_observations(observations)
            if once:
                return
            for _ in range(interval):
                if STOP_REQUEST.exists():
                    print("Graph stopping: no new assignments", flush=True)
                    return
                time.sleep(1)


def admitted_coordinator(runs):
    """Recognize an existing native admission, without creating a new one."""
    import fcntl
    import graph_update

    pending = runs.get('pending') or {}
    process = pending.get('process') or {}
    selected = runs.get('selection') or {}
    thread = os.environ.get('CODEX_THREAD_ID')
    admission = os.environ.get('VEZRYN_GRAPH_ADMISSION_ID', '')
    if not (runs['version'] == 2 and re.fullmatch('[0-9a-f]{32}', admission)
            and admission == pending.get('admission_id') and thread and thread == native_session()
            and 'prior_session' in pending and thread != pending['prior_session']
            and pending.get('exit_status', False) is None and not pending.get('launch_error')
            and not pending.get('pre_launch_failure') and type(process.get('pid')) is int
            and process['pid'] > 0 and isinstance(process.get('start'), str) and process['start']
            and selected.get('readiness') == 'native' and selected == pending.get('profile')):
        return False
    info = STATE.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        return False
    # Both locks span the native process wait. A stale state file or a
    # previously matching session alone cannot establish this boundary.
    for name in ('watcher.lock', 'dispatch.lock'):
        with platform.private_read(STATE / name) as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            return False
    receipt = custody.read(STATE / 'watcher-launch.json')
    source = graph_update.source_identity(admitted_sandbox=True)
    revision = graph_update.installed(source)
    guidance = graph_update.guidance_digest()
    identity = hashlib.sha256(json.dumps([revision, source['manifest_sha256'], guidance]).encode()).hexdigest()
    active = runs.get('source_activation') or {}
    if not (revision and source['kind'] == 'git' and receipt.get('version') == 2 and receipt.get('installed') == revision
            and type(receipt.get('pid')) is int and receipt['pid'] > 0
            and isinstance(receipt.get('start'), str) and receipt['start']
            and pending.get('watcher') == {'pid': receipt['pid'], 'start': receipt['start']}
            and receipt.get('runtime') == graph_update.runtime_hash()
            and receipt.get('manifest') == source['manifest_sha256'] and receipt.get('guidance') == guidance
            and all(receipt.get(k) == v for k, v in graph_update.local_context().items())
            and type(receipt.get('launchedAt')) is int and type(pending.get('admitted_at')) is int
            and 0 < receipt['launchedAt'] <= pending['admitted_at'] <= time.time()
            and active.get('status') == 'verified' and active.get('identity') == identity == pending.get('source_identity')):
        return False
    policy = {}
    inference.resolve(inference.inventory(CONFIG), selected['name'], pinned=selected, admitted=True, policy=policy)
    inference.check_observations(STATE, selected)
    return policy == runs.get('execution_policy')


def dispatch_status():
    runs = load_run_state()
    view = custody.dispatch(runs, STOP_REQUEST)
    if view not in ('no_global_hold', 'pending'):
        return view
    try:
        bound = platform.platform_name() == 'linux' and (
            'VEZRYN_GRAPH_ADMISSION_ID' in os.environ or
            ('CODEX_THREAD_ID' in os.environ and view == 'pending'
             and ((runs.get('pending') or {}).get('profile') or {}).get('readiness') == 'native'))
        if bound:
            valid = admitted_coordinator(runs)
        else:
            inference.admission(CONFIG, STATE, runs)
            identity = (runs.get('pending') or {}).get('source_identity')
            valid = not identity or activation_source().get('identity') == identity
    except (inference.Unavailable, *inference.READ_ERRORS, AttributeError, KeyError):
        valid = False
    latest = load_run_state()
    current = custody.dispatch(latest, STOP_REQUEST)
    if current not in ('no_global_hold', 'pending'):
        return current
    return current if valid and latest == runs else 'held'


def adopt_native(runs, data, args):
    # The caller owns the lifetime lock. Only one atomic state save follows.
    def evidence():
        try:
            return inference.adoption_evidence(CONFIG, STATE, runs, data, args.name, args.previous_config,
                                               native_session(), args.work_root, args.previous_journal)
        except (*inference.READ_ERRORS, AttributeError, KeyError, subprocess.SubprocessError):
            raise inference.Unavailable('Verify the retained private v1 profile, launch and selection evidence.') from None

    original = evidence()
    policy = {}
    profile = inference.resolve(data, args.name, renew=True, policy=policy)
    window = original['last_run']['profile'].get('window')
    inference.require(window is None or type(window) is int and window == profile['window'],
                      'Restore the previously admitted context window.')
    inference.check_observations(STATE, profile)
    inference.require(load_run_state() == runs and original == evidence(),
                      'Prior custody changed during adoption. Preserve both installations.')
    # Preserve fields that the first new reconciliation will replace.
    runs.update(prior_installation=original, execution_policy=policy, selection=profile)
    return profile


def inference_command(args):
    try:
        if args.action in ('use', 'adopt'):
            platform.prepare_state(STATE)
            with platform.open_lock(STATE / 'watcher.lock') as lock:
                platform.lock_exclusive(lock)
                runs = load_run_state()
                data = inference.inventory(CONFIG)
                if args.action == 'adopt':
                    profile = adopt_native(runs, data, args)
                else:
                    profile = inference.choose(data, STATE, runs, args.name)
                if profile.get('readiness') == 'native' and data != inference.inventory(CONFIG):
                    raise inference.Unavailable('Profile changed during selection. Inspect graph inference list.')
                save_run_state(runs)
                result = {'selected': profile, 'ready': True,
                          'requested_max_threads': runs['execution_policy']['requested_max_threads']}
        else:
            result = inference.report(CONFIG, STATE, load_run_state(), args.action == 'list')
    except BlockingIOError:
        result = {'ready': False, 'reason': 'Stop and drain the watcher before selecting a profile.'}
    except (OSError, RuntimeError, ValueError):
        result = {'ready': False, 'reason': 'Check private state access and watcher ownership.'}
    except inference.Unavailable as error:
        result = {'ready': False, 'reason': str(error)}
    print(json.dumps({'schema_version': 1, **result}, indent=None if args.json else 2))
    return int(result.get('ready') is False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("capabilities", help="Versioned OS capability JSON; no runtime ownership inference")
    sub.add_parser("doctor", help="Read-only accounts-free local preflight; no dispatch").add_argument("--json", action="store_true")
    queue = sub.add_parser("queue", help="Read current GitHub ready-label candidates; no dispatch")
    queue.add_argument("--json", action="store_true")
    queue.add_argument('--dispatch-only', action='store_true', help='Stop, ownership and readiness checks. A selected native route contacts the service.')
    sub.add_parser('rollback-empty', help='Offline transition for an empty v2 state only')
    queue.add_argument("--explain", action="store_true", help="Bounded read-only observed reasons; never eligibility authority")
    report = sub.add_parser('report', help='Read private admission and delivery evidence offline')
    report.add_argument('--issue', help='Filter to OWNER/REPO#N or issue URL')
    report.add_argument('--json', action='store_true')
    status = sub.add_parser("status", help="Read local post-run disposition diagnostics; no network or inference")
    status_format = status.add_mutually_exclusive_group()
    status_format.add_argument("--details", action="store_true")
    status_format.add_argument("--json", action="store_true")
    status_format.add_argument('--issue', help='Local diagnostics for OWNER/REPO#N or issue URL')
    methods.add_options(sub.add_parser('library', help='Read effective guidance and render private worker inserts'))
    routes = sub.add_parser('inference', help='List locally. Native use and status contact the selected service.')
    options = routes.add_subparsers(dest='action', required=True)
    for action in ('list', 'status', 'use', 'adopt'):
        route = options.add_parser(action)
        if action in ('use', 'adopt'):
            route.add_argument('name')
        if action == 'adopt':
            route.add_argument('--previous-config', type=Path, required=True)
            route.add_argument('--work-root', type=Path, help='Verify a single explicit task directory addition')
            route.add_argument('--previous-journal', type=Path, help='Verify prior name-only worker lifecycles')
        route.add_argument('--json', action='store_true')
    repo_cmd = sub.add_parser("repo", help="Manage watched GitHub repositories")
    repo_sub = repo_cmd.add_subparsers(dest="action", required=True)
    for name, help_text in (
            ('add', 'Verify and enroll a new canonical repository'),
            ('bind', 'Verify an existing legacy name or reconcile a same-ID rename'),
            ('revoke', 'Remove a repository from discovery'),
            ('list', 'List configured names locally, including held repositories')):
        p = repo_sub.add_parser(name, help=help_text)
        if name != "list":
            p.add_argument("repository")
    check = repo_sub.add_parser("check", help="Explicit authenticated read-only repository preflight; no dispatch")
    check.add_argument("repository", nargs="?", help="owner/name; omitted checks enrolled repositories only")
    check.add_argument("--json", action="store_true")
    watcher = sub.add_parser("watch", help="Watch GitHub and launch Codex when issues change")
    watcher.add_argument("--interval", type=int, default=180, help="Polling seconds (default: 180)")
    watcher.add_argument("--once", action="store_true", help="Check once, including a coordinator run if needed")
    args = parser.parse_args()
    try:
        if args.command == "capabilities":
            print(json.dumps(platform.capabilities()))
        elif args.command == "doctor":
            print_doctor(args.json)
        elif args.command == "rollback-empty":
            rollback()
        elif args.command == "inference":
            return inference_command(args)
        elif args.command == "queue":
            if args.dispatch_only:
                if args.explain:
                    parser.error('--dispatch-only does not read remote explanations')
                view = dispatch_status()
                print(json.dumps({'schema_version': 1, 'dispatch': view}) if args.json else 'Dispatch: ' + view)
                return 0
            return print_queue(args.json, args.explain)
        elif args.command == "report":
            key = None
            if args.issue is not None:
                ref = reference(args.issue)
                if not ref:
                    parser.error('Expected OWNER/REPO#N or an issue URL')
                key = f'{ref[0]}#{ref[1]}'
            return reporting.display(load_run_state(), key, args.json)
        elif args.command == "status":
            if args.issue is not None:
                ref = reference(args.issue)
                if not ref:
                    parser.error('Expected OWNER/REPO#N or an issue URL')
                custody.issue_status(load_run_state(), f'{ref[0]}#{ref[1]}')
            else:
                run_status(args.details, args.json)
        elif args.command == "library":
            overrides = Path(os.environ.get(
                "VEZRYN_GRAPH_LIBRARY", str(CONFIG.parent / "library"))).expanduser()
            output = methods.render(ROOT, overrides, args)
            if args.packet or args.core or args.read is not None:
                # Preserve UTF-8 and embedded line endings on every host.
                sys.stdout.buffer.write(output.encode('utf-8') + b'\n')
            else:
                print(output)
        elif args.command == "repo":
            if args.action == "check":
                return print_repo_check(args.repository, args.json)
            manage(args.action, getattr(args, "repository", None))
        else:
            if args.interval < 1:
                parser.error("--interval must be positive")
            watch(args.interval, args.once)
    except OSError:
        if args.command != 'repo':
            raise
        print('Enrollment unavailable. Check file access and private configuration.', file=sys.stderr)
        return 1
    except (ValueError, RuntimeError, tomllib.TOMLDecodeError, inference.Unavailable) as error:
        print(error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Watcher interrupted", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

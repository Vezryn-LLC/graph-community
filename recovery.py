"""Local custody records. Only the watcher writes state, under its lifetime lock."""
import json
import os
import tempfile
from pathlib import Path

import graph_platform as platform
import reporting

LIMIT = 2 * 1024 * 1024
VERSION = 2
BATCH = 32


def record_limit(path):
    # One atomic envelope can contain custody, a full wake map, the previous
    # installation and admission evidence. Individual inputs remain bounded.
    return 4 * LIMIT if path.name == 'run-disposition.json' else LIMIT


def publish(path, value):
    """Replace a complete private file. A failed write cannot consume the old one."""
    encoded = json.dumps(value, sort_keys=True, allow_nan=False).encode()
    if len(encoded) > record_limit(path):
        raise RuntimeError('Recovery record too large. Preserve the profile and reconcile pending work.')
    platform.file_target(path)
    fd, name = tempfile.mkstemp(prefix='.recovery-', dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as output:
            platform.file_permissions(tmp)
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        os.replace(tmp, path)
        if os.name == 'posix':
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError('Duplicate recovery field')
        return data
    limit = record_limit(path)
    with platform.private_read(path, limit=limit) as source:
        return json.loads(source.read(limit + 1), object_pairs_hook=unique)


def validate(state, reference):
    """Validate scope before projection. Never drop an unknown field on upgrade."""
    def check(condition):
        if not condition:
            raise ValueError('Invalid recovery record')

    def keys(values):
        check(isinstance(values, list))
        for value in values:
            ref = reference(value)
            check(ref and value == f'{ref[0]}#{ref[1]}')

    check(isinstance(state, dict) and type(state.get('version')) is int
          and state['version'] in (1, VERSION) and {'issues', 'pending', 'hold'} <= state.keys()
          and isinstance(state['issues'], dict) and not state.get('unreadable'))
    check(reporting.valid(state.get('admission_history', []), reference))
    pending, hold = state['pending'], state['hold']
    if pending is not None:
        check(isinstance(pending, dict) and isinstance(pending.get('repositories'), list)
              and all(isinstance(r, str) and reference(r + '#1') for r in pending['repositories'])
              and isinstance(pending.get('before', {}), dict)
              and all(isinstance(v, dict) for v in pending.get('before', {}).values()))
        keys(pending.get('issues'))
        if 'admitted_at' in pending:
            check(type(pending['admitted_at']) is int and pending['admitted_at'] >= 0)
        for field in ('ready_issues', 'recovery_issues', 'retirements'):
            keys(pending.get(field, []))
        check(type(pending.get('pre_launch_failure', False)) is bool)
        if pending.get('pre_launch_failure'):
            check(not pending.get('process') and pending.get('exit_status') is None)
        check(isinstance(pending.get('wake_receipts', {}), dict))
        check(pending.get('exit_status') is None or type(pending['exit_status']) is int)
    if hold is not None:
        check(isinstance(hold, dict) and all(isinstance(hold.get(k), str) and hold[k]
                                           for k in ('reason', 'next_action')))
        check(isinstance(hold.get('agents', []), list) and
              all(isinstance(agent, str) for agent in hold.get('agents', [])))
        check(isinstance(hold.get('calls', {}), dict) and
              all(isinstance(row, dict) for row in hold.get('calls', {}).values()))
        for field in ('started', 'stopped'):
            check(isinstance(hold.get(field, []), list) and all(isinstance(a, str) for a in hold.get(field, [])))
    for field in ('read_after', 'ready_after', 'resume_after'):
        check(isinstance(state.get(field, ''), str))
    check(isinstance(state.get('acknowledged', {}), dict))
    for row, field in ((pending, 'journal_checkpoint'), (hold, 'journal_cursor')):
        cursor = (row or {}).get(field)
        if cursor is not None:
            check(isinstance(cursor, dict) and type(cursor.get('offset')) is int and cursor['offset'] >= 0)
    keys(list(state['issues']))
    for record in state['issues'].values():
        check(isinstance(record, dict) and isinstance(record.get('observation'), dict)
              and isinstance(record['observation'].get('disposition'), str)
              and isinstance(record.get('next_action'), str) and isinstance(record.get('last_checked'), str)
              and type(record.get('quarantined', True)) is bool)
    keys(state.get('recovery_refs', []))
    checks = state.get('recovery_checks', [])
    check(isinstance(checks, list))
    for item in checks:
        check(isinstance(item, dict) and item.get('issues') and type(item.get('verify_exit', False)) is bool)
        keys(item['issues'])
    for key in ('source_activation', 'last_run'):
        check(state.get(key) is None or isinstance(state[key], dict))
    activation = state.get('source_activation') or {}
    keys(activation.get('pending_reconciliation', []))
    deferred = activation.get('pending_repositories', [])
    check(isinstance(deferred, list) and all(isinstance(repo, str) and reference(repo + '#1') for repo in deferred))
    check(isinstance(state.get('recovered', []), list) and
          all(isinstance(row, dict) for row in state.get('recovered', [])))
    return state


def lifetime(proof):
    """A PID alone cannot resolve ownership, including after PID reuse."""
    if not isinstance(proof, dict) or type(proof.get('pid')) is not int or proof['pid'] < 1:
        return 'unknown'
    start = proof.get('start')
    if not isinstance(start, str) or not start:
        return 'unknown'
    try:
        current = platform.process_start(proof['pid'])
    except (FileNotFoundError, ProcessLookupError):
        return 'absent'
    except (OSError, RuntimeError, ValueError, IndexError, OverflowError):
        return 'unknown'
    return 'active' if start == current else 'absent'


def legacy_proof(directory, field, value):
    if not value:
        return None
    try:
        record = read(directory / 'launch-receipts.json')
        if record.get('version') == 1:
            matches = [entry for entry in record['receipts'] if entry.get(field) == value]
            if len(matches) == 1:
                return matches[0]
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return None


def waiting(state):
    return {ref for item in state.get('recovery_checks', []) for ref in item['issues']}


def excluded(state):
    return waiting(state) | set(state.get('recovery_refs', [])) | {
        ref for ref, row in state['issues'].items() if row.get('quarantined', True)}


def rotate(names, after, count=BATCH):
    ordered = sorted(names)
    return ([n for n in ordered if n > after] + [n for n in ordered if n <= after])[:count]


def dispatch(state, stop):
    try:
        stop.lstat()
    except FileNotFoundError:
        pass
    except OSError:
        return 'unknown'
    else:
        return 'draining'
    if state.get('hold'):
        return 'held'
    if state.get('pending'):
        return 'pending'
    return 'no_global_hold'


def issue_status(state, key):
    """Never emit a journal, process identifier, arbitrary user string or other scope."""
    print(f'Graph {key} — cached evidence only')
    if state.get('hold'):
        print('Dispatch held. Reconcile the prior process, journal and source before resuming.')
    if key in (state.get('pending') or {}).get('issues', []):
        print('Pending admission. Preserve original effects until reconciliation.')
    for check in state.get('recovery_checks', []):
        if key in check['issues']:
            if check.get('verify_exit'):
                print('Host exit unverified. Check the original process lifetime and native worker.')
            else:
                print('Worker evidence pending. Verify the original issue, claim, source and publication.')
            break
    if key in state.get('recovery_refs', []):
        print('Recovery only. Reconcile the original assignment without a new claim.')
    row = state['issues'].get(key)
    if row:
        print('Scoped hold.' if row.get('quarantined', True) else 'Independent consideration remains.')
        if row['observation']['disposition'] == 'retirement_handoff_unresolved':
            print('Retirement pending. Verify delivery terms, exact source and inactivity.')
        print('Check the original claim, worker and PR before resuming.')
    if key not in excluded(state) and not row and key not in (state.get('pending') or {}).get('issues', []):
        print('No scoped hold recorded. This does not establish eligibility, exit or delivery.')

"""Local admission history. These observations never drive eligibility or cleanup."""
from datetime import datetime
import json
import re
import time

import library

MAX_RUNS = 32
MAX_SCOPES = 32
COUNTS = ('attempts', 'returns', 'starts', 'stops')
OUTCOMES = ('pending', 'not_started', 'exited', 'interrupted')
CLOSURES = ('COMPLETED', 'NOT_PLANNED', 'DUPLICATE')
STATES = ('ready', 'held', 'claimed', 'awaiting_merge', 'blocked', 'closed',
          'removed_from_eligible_scope', 'retirement_handoff_unresolved')
LIMITS = ('Local admission observations. Hook counts cover the whole run. '
          'Exit, closure, merge and a recorded decision are separate evidence. '
          'Verify the original claim, PR and acceptance before acting.')


def observed_delivery(raw, comments, complete, claim, links, all_links):
    """Count only observed closing links. Recognize an explicit coordinator statement."""
    result = {'closure': None, 'merged_prs': None, 'acceptance': 'unknown'}
    if raw['state'] == 'CLOSED' and raw.get('stateReason') in CLOSURES:
        result['closure'] = raw['stateReason']
    if all_links and all(isinstance(p, dict) and p.get('state') in ('OPEN', 'CLOSED', 'MERGED')
                         and type(p.get('isDraft')) is bool and 'mergedAt' in p for p in links):
        merged = 0
        for pr in links:
            if pr['state'] != 'MERGED':
                if pr['mergedAt'] is not None:
                    break
                continue
            try:
                if pr['isDraft'] or not datetime.fromisoformat(pr['mergedAt'].replace('Z', '+00:00')).tzinfo:
                    break
            except (ValueError, TypeError, AttributeError, OverflowError):
                break
            merged += 1
        else:
            result['merged_prs'] = merged
    if (claim and raw.get('_viewer') and complete and result['closure'] == 'COMPLETED'
            and raw['comments']['pageInfo'].get('hasPreviousPage') is False):
        # A comment records the user's decision. It cannot independently prove it.
        try:
            times = [datetime.fromisoformat(c['createdAt'].replace('Z', '+00:00')) for c in comments]
            if any(t.tzinfo is None for t in times) or times != sorted(times):
                return result
        except (ValueError, TypeError, OverflowError):
            return result
        decisions = [c for c in comments[comments.index(claim) + 1:]
                     if c['body'].startswith('Graph acceptance verified\n')]
        if len(decisions) == 1:
            lines = decisions[0]['body'].splitlines()
            def field(name):
                values = [line.split(':', 1)[1].strip() for line in lines
                          if re.match(r'^\s*' + name + r'\s*:', line, re.I)]
                return values[0] if len(values) == 1 else None

            if (field('Origin') == 'Graph coordinator' and field('Claim') == claim['url']
                    and field('Evidence') and lines.count('Graph acceptance verified') == 1):
                result['acceptance'] = 'recorded'
    return result


def issue_result(value):
    evidence = value.get('_delivery', {})
    modes = value.get('delivery', [])
    mode = modes[0] if len(modes) == 1 else None
    disposition = value.get('disposition')
    return {'disposition': disposition if disposition in STATES else 'unknown',
            'delivery': mode if mode in library.MODES else None,
            'closure': evidence.get('closure'), 'merged_prs': evidence.get('merged_prs'),
            'acceptance': evidence.get('acceptance', 'unknown') if mode in
            ('at-merge', 'staged', 'evidence-only') else 'unknown'}


def attempt(pending, outcome, observed, workers=None):
    refs = pending['issues']
    return {'admitted_at': pending.get('admitted_at'),
            'observed_at': None if outcome == 'pending' else int(time.time()),
            'outcome': outcome, 'exit_status': pending.get('exit_status'),
            'workers': workers, 'omitted': max(0, len(refs) - MAX_SCOPES),
            'issues': {key: issue_result(observed.get(key, {})) for key in refs[:MAX_SCOPES]}}


def remember(state, pending, observed, workers=None):
    if 'admitted_at' not in pending:
        return  # Older state lacks this evidence.
    outcome = ('not_started' if pending.get('pre_launch_failure') else
               'interrupted' if pending.get('exit_status') is None else 'exited')
    history = state.setdefault('admission_history', [])
    history.append(attempt(pending, outcome, observed, workers))
    del history[:-MAX_RUNS]


def valid(history, reference):
    """Reject malformed optional reporting data before exposing it."""
    def count(value):
        return type(value) is int and value >= 0
    if not isinstance(history, list) or len(history) > MAX_RUNS:
        return False
    for record in history:
        if (not isinstance(record, dict) or set(record) !=
                {'admitted_at', 'observed_at', 'outcome', 'exit_status', 'workers', 'omitted', 'issues'}
                or not count(record['admitted_at']) or not count(record['observed_at'])
                or record['outcome'] not in OUTCOMES[1:] or not count(record['omitted'])
                or not isinstance(record['issues'], dict) or len(record['issues']) > MAX_SCOPES
                or (record['exit_status'] is not None and type(record['exit_status']) is not int)):
            return False
        workers = record['workers']
        if workers is not None and not (isinstance(workers, dict) and set(workers) == set(COUNTS)
                                        and all(count(n) for n in workers.values())):
            return False
        for key, row in record['issues'].items():
            ref = reference(key)
            if (not ref or key != f'{ref[0]}#{ref[1]}' or not isinstance(row, dict)
                    or set(row) != {'disposition', 'delivery', 'closure', 'merged_prs', 'acceptance'}
                    or row['disposition'] not in (*STATES, 'unknown')
                    or row['delivery'] not in (*library.MODES, None)
                    or row['closure'] not in (*CLOSURES, None)
                    or (row['merged_prs'] is not None and not count(row['merged_prs']))
                    or row['acceptance'] not in ('recorded', 'unknown')):
                return False
    return True


def display(state, key, as_json):
    history = list(state.get('admission_history', []))
    pending = state.get('pending')
    if pending:
        history.append(attempt(pending, 'pending', {}))
    omitted = sum(row['omitted'] for row in history)
    if key:
        history = [dict(row, issues={key: row['issues'][key]}) for row in history if key in row['issues']]
    result = {'schema_version': 1, 'status': 'unavailable' if state.get('unreadable') else 'available',
              'attempts': history, 'limit': MAX_RUNS, 'omitted_scopes': omitted,
              'product_correctness': 'not_judged', 'limits': LIMITS}
    if as_json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"Graph history {result['status']} · {len(history)} records · {omitted} omitted scopes")
        for row in history:
            print(f"Admitted {row['admitted_at']} · {row['outcome']} · exit {row['exit_status']}")
            counts = row['workers']
            print('Worker events ' + ('unknown' if counts is None else
                  ', '.join(f'{k} {counts[k]}' for k in COUNTS)))
            for name, issue in row['issues'].items():
                print(f"  {name} · " + ' · '.join(f'{k} {v}' for k, v in issue.items()))
        print(LIMITS)
    return int(result['status'] == 'unavailable')

"""Private profile upgrades and intercepted admissions. No service or account."""
import contextlib
import hashlib
import io
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import watcher as w

REPO = 'example/project'
FIRST, SECOND = (f'{REPO}#{n}' for n in (1, 2))
SESSION = 'fixture-session'
AGENT = 'fixture-worker'
PROOF = {'pid': 1234, 'start': 'original'}
URL = 'https://github.com/example/project/issues/1'


def profile(**extra):
    return dict(version=1, hold=None, pending=None, issues={}, **extra)


def connection(nodes):
    return {'totalCount': len(nodes), 'nodes': nodes,
            'pageInfo': {'hasNextPage': False, 'hasPreviousPage': False}}


class Custody(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='Graph isolated ')))
        self.state = home / 'state'
        self.path = self.state / w.RUN_STATE
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                        VEZRYN_GRAPH_STATE=str(self.state), VEZRYN_GRAPH_CONFIG=str(home / 'config'),
                        VEZRYN_GRAPH_LIBRARY=str(home / 'library'))
        self.enterContext(patch.multiple(w, STATE=self.state, STOP_REQUEST=self.state / 'stop-request'))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        w.platform.prepare_state(self.state)

    def cli(self, *args, payload=None, env=None):
        return subprocess.run([sys.executable, '-B', *args], env=env or self.env, cwd=ROOT, timeout=10,
                              text=True, input=payload, capture_output=True, check=True).stdout

    def intercepted(self, values, numbers=(1, 2)):
        def scope(previous=None):
            return {REPO: {}}, set()
        def quiet(*args):
            return {}, [], 0
        def read(keys):
            return {k: values[k] for k in keys}
        def backlog(repos):
            return [{'repo': REPO, 'number': n} for n in numbers], 0
        self.enterContext(patch('graph_update.record_launch'))
        self.enterContext(patch.multiple(w, verified_scope=scope, backlog=backlog, dependency_changes=quiet,
                                        retirement_changes=quiet, read_dispositions=read,
                                        activation_source=lambda: {'status': 'verified', 'identity': 'fixture'}))
        self.enterContext(patch.object(w.subprocess, 'Popen', side_effect=AssertionError('Unmocked launch')))
        return self.enterContext(patch.object(w, 'launch', return_value=1))

    def test_disposable_upgrade_restart_and_uncertain_interruption(self):
        check = {'issues': [FIRST], 'kind': 'worker_stopped', 'verify_exit': True, 'proof': PROOF,
                 'original_claim': {'claim_fingerprint': 'immutable'}}
        w.custody.publish(self.path, profile(recovery_checks=[check], extension={'kept': True}))
        launch = self.intercepted({FIRST: {'disposition': 'ready'}, SECOND: {'disposition': 'ready'}})
        def interrupt(*args, **kwargs):
            durable = w.load_run_state()
            self.assertEqual(durable['version'], 2)
            self.assertEqual(durable['pending']['issues'], [SECOND])
            self.assertEqual(args[-1]['ready_candidates'], [SECOND])
            self.assertEqual(args[-1]['awaiting_worker_reads'], [FIRST])
            raise InterruptedError('unknown after admission')
        launch.side_effect = interrupt
        with patch.object(w.platform, 'process_start', return_value='original'):
            w.watch(1, True)
            before = self.path.read_bytes()
            w.watch(1, True)
            self.assertEqual(before, self.path.read_bytes())
        launch.assert_called_once()
        self.assertEqual(w.load_run_state()['recovery_checks'], [check])
        self.assertEqual(w.load_run_state()['extension'], {'kept': True})

    def test_wait_for_both_read_and_process_then_reconcile_only_once(self):
        check = {'issues': [FIRST], 'verify_exit': True, 'session': SESSION}
        w.custody.publish(self.path, profile(recovery_checks=[check]))
        w.custody.publish(self.state / 'launch-receipts.json',
                          {'version': 1, 'receipts': [dict(PROOF, session=SESSION)]})
        values = {FIRST: {'disposition': 'unknown_read'}, SECOND: {'disposition': 'claimed'}}
        launch = self.intercepted(values)
        with patch.object(w.platform, 'process_start', side_effect=PermissionError):
            w.watch(1, True)
            values[FIRST] = {'disposition': 'ready'}
            w.watch(1, True)
            launch.assert_not_called()
        with patch.object(w.platform, 'process_start', return_value='reused'):
            w.watch(1, True)
            w.watch(1, True)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[-1]['ready_candidates'], [])
        self.assertEqual(launch.call_args.args[-1]['recovery_only'], [FIRST])
        self.assertIn(FIRST, w.custody.excluded(w.load_run_state()))

    def test_prelaunch_failure_can_retry_and_wake_write_interruption_cannot_replay(self):
        values = {FIRST: {'disposition': 'ready'}, SECOND: {'disposition': 'blocked'}}
        launch = self.intercepted(values, (1,))
        def fail(*args, state):
            state['pending']['pre_launch_failure'] = True
            raise FileNotFoundError
        launch.side_effect = fail
        with patch.object(w, 'dependency_changes', return_value=({'dependency-scan:' + REPO: {'status': 'current'}, SECOND: {}}, [], 0)):
            w.watch(1, True)
            self.assertIsNone(w.load_run_state()['pending'])
            launch.side_effect = None
            with patch.object(w, 'save_observations', side_effect=OSError):
                with self.assertRaises(OSError):
                    w.watch(1, True)
            self.assertIn('acknowledged', w.load_run_state())
            w.watch(1, True)
            self.assertNotIn('acknowledged', w.load_run_state())
            self.assertEqual(launch.call_count, 2)
            self.assertEqual(launch.call_args.args[1][0]['parent'], SECOND)

    def test_deferred_source_wake_and_existing_child_preserved(self):
        values = {FIRST: {'disposition': 'unknown_read'}, SECOND: {'disposition': 'blocked'}}
        check = {'issues': [FIRST], 'verify_exit': True}
        w.custody.publish(self.path, profile(recovery_checks=[check]))
        launch = self.intercepted(values, ())
        with patch.object(w, 'dependency_changes', return_value=({'dependency-scan:' + REPO: {'status': 'current'}, FIRST: {}, SECOND: {}}, [], 0)):
            w.watch(1, True)
            w.watch(1, True)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.args[1], [{'parent': SECOND, 'status': 'source_activation_reconciliation'}])
        current = w.load_run_state()
        self.assertEqual(current['source_activation']['pending_reconciliation'], [FIRST])
        current['issues'][FIRST] = w.unresolved_record(FIRST, values[FIRST], {})
        child = current['issues'][FIRST].copy()
        values[SECOND] = {'disposition': 'unknown_read', 'related': [FIRST]}
        w.reconcile_run(current, {'issues': [SECOND], 'repositories': [REPO]}, [REPO])
        self.assertEqual(current['issues'][FIRST], child)

    def test_legacy_acknowledgement_covers_only_exact_wakes_and_preserves_overflow(self):
        current = {REPO + '#' + str(i): {'state': 'closed'} for i in range(1, 35)}
        digest = hashlib.sha256(json.dumps([FIRST, current[FIRST]], sort_keys=True).encode()).hexdigest()
        runs = profile(reconciled_wakes={'admission': 'previous', 'digests': [digest]})
        changes = [{'parent': key} for key in current]
        observed = current.copy()
        batch, _ = w.bounded_wakes(runs, {}, observed, changes, [])
        self.assertEqual(batch, changes[1:33])
        self.assertNotIn(changes[-1]['parent'], observed)
        self.assertEqual(observed['reconciled-admission'], 'previous')
        runs['acknowledged'] = observed
        w.save_run_state(runs)
        previous = w.acknowledge(w.load_run_state(), {})
        self.assertEqual(w.custody.read(self.state / 'dependency-wakes.json'), previous)
        # A genuine later recurrence cannot be suppressed by the old digest.
        batch, _ = w.bounded_wakes(runs, previous, current, changes[:1] + changes[-1:], [])
        self.assertEqual(batch, [changes[0], changes[-1]])

    def test_partial_activation_only_consumes_available_repositories(self):
        later = 'other/unbound#1'
        deps = {'dependency-scan:' + REPO: {'status': 'current'}, FIRST: {},
                'dependency-scan:other/unbound': {'status': 'unknown'}, later: {'status': 'unknown'}}
        source = {'status': 'verified', 'identity': 'fixture'}
        receipt, changes = w.activation_changes(source, deps, {})
        self.assertEqual([r['parent'] for r in changes], [FIRST])
        self.assertEqual(receipt['pending_repositories'], ['other/unbound'])
        receipt['pending_reconciliation'] = []
        self.assertEqual(w.activation_changes(source, deps, {'runtime-source': receipt})[1], [])
        deps['dependency-scan:other/unbound']['status'] = 'current'
        receipt, changes = w.activation_changes(source, deps, {'runtime-source': receipt})
        self.assertEqual([r['parent'] for r in changes], [later])
        self.assertEqual(receipt['pending_repositories'], [])

    def test_verified_refusal_stays_held_and_ambiguous_log_is_not_proof(self):
        log = self.state / 'coordinator.jsonl'
        refusal = 'Not inside a trusted directory and --skip-git-repo-check was not specified.'
        for text, status in ((refusal, 'native_pre_session_refusal'),
                             (refusal + '\nother', 'native_session_identity_unverified')):
            log.write_text(text + '\n')
            log.chmod(0o600)
            state = profile()
            pending = state['pending'] = dict(admission_id='a' * 32, prior_session=None, process=PROOF,
                repositories=[REPO], issues=[FIRST], exit_status=1, journal_checkpoint=w.journal_checkpoint())
            with patch.object(w.custody, 'lifetime', return_value='absent'), patch.object(
                    w, 'read_dispositions', return_value={FIRST: {'disposition': 'ready'}}):
                w.reconcile_run(state, pending, [REPO])
            self.assertEqual(w.load_run_state()['hold']['reason'], status)
            if status == 'native_pre_session_refusal':
                self.assertEqual(w.load_run_state()['pending'], pending)
                self.assertFalse(w.refresh_run_state(state, [REPO]))
                self.assertEqual(log.read_text(), text + '\n')

    def test_rotation_and_malformed_state_and_rollback(self):
        keys = [REPO + '#' + str(i) for i in range(1, 51)]
        current = profile(recovery_checks=[{'issues': keys}])
        reads = []
        def read(batch):
            reads.append(batch)
            return {key: {'disposition': 'unknown_read'} for key in batch}
        with patch.object(w, 'read_dispositions', side_effect=read):
            for _ in range(2):
                w.refresh_run_state(current, [REPO])
                current = w.load_run_state()
        self.assertEqual(set(sum(reads, [])), set(keys))
        self.assertTrue(all(len(batch) <= 32 for batch in reads))
        for state in (current, profile(recovery_checks='bad'), profile(recovery_refs=['bad']),
                      profile(recovery_checks=[{'issues': [FIRST], 'verify_exit': 1}])):
            w.custody.publish(self.path, state)
            original = self.path.read_bytes()
            with self.assertRaises(RuntimeError):
                w.rollback()
            self.assertEqual(self.path.read_bytes(), original)
        w.save_run_state(profile())
        w.rollback()
        self.assertEqual(w.load_run_state()['version'], 1)

    def hook(self, name, **extra):
        data = dict(hook_event_name=name, session_id=SESSION, **extra)
        self.cli('.codex/hooks/lifecycle.py', payload=json.dumps(data))

    def test_native_launch_matchers_and_handler(self):
        # Codex treats a pipe-only list of words as exact names. The collaboration
        # namespace can arrive flattened or dotted, so check both spellings.
        hooks = json.loads((ROOT / '.codex/hooks.json').read_text())['hooks']
        names = ('spawn_agent', 'Agent', 'collaborationspawn_agent', 'collaboration.spawn_agent')
        others = ('otherspawn_agent', 'collaborationsend_message', 'spawn_agent_preview',
                  'collaborationXspawn_agent', 'OtherAgent')
        # Interleave calls in one turn. Their IDs differ only beyond the journal field limit.
        calls = {name: 'private-' + 'x' * 210 + name for name in names}
        expected = []
        for kind in ('PreToolUse', 'PostToolUse'):
            matcher = hooks[kind][0]['matcher']
            for other in others:
                with self.subTest(kind=kind, other=other):
                    self.assertIsNone(re.search(matcher, other))
                self.hook(kind, tool_name=other)
            pre = kind == 'PreToolUse'
            for name in names if pre else reversed(names):
                with self.subTest(kind=kind, name=name):
                    self.assertIsNotNone(re.fullmatch(matcher, name))
                response = {} if pre else {'tool_response': {'name': 'private-result'}}
                self.hook(kind, tool_name=name, turn_id='one-turn', tool_use_id=calls[name],
                          tool_input={'message': URL + ' private-prompt'}, **response)
                expected.append(('spawn_attempted' if pre else 'spawned',
                                 hashlib.sha256(calls[name].encode()).hexdigest(), URL))
        raw = (self.state / 'subagent-events.jsonl').read_text()
        self.assertNotIn('private-', raw)
        rows = [json.loads(line) for line in raw.splitlines()]
        self.assertEqual([(r['event'], r.get('call_digest'), r.get('source_issue')) for r in rows],
                         expected)
        self.assertFalse(any('agent_id' in r for r in rows))

    def test_hook_events_isolated_private_status_and_duplicates(self):
        tool = dict(tool_name='spawn_agent', tool_use_id='private-call',
                    tool_input={'message': URL + ' private-prompt', 'task_name': 'worker'})
        self.hook('PreToolUse', **tool)
        self.hook('PostToolUse', **tool, tool_response={'name': 'worker'})
        self.hook('SubagentStart', agent_id=AGENT)
        path = self.state / 'subagent-events.jsonl'
        self.assertNotIn('private-', path.read_text())
        current = profile()
        with patch.object(w.platform, 'process_start', return_value='original'):
            hold = w.ownership_hold(SESSION, state=current, proof=PROOF)
            self.assertEqual(hold['agents'], [AGENT])
            self.hook('SubagentStop', agent_id=AGENT)
            self.assertIsNone(w.ownership_hold(SESSION, hold, state=current))
        self.assertEqual(current['worker_evidence'], {'attempts': 1, 'returns': 1, 'starts': 1, 'stops': 1})
        self.assertEqual(current['recovery_checks'][0]['agents'], [])
        current['recovery_refs'] = [SECOND]
        w.save_run_state(current)
        report = self.cli('watcher.py', 'status', '--issue', FIRST)
        self.assertIn('Host exit unverified', report)
        for text in (SECOND, SESSION, AGENT, str(PROOF['pid'])):
            self.assertNotIn(text, report)
        w.STOP_REQUEST.touch()
        self.assertIn('draining', self.cli('watcher.py', 'queue', '--dispatch-only'))
        self.hook('PreToolUse', **tool)
        self.assertTrue(w.ownership_hold(SESSION, state=profile())['history_lost'])
        other = self.state.parent / 'second'
        self.cli('.codex/hooks/lifecycle.py', payload=json.dumps(dict(hook_event_name='SubagentStop',
                 session_id=SESSION, agent_id=AGENT)), env=dict(self.env, VEZRYN_GRAPH_STATE=str(other)))
        self.assertEqual(len((other / path.name).read_text().splitlines()), 1)
        self.assertEqual(len(path.read_text().splitlines()), 5)

    def test_report_separates_claim_merge_closure_and_recorded_acceptance(self):
        def note(n, body):
            return {'url': URL + '#issuecomment-' + str(n), 'author': {'login': 'sample'},
                    'createdAt': f'2026-01-01T00:00:0{n}Z', 'body': body}
        claim = note(1, 'Graph claimed — fixture\nDelivery: staged, private proof\nWorker: /test')
        acceptance = note(2, 'Graph acceptance verified\nOrigin: Graph coordinator\nClaim: '
                          + claim['url'] + '\nEvidence: private outcome')
        raw = dict(number=1, state='CLOSED', stateReason='COMPLETED', _viewer='sample', body='',
                   labels=connection([]), timelineItems=connection([]), blockedBy=connection([]),
                   comments=connection([claim]), closedByPullRequestsReferences=connection([
                       dict(state='MERGED', mergedAt='2026-01-01T00:00:02Z', isDraft=False,
                            url='https://github.com/example/project/pull/3')]))
        state = profile(worker_evidence={'attempts': 12})
        def complete():
            observed = w.source_disposition(raw)
            pending = dict(repositories=[REPO], issues=[FIRST, SECOND], admitted_at=1, exit_status=0)
            with patch.object(w, 'native_session', return_value=None), \
                 patch.object(w, 'read_dispositions', return_value={FIRST: observed, SECOND: {'disposition':'ready'}}):
                w.reconcile_run(state, pending, [REPO])
            row = state['admission_history'][-1]
            self.assertIsNone(row['workers'])
            return row['issues'][FIRST]
        result = complete()
        self.assertEqual((result['closure'], result['merged_prs'], result['acceptance']),
                         ('COMPLETED', 1, 'unknown'))
        for ambiguous in (dict(acceptance, author={'login': 'other'}),
                          dict(acceptance, createdAt='2025-01-01T00:00:00Z'),
                          dict(acceptance, body=acceptance['body'] + '\nClaim: changed')):
            raw['comments'] = connection([claim, ambiguous])
            self.assertEqual(complete()['acceptance'], 'unknown')
        raw['comments'] = connection([claim, acceptance])
        raw['comments']['pageInfo']['hasPreviousPage'] = True
        self.assertEqual(complete()['acceptance'], 'unknown')
        raw['comments']['pageInfo']['hasPreviousPage'] = False
        self.assertEqual(complete()['acceptance'], 'recorded')
        before = self.path.read_bytes()
        output = self.cli('watcher.py', 'report', '--json', '--issue', FIRST)
        self.assertEqual(len(json.loads(output)['attempts']), 6)
        self.assertEqual(before, self.path.read_bytes())
        for omitted in (SECOND, 'private', 'issuecomment-', '/test'):
            self.assertNotIn(omitted, output)

    def test_history_cannot_displace_custody(self):
        state = profile(extension='preserve')
        limit = len(json.dumps(state).encode())
        w.reporting.remember(state, dict(issues=[FIRST], admitted_at=1, exit_status=0), {})
        with patch.object(w.custody, 'record_limit', return_value=limit):
            w.save_run_state(state)
        self.assertEqual(w.load_run_state(), dict(profile(extension='preserve'), version=w.custody.VERSION))

    def test_unverified_runtime_preserves_ready_and_source_wake(self):
        launch = self.intercepted({FIRST: {'disposition': 'ready'}, SECOND: {'disposition': 'blocked'}}, (1,))
        with patch.object(w, 'dependency_changes', return_value=({'dependency-scan:' + REPO: {'status': 'current'}, SECOND: {}}, [], 0)):
            with patch.object(w, 'activation_source', return_value=dict(
                    status='unverified', diagnostic='Changed', next_action='Check source')):
                w.watch(1, True)
                launch.assert_not_called()
            w.watch(1, True)
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[1][0]['parent'], SECOND)
            self.assertEqual(launch.call_args.args[-1]['ready_candidates'], [FIRST])

    def test_exact_claim_and_incomplete_history(self):
        record = {'event': 'subagent_started', 'session_id': SESSION, 'agent_id': AGENT}
        path = self.state / 'subagent-events.jsonl'
        w.custody.publish(path, record)
        self.assertIsNotNone(w.ownership_hold(SESSION, state=profile()))
        with path.open('ab') as journal:
            journal.write(b'\n')
        links = self.state / 'worker-links'
        w.platform.private_directory(links)
        claim = {'body': 'Graph claimed — fixture', 'url': URL + '#issuecomment-1'}
        w.custody.publish(links / 'example@project--1.json',
                          dict(version=1, repository=REPO, number=1, threadId=AGENT, claim=claim))
        for edit in ('changed', ''):
            active = dict(claim, body=claim['body'] + edit)
            value = {'labels': ['status:in-progress'], '_claims': [active]}
            current = profile()
            with patch.object(w, 'read_dispositions', return_value={FIRST: value}):
                hold = w.ownership_hold(SESSION, repositories=[REPO], state=current)
            self.assertEqual(bool(hold), bool(edit))
            if not edit:
                self.assertIn(FIRST, w.custody.waiting(current))

    def test_retirement_pages_draft_mode_conflict_and_incomplete_reads(self):
        def note(text):
            return {'body': text, 'author': {'login': 'fixture'}}
        notes = [note('Graph claimed — now\nDelivery: staged, chosen base'),
                 note('Graph retirement pending\nDelivery: staged, review pending\nPR: https://github.com/example/project/pull/3')]
        issue = {'number': 1, 'state': 'OPEN', 'comments': connection(notes),
                 'closedByPullRequestsReferences': connection([])}
        page = {'viewer': {'login': 'fixture'}, 'repository': {'issues': {'nodes': [issue],
                'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}}}
        with patch.object(w, 'dependency_query', return_value=page) as query, patch.object(w, 'github',
                return_value={'state': 'OPEN', 'isDraft': True}):
            current, changes, failures = w.retirement_changes([REPO], {})
            self.assertFalse(changes or failures or current['retirement:' + FIRST]['marker_conflict'])
            notes[1]['body'] = notes[1]['body'].replace('staged', 'draft-only')
            issue['comments']['pageInfo']['hasPreviousPage'] = True
            current, changes, failures = w.retirement_changes([REPO], current)
            self.assertEqual(query.call_args.kwargs['cursor'], 'next')
            self.assertTrue(failures and changes[0]['marker_conflict'])
            self.assertTrue(changes[0]['last_complete']['prs'][0]['isDraft'])
            self.assertFalse(w.retirement_changes([REPO], current)[1])

    @unittest.skipIf(os.name == 'nt', 'POSIX lock contention and intercepted process')
    def test_concurrent_rollback_and_creation_boundary(self):
        w.save_run_state(profile())
        original = self.path.read_bytes()
        with w.platform.open_lock(self.state / 'watcher.lock') as lock:
            w.platform.lock_exclusive(lock)
            with self.assertRaises(BlockingIOError):
                w.rollback()
            self.assertEqual(self.path.read_bytes(), original)
        with patch.object(w.platform, 'launch_prerequisites'), patch.object(w.platform, 'executable', return_value='unused'):
            for created in (False, True):
                current = profile()
                current['pending'] = {'repositories': [REPO], 'issues': [FIRST], 'admission_id': 'fixture'}
                w.save_run_state(current)
                proc = Mock(pid=1234)
                with patch.object(w.subprocess, 'Popen', return_value=proc, side_effect=None if created else FileNotFoundError), \
                     patch.object(w.platform, 'process_start', side_effect=PermissionError):
                    with self.assertRaises(OSError):
                        w.launch([REPO], state=current)
                self.assertEqual(current['pending'].get('pre_launch_failure', False), not created)
                w.reconcile_run(current, current['pending'], [REPO])
                self.assertEqual(bool(current['pending']), created)

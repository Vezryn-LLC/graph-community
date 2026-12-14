"""Disposable profiles, inert launcher and observed provider fixtures. No accounts."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import hashlib
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import graph_macos
import graph_windows
import graph_update
import inference
import watcher as w

REPO = 'example/project'
REF = REPO + '#1'
MODEL = {'slug': 'family/model', 'context_window': 4096, 'visibility': 'list',
         'supported_reasoning_levels': [{'effort': 'medium'}]}
CONFIG = '''version = 1
authority = "external"
[profiles.local]
provider = "workstation"
model = "family/model"
reasoning_effort = "medium"
'''


class Adapters(unittest.TestCase):
    def test_forward_args(self):
        for module, name in ((graph_macos, 'macos'), (graph_windows, 'windows')):
            with patch.object(module.platform, 'platform_name', return_value=name), \
                 patch.object(sys, 'argv', ['graph', 'inference', 'use', 'local', '--json']), \
                 patch.object(module.subprocess, 'call', return_value=0) as invoke:
                self.assertEqual(module.main(), 0)
                self.assertEqual(invoke.call_args.args[0][-4:], sys.argv[1:])


@unittest.skipUnless(sys.platform == 'linux', 'Linux binary and launcher fixture')
class Inference(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='Private profile ')))
        self.state = root / 'state'
        self.state.mkdir(mode=0o700)
        self.home = root / 'native'
        self.home.mkdir(mode=0o700)
        self.config = root / 'inference.toml'
        self.native = self.home / 'config.toml'
        self.catalog = self.home / 'models.json'
        self.binary = root / 'codex'
        self.binary.write_bytes(b'\x7fELF')  # Deliberately not executable code.
        self.binary.chmod(0o700)
        self.write(self.config, CONFIG)
        self.original = ('approval_policy = "on-request"\nsandbox_mode = "read-only"\n'
                         f'model_catalog_json = {json.dumps(str(self.catalog))}\n'
                         '[model_providers.workstation]\nname = "private-fixture"\n'
                         'base_url = "https://private-fixture.invalid/"\n')
        self.write(self.native, self.original)
        w.custody.publish(self.catalog, {'models': [MODEL]})
        self.enterContext(patch.dict(os.environ, dict(HOME=str(root), PATH=str(root) + os.pathsep + os.defpath,
            CODEX_HOME=str(self.home), VEZRYN_GRAPH_CONFIG=str(root / 'repos.toml'),
            VEZRYN_GRAPH_STATE=str(self.state), VEZRYN_GRAPH_LIBRARY=str(root / 'library')), clear=True))
        self.enterContext(patch.multiple(w, STATE=self.state, CONFIG=root / 'repos.toml',
                                        STOP_REQUEST=self.state / 'stop-request'))
        self.profile = inference.resolve(inference.inventory(w.CONFIG), 'local')
        self.revision = self.profile['revision']
        self.provider = self.state / f'provider-{self.revision}.json'
        self.authority = self.state / f'authority-{self.revision}.json'
        self.out = self.enterContext(redirect_stdout(io.StringIO()))

    def write(self, path, text):
        path.write_text(text)
        path.chmod(0o600)

    def observe(self, **updates):
        row = dict(version=1, observed_at=int(time.time()), revision=self.revision, status='available')
        w.custody.publish(self.authority, dict(row, authority='external'))
        w.custody.publish(self.provider, {**row, 'provider': 'workstation', 'models': [MODEL], **updates})

    def cli(self, *args, ok=True):
        result = subprocess.run([str(ROOT / 'bin/graph'), *args, '--json'], text=True, timeout=8,
                                capture_output=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0 if ok else 1, result.stderr + result.stdout)
        for private in ('private-fixture', str(self.home)):
            self.assertNotIn(private, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def select(self):
        self.observe()
        self.assertEqual(self.cli('inference', 'use', 'local')['selected'], self.profile)

    def test_cli_pin_authority_and_approval_continuity(self):
        row, = self.cli('inference', 'list')['profiles']
        self.assertEqual(row['revision'], self.revision)
        self.assertFalse(row['ready'])
        self.select()
        path = self.state / w.RUN_STATE
        before = path.read_bytes()
        self.authority.unlink()
        self.assertIn('authority', self.cli('inference', 'status', ok=False)['reason'])
        self.assertEqual(self.cli('queue', '--dispatch-only')['dispatch'], 'held')
        self.write(self.config, CONFIG.replace('authority = "external"', ''))
        self.assertIn('authority', self.cli('inference', 'use', 'local', ok=False)['reason'])
        self.write(self.config, CONFIG)
        self.observe()
        self.write(self.native, self.original.replace('on-request', 'never'))
        self.assertIn('changed', self.cli('inference', 'status', ok=False)['reason'])
        self.write(self.native, self.original)
        self.assertEqual(self.cli('inference', 'status')['selected'], self.profile)
        with w.platform.open_lock(self.state / 'watcher.lock') as lock:
            w.platform.lock_exclusive(lock)
            self.cli('inference', 'use', 'local', ok=False)
        self.assertEqual(before, path.read_bytes())
        self.config.unlink()
        self.assertFalse(self.cli('inference', 'status', ok=False)['ready'])

    def test_ambiguous_unseen_stale_untrusted_or_incomplete(self):
        self.select()
        for update in ({'status': 'failed'}, {'revision': 'other'}, {'provider': 'another'},
                       {'observed_at': int(time.time()) - 301}, {'observed_at': int(time.time()) + 20},
                       {'models': []}, {'models': [MODEL, MODEL]}, {'models': [dict(MODEL, visibility='hide')]},
                       {'models': [dict(MODEL, context_window=8192)]},
                       {'models': [dict(MODEL, supported_reasoning_levels=[{'effort': 'low'}])]}):
            self.observe(**update)
            with self.subTest(update=update), self.assertRaises(inference.Unavailable):
                inference.admission(w.CONFIG, self.state, w.load_run_state())
        self.observe()
        self.authority.chmod(0o644)
        with self.assertRaises(inference.Unavailable):
            inference.admission(w.CONFIG, self.state, w.load_run_state())
        self.observe()
        for bad in (CONFIG.replace('medium', 'xhigh'), CONFIG.replace('family/model', 'other'),
                    CONFIG + '\n[profiles.LOCAL]\n', CONFIG.replace('medium', 'private-fixture')):
            self.write(self.config, bad)
            with self.assertRaises(inference.Unavailable):
                inference.admission(w.CONFIG, self.state, w.load_run_state())

    def test_native_cache_freshness(self):
        self.write(self.native, 'model_provider = "openai"\n')
        self.write(self.config, CONFIG.replace('workstation', 'openai'))
        cache = self.home / 'models_cache.json'
        w.custody.publish(cache, {'models': [MODEL], 'fetched_at': '2000-01-01T00:00:00Z'})
        with self.assertRaises(inference.Unavailable):
            inference.resolve(inference.inventory(w.CONFIG), 'local')
        w.custody.publish(cache, {'models': [MODEL], 'fetched_at': datetime.now(timezone.utc).isoformat()})
        self.assertEqual(inference.resolve(inference.inventory(w.CONFIG), 'local')['provider'], 'openai')

    def intercept(self):
        self.enterContext(patch('graph_update.record_launch'))
        self.enterContext(patch.multiple(w, verified_scope=lambda *args: ({REPO: {}}, set()),
            backlog=lambda repos: ([{'repo': REPO, 'number': 1}], 0),
            dependency_changes=lambda *args: ({}, [], 0), retirement_changes=lambda *args: ({}, [], 0),
            read_dispositions=lambda keys: {key: {'disposition': 'ready'} for key in keys},
            activation_source=lambda: {'status': 'verified', 'identity': 'fixture'}))
        self.enterContext(patch.object(w.platform, 'process_start', return_value='original'))
        self.check = self.enterContext(patch.object(w.platform, 'launch_prerequisites'))
        proc = Mock(pid=1234)
        proc.wait.return_value = 1
        return self.enterContext(patch.object(w.subprocess, 'Popen', return_value=proc))

    def test_prelaunch_outage_preserves_log_and_retries_same_selection(self):
        self.select()
        log = self.state / 'coordinator.jsonl'
        self.write(log, 'previous\n')
        proc = self.intercept()
        self.check.side_effect = self.authority.unlink
        w.watch(1, True)
        self.assertIsNone(w.load_run_state()['pending'])
        self.assertEqual(log.read_text(), 'previous\n')
        self.check.side_effect = None
        w.watch(1, True)
        proc.assert_not_called()
        self.observe()
        self.check.side_effect = lambda: self.write(self.native, self.original + '# edit\n')
        w.watch(1, True)
        proc.assert_not_called()
        self.write(self.native, self.original)
        self.check.side_effect = None
        with patch.object(w.platform, 'process_start', side_effect=PermissionError):
            w.watch(1, True)
        proc.assert_called_once()
        self.assertEqual(proc.call_args.args[0], [str(self.binary), 'exec', '--json', '--strict-config',
            '-c', 'model_provider="workstation"', '-m', 'family/model', '-c',
            'model_reasoning_effort="medium"', '-C', str(ROOT), '-'])
        self.assertEqual(proc.call_args.kwargs['env']['CODEX_HOME'], str(self.home))
        self.assertEqual(self.native.read_text(), self.original)
        self.assertEqual(w.load_run_state()['pending']['profile'], self.profile)
        self.provider.unlink()
        w.watch(1, True)
        self.assertEqual(w.load_run_state()['pending']['profile'], self.profile)
        proc.assert_called_once()

    def test_held_restart_prevents_switch_and_preserves_evidence(self):
        self.select()
        runs = w.load_run_state()
        runs['hold'] = {'reason': 'unreadable_prior_effects', 'next_action': 'preserve'}
        w.save_run_state(runs)
        self.cli('inference', 'use', 'local', ok=False)
        self.assertEqual(w.load_run_state(), runs)
        self.observe(status='failed')
        with patch.object(w, 'refresh_run_state', return_value=False):
            proc = self.intercept()
            w.watch(1, True)
            proc.assert_not_called()
        self.assertEqual(w.load_run_state()['hold'], runs['hold'])

    def test_legacy_receipts_transition_before_upgrade(self):
        path = self.state / w.RUN_STATE
        legacy = dict(version=1, role='coordinator', harness='codex-exec', provider='workstation',
                      model='family/model', reasoning_effort='medium', revision='legacy', instance='old')
        runs = dict(version=1, pending={'repositories': [REPO], 'issues': [REF], 'profile': legacy},
                    hold=None, issues={})
        self.observe()
        for pending in (True, False):
            if not pending:
                runs.update(pending=None, last_run={'profile': legacy})
            w.custody.publish(path, runs)
            self.assertIn('before upgrade', self.cli('inference', 'status', ok=False)['reason'])
            with self.assertRaises(inference.Unavailable):
                w.watch(1, True)
            if pending:
                self.cli('inference', 'use', 'local', ok=False)
            self.assertEqual(w.custody.read(path), runs)
        self.select()
        current = w.load_run_state()
        self.assertEqual(current['version'], 2)
        self.assertEqual(current['last_run']['profile'], legacy)

    def test_new_catalog_effort_survives_selection_and_exit(self):
        row = dict(MODEL, supported_reasoning_levels=[{'effort': 'max'}])
        self.write(self.config, CONFIG.replace('medium', 'max'))
        w.custody.publish(self.catalog, {'models': [row]})
        profile = inference.resolve(inference.inventory(w.CONFIG), 'local')
        self.revision = profile['revision']
        self.authority = self.state / f'authority-{self.revision}.json'
        self.provider = self.state / f'provider-{self.revision}.json'
        self.observe(models=[row])
        self.assertEqual(self.cli('inference', 'use', 'local')['selected'], profile)
        proc = self.intercept()
        w.watch(1, True)
        self.assertIn('model_reasoning_effort="max"', proc.call_args.args[0])
        self.assertIn(b'inference_profile', proc.return_value.stdin.write.call_args.args[0])
        self.assertEqual(w.load_run_state()['last_run']['profile'], profile)

    def test_no_opt_in_native_command(self):
        self.config.unlink()
        self.assertIsNone(self.cli('inference', 'status')['ready'])
        proc = self.intercept()
        w.watch(1, True)
        proc.assert_called_once()
        self.assertEqual(proc.call_args.args[0], [str(self.binary), 'exec', '--json', '-C', str(ROOT), '-'])


    def subscription(self, authority=False):
        self.write(self.native, 'forced_login_method = "chatgpt"\n')
        self.write(self.config, CONFIG.replace('workstation', 'openai').replace(
            'authority = "external"', 'authority = "external"' if authority else '') + 'readiness = "native"\n')
        self.cache = self.home / 'models_cache.json'
        self.service = self.home / 'observation'
        self.clock = self.enterContext(patch.object(inference, 'datetime', wraps=datetime))
        self.clock.now.return_value = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.enterContext(patch.object(w.platform, 'native_codex', return_value=str(self.binary)))
        self.binary.write_text('#!' + sys.executable + '\n' + r"""
import json, os, sys
from pathlib import Path
home = Path(os.environ['CODEX_HOME'])
fixture = json.loads((home / 'observation').read_text())
args = sys.argv[1:]
if args == ['login', 'status']:
    print(fixture.get('login', 'Logged in using ChatGPT'), file=sys.stderr)
elif args == ['debug', 'models']:
    if fixture.get('refresh', True):
        cache = home / 'models_cache.json'
        cache.write_text(json.dumps(fixture['catalog']))
        cache.chmod(0o644)
    print(json.dumps(fixture.get('models', fixture['catalog'])))
elif args == ['--strict-config', 'app-server', '--listen', 'stdio://']:
    assert json.loads(input())['method'] == 'initialize'
    print(json.dumps({'id': 1, 'result': {'userAgent': 'fixture'}}), flush=True)
    assert json.loads(input())['method'] == 'initialized'
    assert json.loads(input())['method'] == 'account/rateLimits/read'
    print(json.dumps({'method': 'notice'}), flush=True)
    print(json.dumps(fixture.get('reply', {'id': 2, 'result': {'rateLimits':
        {'primary': {'usedPercent': 1}, 'secondary': {'usedPercent': fixture.get('used', 10)}}}})), flush=True)
    sys.stdin.read()
else:
    raise AssertionError('Unexpected client call')
""")
        self.serving()

    def serving(self, **fields):
        data = {'models': [MODEL], 'fetched_at': self.clock.now.return_value.isoformat()}
        self.write(self.service, json.dumps(dict(catalog=data, **fields)))

    def active(self):
        return inference.admission(w.CONFIG, self.state, w.load_run_state())

    def drained(self):
        self.subscription(authority=True)
        self.previous = self.home / 'prior.toml'
        self.original = ('forced_login_method = "chatgpt"\nmodel = "family/model"\n'
                         'model_reasoning_effort = "medium"\napproval_policy = "on-request"\n'
                         'sandbox_mode = "workspace-write"\n[sandbox_workspace_write]\nnetwork_access = true\n')
        self.write(self.previous, self.original)
        capacity = '[agents]\nmax_concurrent_threads_per_session = 3\n'
        self.write(self.config.with_name('execution.toml'), capacity)
        self.write(self.native, self.original + capacity)
        prior = dict(version=1, role='coordinator', harness='codex-exec', provider='openai',
                     name='local', worker_limit=3, model='family/model', reasoning_effort='medium', window=None,
                     revision=hashlib.sha256(self.previous.read_bytes() + b'family/model').hexdigest(),
                     instance=hashlib.sha256(('graph-codex-profile/v1/' + str(self.home)).encode()).hexdigest())
        self.session = 'fixture-session'
        self.write(self.state / 'coordinator.jsonl', json.dumps(dict(type='thread.started', thread_id=self.session)))
        w.custody.publish(self.state / 'inference-request.json', {'name': 'local'})
        w.custody.publish(self.state / 'inference-active.json', dict(prior, kind='codex', explicit=True,
                          ready=True, watcher_pid=12, watcher_start='old',
                          execution_controls=['approval_policy', 'sandbox_mode', 'sandbox_workspace_write']))
        self.old_root = self.state.parent / 'prior-runtime'
        w.custody.publish(self.state / 'watcher-launch.json', dict(pid=12, start='old', root=str(self.old_root)))
        w.custody.publish(self.state / 'launch-receipts.json', dict(version=1, receipts=[
            dict(admission='prior', pid=13, start='old', session=self.session)]))
        w.custody.publish(self.state / 'worker-receipt.json', {'example': 'unmodified'})
        self.enterContext(patch.object(w.platform, 'process_start', return_value='different'))
        w.custody.publish(self.cache, json.loads(self.service.read_text())['catalog'])
        self.enterContext(patch.object(inference, 'native_catalog', return_value=4096))
        self.revision = inference.resolve(inference.inventory(w.CONFIG), 'local')['revision']
        self.authority = self.state / f'authority-{self.revision}.json'
        self.observe()
        rows = {f'{REPO}#{n}': dict(last_checked='earlier', next_action='inspect', quarantined=True,
                    original_claim={'claim_fingerprint': 'preserved'}, extension='x' * 4000,
                    observation={'disposition': 'retirement_handoff_unresolved' if n <= 176 else 'unknown_blocked'})
                for n in range(1, 254)}
        runs = dict(version=1, hold=None, pending=None, issues=rows, extension={'unknown': 'retained'},
                    last_run=dict(profile=prior, session=self.session, admission_id='prior', exit_status=0,
                                  observed_dispositions={REPO + '#400': 'closed'}),
                    worker_evidence=dict(session=self.session, host='absent', attempts=0, returns=0,
                                         starts=0, unmatched_starts=0, unmatched_stops=0),
                    reconciled_wakes={'admission': 'prior', 'digests': [str(i) * 64 for i in range(8)]},
                    source_activation=dict(status='verified', identity='earlier', last_verified='earlier',
                                           pending_reconciliation=list(rows)[-33:]))
        rows[REPO + '#200']['observation']['disposition'] = 'ready'
        rows[REPO + '#201']['observation']['disposition'] = 'unknown_awaiting_merge'
        w.custody.publish(self.state / 'dependency-wakes.json', {'runtime-source': runs['source_activation']})
        w.custody.publish(self.state / w.RUN_STATE, runs)
        self.enterContext(patch.object(sys, 'argv', ['graph', 'inference', 'adopt', 'local',
                                                     '--previous-config', str(self.previous), '--json']))
        return runs

    def test_adoption_requires_explicit_dedicated_existing_work_root_and_unchanged_policy(self):
        runs = self.drained()
        work = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='Task area ')))
        settings = self.native.read_text().replace('[agents]', f'writable_roots = [{json.dumps(str(work))}]\n[agents]')
        self.write(self.native, settings)
        self.assertEqual(w.main(), 1)  # No opt-in.
        sys.argv.extend(['--work-root', str(work)])
        self.assertEqual(w.main(), 1)  # Actual scratch cannot hold durable work.
        with patch.object(inference.subprocess, 'run', side_effect=FileNotFoundError), self.assertRaises(FileNotFoundError):
            inference.durable_work_root(Path('/example/tasks'))
        with patch.object(inference, 'durable_work_root', return_value=True):
            (work / 'occupied').touch()
            self.assertEqual(w.main(), 1)
            (work / 'occupied').unlink()
            for changed in (settings.replace('true', 'false'), settings.replace('true', '1'),
                            settings.replace('on-request', 'never'),
                            settings.replace('workspace-write', 'read-only'),
                            settings.replace('writable_roots = [', 'writable_roots = ["/", ')):
                self.write(self.native, changed)
                with patch.object(inference, 'native_catalog', side_effect=AssertionError('invalid grant')):
                    self.assertEqual(w.main(), 1)
            self.assertEqual(w.load_run_state(), runs)
            self.write(self.native, settings)
            self.revision = inference.resolve(inference.inventory(w.CONFIG), 'local')['revision']
            self.authority = self.state / f'authority-{self.revision}.json'
            self.observe()
            self.assertEqual(w.main(), 0)
            self.assertEqual(self.native.read_text(), settings)

    def test_name_only_attribution_requires_the_exact_protected_lifecycle_history(self):
        runs = self.drained()
        workers = runs['worker_evidence']
        workers.update(attempts=6, returns=6, starts=6, unmatched_starts=6, ambiguous_spawn=6, unscoped=6)
        path = self.state / w.RUN_STATE
        w.custody.publish(path, runs)
        journal = self.old_root / '.graph/subagent-events.jsonl'
        journal.parent.mkdir(mode=0o700, parents=True)
        rows = []
        for i in range(6):
            for event in ('spawn_attempted', 'subagent_started', 'spawned', 'subagent_stopped'):
                row = dict(session_id=self.session, event=event)
                if event.startswith('subagent'):
                    row['agent_id'] = f'worker-{i}'
                elif i:
                    row['call_digest'] = str(i) * 64
                rows.append(row)
        rows[0]['source_issue'] = 'https://github.com/example/project/issues/400'
        def render(items):
            return ''.join(json.dumps(row) + '\n' for row in items)
        self.write(journal, render(rows))
        self.assertEqual(w.main(), 1)
        sys.argv.extend(['--previous-journal', str(journal)])
        journal.parent.chmod(0o755)
        self.assertEqual(w.main(), 1)
        journal.parent.chmod(0o700)
        for data in (render(rows[:-1]), render(rows)[:-1], render(rows + rows[-1:]),
                     render([dict(rows[0], source_issue='https://github.com/example/project/issues/2'), *rows[1:]]),
                     render([*rows[:-1], dict(rows[-1], session_id='other-session')]),
                     render([*rows[:-1], dict(rows[-1], agent_id='worker-0')]),
                     render([rows[3], *rows[:3], *rows[4:]]), render(rows) + '{bad}\n'):
            self.write(journal, data)
            self.assertEqual(w.main(), 1)
        self.write(journal, render(rows))
        journal.chmod(0o644)
        self.assertEqual(w.main(), 1)
        journal.chmod(0o600)
        w.custody.publish(path, dict(runs, last_run=dict(runs['last_run'], observed_dispositions={REF: 'claimed'})))
        self.assertEqual(w.main(), 1)
        w.custody.publish(path, runs)
        self.assertEqual(w.main(), 0)
        self.assertEqual(w.load_run_state()['worker_evidence'], workers)
        self.assertEqual(w.load_run_state()['prior_installation']['journal_digest'],
                         hashlib.sha256(journal.read_bytes()).hexdigest())

    def test_adoption_rejects_conflicting_or_unreadable_ownership(self):
        original = self.drained()
        path = self.state / w.RUN_STATE
        for field, value in [('hold', {'reason': 'unknown', 'next_action': 'reconcile'}),
                             ('pending', {'issues': [REF], 'repositories': [REPO]}),
                             ('recovery_checks', [{'issues': [REF]}]), ('recovery_refs', [REF]),
                             ('worker_evidence', dict(original['worker_evidence'], host='unknown')),
                             ('worker_evidence', dict(original['worker_evidence'], session='other-session')),
                             ('worker_evidence', dict(original['worker_evidence'], unmatched_starts=1)),
                             ('nonstart', {'done': False}),
                             ('reconciled_wakes', {'digests': ['bad']})]:
            w.custody.publish(path, dict(original, **{field: value}))
            before = path.read_bytes()
            self.assertEqual(w.main(), 1)
            self.assertEqual(path.read_bytes(), before)
        altered = copy.deepcopy(original)
        altered['issues'][REF]['observation']['labels'] = ['status:in-progress']
        w.custody.publish(path, altered)
        self.assertEqual(w.main(), 1)
        w.custody.publish(path, original)
        for file, changed in [('inference-active.json', {'authority': 'another'}),
                              ('inference-request.json', {'name': 'other'}),
                              ('watcher-launch.json', {'start': 'changed'}),
                              ('dependency-wakes.json', {'runtime-source': []}),
                              ('launch-receipts.json', {'receipts': []})]:
            target = self.state / file
            record = w.custody.read(target)
            w.custody.publish(target, dict(record, **changed))
            self.assertEqual(w.main(), 1)
            w.custody.publish(target, record)
        for proof in ('active', 'unknown'):
            with patch.object(w.custody, 'lifetime', return_value=proof):
                self.assertEqual(w.main(), 1)
        for file, old, new in [(self.native, 'on-request', 'never'), (self.native, '= 3', '= 1'),
                               (self.previous, 'medium', 'high'), (self.config, 'medium', 'high')]:
            value = file.read_text()
            self.write(file, value.replace(old, new))
            self.assertEqual(w.main(), 1)
            self.write(file, value)
        self.authority.unlink()
        self.assertEqual(w.main(), 1)
        self.assertEqual(w.load_run_state(), original)

    def test_drained_adoption_atomic_replay_history_and_bounded_first_admission(self):
        original = self.drained()
        path = self.state / w.RUN_STATE
        before = path.read_bytes()
        with patch.object(w.custody.os, 'replace', side_effect=InterruptedError):
            self.assertEqual(w.main(), 1)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(w.main(), 0)
        saved = path.read_bytes()
        adopted = w.load_run_state()
        self.assertEqual(adopted['version'], 2)
        for key in original.keys() - {'version'}:
            self.assertEqual(adopted[key], original[key])
        self.assertEqual(adopted['selection']['window'], 4096)
        self.assertEqual(adopted['execution_policy']['requested_max_threads'], 3)
        self.assertEqual(w.main(), 1)  # A repeated invocation cannot replace the original.
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(self.active(), adopted['selection'])
        fresh = REPO + '#300'
        deps = {key: {'status': 'current', 'evidence': 'y' * 5000} for key in original['issues']}
        deps['dependency-scan:' + REPO] = {'status': 'current'}
        def read(keys):
            return {k: (dict(disposition='ready') if k == fresh else original['issues'][k]['observation'])
                    for k in keys}
        def admit(*args, state):
            pending = w.load_run_state()['pending']
            self.assertGreater(path.stat().st_size, w.custody.LIMIT)
            self.assertEqual(pending['ready_issues'], [fresh])
            self.assertEqual(len(args[1]), 32)
            prompt = w.coordinator_prompt(args[0], args[1], args[3], args[4])
            self.assertLess(len(prompt.encode()), 65536)
            self.assertNotIn('x' * 100, prompt)
            self.assertEqual(w.custody.excluded(state), set(original['issues']))
            return 0
        self.enterContext(patch('graph_update.record_launch'))
        self.enterContext(patch.multiple(w, verified_scope=lambda *a: ({REPO: {}}, {'other/unbound'}),
            backlog=lambda repos: ([{'repo': REPO, 'number': 1}, {'repo': REPO, 'number': 300}], 0),
            dependency_changes=lambda *args: (deps, [], 0), retirement_changes=lambda *args: ({}, [], 0),
            read_dispositions=read, activation_source=lambda: {'status': 'verified', 'identity': 'new'}))
        with patch.object(w, 'launch', side_effect=admit) as launch:
            w.watch(1, True)
            launch.assert_called_once()
        after = w.load_run_state()
        self.assertEqual(after['prior_installation'], adopted['prior_installation'])
        self.assertEqual(after['reconciled_wakes'], original['reconciled_wakes'])
        self.assertEqual(after['issues'][REF]['original_claim'], original['issues'][REF]['original_claim'])
        self.assertEqual(len(after['source_activation']['pending_reconciliation']), 253 - 32)
        self.assertEqual(w.custody.read(self.state / 'worker-receipt.json'), {'example': 'unmodified'})

    def test_only_current_admitted_coordinator_can_read_dispatch_without_service_or_host_pid(self):
        self.subscription()
        w.custody.publish(self.cache, json.loads(self.service.read_text())['catalog'])
        with patch.object(inference, 'native_catalog', return_value=4096):
            runs = w.load_run_state()
            profile = inference.choose(inference.inventory(w.CONFIG), self.state, runs, 'local')
        self.enterContext(patch.object(graph_update, 'STATE', self.state))
        self.enterContext(patch.object(graph_update, 'source_identity', return_value={
            'manifest_state': 'verified', 'manifest_sha256': 'a' * 64, 'kind': 'git',
            'git_state': 'available', 'revision': 'b' * 40, 'dirty': False}))
        graph_update.record_launch()
        with patch.object(w.platform, 'process_command', return_value=[b'python', os.fsencode(ROOT / 'watcher.py'), b'watch']):
            runs['source_activation'] = w.activation_source()
        self.assertEqual(runs['source_activation']['status'], 'verified')
        session = 'fixture-session'
        stamp = int(time.time())
        runs['pending'] = dict(admission_id='a' * 32, admitted_at=stamp, prior_session=None, exit_status=None,
                               repositories=[REPO], issues=[REF], profile=profile, process=dict(pid=13, start='born'),
                               source_identity=runs['source_activation']['identity'],
                               watcher={'pid': os.getpid(), 'start': w.platform.process_start(os.getpid())})
        w.save_run_state(runs)
        self.write(self.state / 'coordinator.jsonl', json.dumps(dict(type='thread.started', thread_id=session)))
        self.enterContext(patch.object(w.platform, 'process_start', side_effect=AssertionError('host PID')))
        denied = self.enterContext(patch.object(inference, 'native_catalog', side_effect=AssertionError('login')))
        self.enterContext(patch.dict(os.environ, CODEX_THREAD_ID=session, VEZRYN_GRAPH_ADMISSION_ID='a' * 32))
        self.assertEqual(w.dispatch_status(), 'held')  # stale files without either held lock
        for name in ('watcher.lock', 'dispatch.lock'):
            lock = self.enterContext(w.platform.open_lock(self.state / name))
            w.platform.lock_exclusive(lock)
        self.clock.now.return_value += timedelta(hours=1)
        before = (self.state / w.RUN_STATE).read_bytes()
        self.assertEqual(w.dispatch_status(), 'pending')
        self.assertEqual((self.state / w.RUN_STATE).read_bytes(), before)
        for key in ('VEZRYN_GRAPH_ADMISSION_ID', 'CODEX_THREAD_ID'):
            with patch.dict(os.environ, {key: 'other'}):
                self.assertEqual(w.dispatch_status(), 'held')
        for key, value in [('exit_status', 1), ('watcher', {}), ('process', None),
                           ('prior_session', session), ('source_identity', 'other'), ('admitted_at', 1)]:
            w.save_run_state(dict(runs, pending=dict(runs['pending'], **{key: value})))
            self.assertEqual(w.dispatch_status(), 'held')
        for update in ({'hold': {'reason': 'uncertain', 'next_action': 'inspect'}},
                       {'pending': None}, {'selection': {}}, {'selection': dict(profile, readiness='other')}):
            w.save_run_state(dict(runs, **update))
            self.assertEqual(w.dispatch_status(), 'held')
        w.save_run_state(runs)
        self.write(self.native, self.native.read_text() + '# changed\n')
        self.assertEqual(w.dispatch_status(), 'held')
        self.write(w.STOP_REQUEST, 'drain')
        self.assertEqual(w.dispatch_status(), 'draining')
        w.STOP_REQUEST.unlink()
        with patch.object(w, 'admitted_coordinator', side_effect=lambda _: (w.STOP_REQUEST.touch() or True)):
            self.assertEqual(w.dispatch_status(), 'draining')
        denied.assert_not_called()

    def test_archive_native_gate_preserves_log_before_admission(self):
        self.subscription()
        w.custody.publish(self.cache, json.loads(self.service.read_text())['catalog'])
        with patch.object(inference, 'native_catalog', return_value=4096):
            runs = w.load_run_state()
            inference.choose(inference.inventory(w.CONFIG), self.state, runs, 'local')
            w.save_run_state(runs)
        proc = self.intercept()
        with patch.object(w, 'activation_source', return_value=dict(status='verified', identity='old', kind='archive')):
            w.watch(1, True)
        proc.assert_not_called()
        self.assertIsNone(w.load_run_state()['pending'])

    def test_native_clean_selection_expiry_outage_and_recovery(self):
        self.subscription()
        self.assertFalse(self.cache.exists())
        with patch.object(sys, 'argv', ['graph', 'inference', 'use', 'local', '--json']):
            self.assertEqual(w.main(), 0)
        pin = w.load_run_state()['selection']
        self.assertEqual(pin['readiness'], 'native')
        saved = (self.state / w.RUN_STATE).read_bytes()
        self.assertFalse(list(self.state.glob('provider-*.json')))
        for _ in range(2):
            before = self.cache.read_bytes()
            self.clock.now.return_value += timedelta(seconds=301)
            self.serving(refresh=False)
            with self.assertRaises(inference.Unavailable):
                self.active()
            self.serving()
            self.assertEqual(self.active(), pin)
            self.assertNotEqual(before, self.cache.read_bytes())
        for fields in ({'reply': {'id': 2, 'error': 'private-fixture'}}, {'used': 100},
                       {'used': True}, {'login': 'another method'},
                       {'reply': {'id': 2, 'result': {'rateLimits': {}}}},
                       {'models': {'models': [dict(MODEL, context_window=1)]}},
                       {'models': {'models': [dict(MODEL, supported_reasoning_levels=[])]}}):
            self.serving(**fields)
            with self.subTest(fields=fields):
                row = inference.report(w.CONFIG, self.state, w.load_run_state(), False)
                self.assertFalse(row['ready'])
                self.assertNotIn('private-fixture', str(row))
        self.cache.unlink()
        self.serving(refresh=False)
        with self.assertRaises(inference.Unavailable):
            self.active()
        self.serving()
        self.assertEqual(self.active(), pin)
        self.assertEqual(saved, (self.state / w.RUN_STATE).read_bytes())
        with self.assertRaises(inference.Unavailable):
            inference.native_json(b'{"primary": {}, "primary": {"usedPercent": 5}}')

    def test_native_authority_drift_and_offline_inventory(self):
        self.subscription(authority=True)
        data = inference.inventory(w.CONFIG)
        runs = w.load_run_state()
        with self.assertRaisesRegex(inference.Unavailable, 'authority'):
            inference.choose(data, self.state, runs, 'local')
        with patch.object(inference, 'native_catalog', side_effect=AssertionError('offline')):
            row, = inference.report(w.CONFIG, self.state, runs, True)['profiles']
            self.assertFalse(row['ready'])
        self.authority = self.state / ('authority-' + row['revision'] + '.json')
        w.custody.publish(self.authority, dict(version=1, revision=row['revision'], authority='external',
                                               status='available', observed_at=int(time.time())))
        pin = inference.choose(data, self.state, runs, 'local')
        w.save_run_state(runs)
        self.authority.unlink()
        with self.assertRaisesRegex(inference.Unavailable, 'authority'):
            self.active()
        with patch.object(inference, 'native_catalog', side_effect=AssertionError('drift')):
            with patch.dict(os.environ, OPENAI_BASE_URL='https://example.invalid'):
                with self.assertRaises(inference.Unavailable):
                    self.active()
            self.write(self.native, 'profile = "other"\n')
            with self.assertRaises(inference.Unavailable):
                self.active()
        self.assertEqual(w.load_run_state()['selection'], pin)

    def test_native_changed_config_or_drain_during_check(self):
        self.subscription()
        runs = w.load_run_state()
        pin = inference.choose(inference.inventory(w.CONFIG), self.state, runs, 'local')
        w.save_run_state(runs)
        original = self.native.read_text()
        def change():
            self.write(self.native, original + '[agents]\nmax_concurrent_threads_per_session = 1\n')
            return pin['window']
        with patch.object(inference, 'native_catalog', side_effect=lambda *a: change()):
            with self.assertRaisesRegex(inference.Unavailable, 'configuration changed'):
                inference.choose(inference.inventory(w.CONFIG), self.state, runs, 'local')
            self.write(self.native, original)
            with self.assertRaisesRegex(inference.Unavailable, 'configuration changed'):
                self.active()
        self.write(self.native, original)
        def drain(*args):
            self.write(w.STOP_REQUEST, 'stop')
            return pin['window']
        with patch.object(inference, 'native_catalog', side_effect=drain) as check, \
             patch.object(sys, 'argv', ['graph', 'queue', '--dispatch-only', '--json']):
            for _ in range(2):
                self.assertEqual(w.main(), 0)
            check.assert_called_once()
            self.assertEqual(self.out.getvalue().count('"dispatch": "draining"'), 2)
            w.STOP_REQUEST.unlink()
            runs['pending'] = {'profile': pin}
            with patch.object(w.platform, 'launch_prerequisites'), self.assertRaises(w.DispatchStopped):
                w.launch([], state=runs)
            self.assertFalse((self.state / 'coordinator.jsonl').exists())

    def test_regenerated_routes_preserve_native_execution_policy(self):
        self.subscription(authority=True)
        native_route = self.config.read_text()
        native_settings = ('approval_policy = "on-request"\nsandbox_mode = "read-only"\n'
                           'forced_login_method = "chatgpt"\n')
        w.custody.publish(self.cache, json.loads(self.service.read_text())['catalog'])
        self.enterContext(patch.object(inference, 'native_catalog', return_value=4096))
        proc = self.intercept()
        for capacity in (None, 4):
            for native in (False, True, False):
                key = 'max_concurrent_threads_per_session' if native else 'max_threads'
                agents = '' if capacity is None else f'[agents]\n{key} = {capacity}\n'
                self.write(self.config, native_route if native else CONFIG)
                settings = (native_settings if native else self.original) + agents
                self.write(self.native, settings)
                data = inference.inventory(w.CONFIG)
                self.revision = inference.resolve(data, 'local')['revision']
                self.authority = self.state / f'authority-{self.revision}.json'
                self.provider = self.state / f'provider-{self.revision}.json'
                self.observe()
                runs = w.load_run_state()
                if native:
                    legacy = dict(runs)
                    del legacy['execution_policy']
                    with self.assertRaisesRegex(inference.Unavailable, 'original profile'):
                        inference.choose(data, self.state, legacy, 'local')
                    self.write(self.native, native_settings + '[agents]\nmax_threads = 1\n')
                    with self.assertRaisesRegex(inference.Unavailable, 'execution settings'):
                        inference.choose(data, self.state, runs, 'local')
                    self.assertEqual(runs, w.load_run_state())
                    self.write(self.native, settings)
                pin = inference.choose(data, self.state, runs, 'local')
                w.save_run_state(runs)
                runs = w.load_run_state()
                self.assertEqual(inference.report(w.CONFIG, self.state, runs, False)['requested_max_threads'],
                                 capacity)
                self.assertEqual(pin['authority'], 'external')
                runs['pending'] = {'admission_id': 'a' * 32, 'profile': pin, 'repositories': [], 'issues': []}
                with patch.object(w, 'save_run_state'):
                    w.launch([], state=runs)
                argv = proc.call_args.args[0]
                self.assertEqual([argv[i + 1] for i, arg in enumerate(argv) if arg == '-c'],
                                 ['model_provider=' + json.dumps(pin['provider']),
                                  'model_reasoning_effort="medium"'])
                home = Path(proc.call_args.kwargs['env']['CODEX_HOME'])
                self.assertEqual((home / 'config.toml').read_text(), settings)
                # A pre-update selected profile still validates byte-for-byte.
                legacy = w.load_run_state()
                del legacy['execution_policy']
                self.assertEqual(inference.admission(w.CONFIG, self.state, legacy), pin)
        self.assertEqual(proc.call_count, 6)

    def test_native_idle_and_prelaunch_hold(self):
        self.subscription()
        runs = w.load_run_state()
        pin = inference.choose(inference.inventory(w.CONFIG), self.state, runs, 'local')
        w.save_run_state(runs)
        launch = self.intercept()
        with patch.object(inference, 'native_catalog', return_value=4096) as access:
            with patch.object(w, 'backlog', return_value=([], 0)):
                w.watch(1, True)
            access.assert_not_called()
            log = self.state / 'coordinator.jsonl'
            self.write(log, 'prior')
            access.side_effect = [4096, inference.Unavailable('service unavailable')]
            w.watch(1, True)
            launch.assert_not_called()
            self.assertEqual(log.read_text(), 'prior')
            self.assertEqual(w.load_run_state()['selection'], pin)
            access.side_effect = None
            w.watch(1, True)
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0][0], str(self.binary))
            self.assertEqual(w.load_run_state()['last_run']['profile'], pin)
            self.assertEqual(launch.call_args.kwargs['env']['VEZRYN_GRAPH_ADMISSION_ID'],
                             w.load_run_state()['last_run']['admission_id'])

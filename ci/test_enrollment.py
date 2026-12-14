# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Isolated enrollment transactions; no network, worker or service operations."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import watcher


def metadata(repo, number=10):
    return dict(full_name=repo, owner=dict(login=repo.split('/')[0]),
                node_id=f'node-{number}', id=number)


def binding(repo, number=10):
    return dict(name=repo, full_name=repo, owner=repo.split('/')[0],
                repository_id=f'node-{number}', database_id=number,
                bound_at='2026-01-01T00:00:00Z', origin='enrollment')


class EnrollmentTests(unittest.TestCase):
    def test_two_process_edits_do_not_lose_successful_changes(self):
        cases = [([], ('add', 'example/two'), ['example/one', 'example/two']),
                 (['example/two'], ('bind', 'example/two'), ['example/two', 'example/one']),
                 (['example/keep', 'example/revoked'], ('revoke', 'EXAMPLE/revoked'),
                  ['example/keep', 'example/one'])]
        for initial, second, expected in cases:
            with self.subTest(second=second), tempfile.TemporaryDirectory(prefix='Community enrollment ') as folder:
                home = Path(folder)
                config, ready = home / 'config/repos.toml', home / 'read-ready'
                with patch.object(watcher, 'CONFIG', config):
                    watcher.save(initial)
                env = dict(os.environ, VEZRYN_GRAPH_CONFIG=str(config),
                           VEZRYN_GRAPH_STATE=str(home / 'state'), PYTHONDONTWRITEBYTECODE='1')
                # Pause the first real process immediately after its read. The
                # contender must either fail before reading or preserve both edits.
                synthetic = '''import pathlib, sys, watcher
def fake(endpoint):
    name = endpoint.split("/")[-1].lower()
    return dict(full_name="example/"+name, owner=dict(login="example"), node_id=name,
                id=1 if name=="one" else 2), "available"
watcher.repo_read = fake
'''
                command = [sys.executable, '-B', '-c', synthetic + 'watcher.manage(*sys.argv[1:])']
                code = synthetic + '''original = watcher.enrollment_entries
def paused():
    result = original()
    pathlib.Path(sys.argv[1]).touch()
    if sys.stdin.readline() != "continue\\n":
        raise RuntimeError("Test writer interrupted")
    return result
watcher.enrollment_entries = paused
watcher.manage("add", "example/one")
'''
                first = subprocess.Popen([sys.executable, '-B', '-c', code, str(ready)],
                                         cwd=ROOT, env=env, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    deadline = time.monotonic() + 5
                    while not ready.exists() and first.poll() is None and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertTrue(ready.exists(), 'First writer did not reach the controlled read')
                    contender = subprocess.run([*command, *second],
                                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=5)
                    stdout, stderr = first.communicate('continue\n', timeout=5)
                    self.assertEqual(first.returncode, 0, stdout + stderr)
                    self.assertIn(contender.returncode, (0, 1), contender.stderr)
                    if contender.returncode:
                        self.assertIn('retry', contender.stderr.lower())
                        self.assertNotIn('revoke:', contender.stdout)
                        subprocess.run([*command, *second],
                                       cwd=ROOT, env=env, check=True, capture_output=True, timeout=5)
                    with patch.object(watcher, 'CONFIG', config):
                        self.assertEqual(watcher.enrolled(), expected)
                    # Existing case-insensitive idempotence remains unchanged.
                    subprocess.run([*command, 'add', 'EXAMPLE/ONE'],
                                   cwd=ROOT, env=env, check=True, capture_output=True, timeout=5)
                    with patch.object(watcher, 'CONFIG', config):
                        self.assertEqual(watcher.enrolled(), expected)
                finally:
                    if first.poll() is None:
                        first.kill()  # Only this test's child; never a runtime process.
                        first.communicate(timeout=5)

    def test_failed_replace_preserves_config_and_only_cleans_owned_temp(self):
        with tempfile.TemporaryDirectory(prefix='Community interrupted enrollment ') as folder:
            config = Path(folder) / 'config/repos.toml'
            with patch.object(watcher, 'CONFIG', config), contextlib.redirect_stdout(io.StringIO()):
                self.enterContext(patch.object(watcher, 'repo_read', return_value=(metadata('example/new'), 'available')))
                watcher.save(['example/keep'])
                before = config.read_bytes()
                unrelated = config.parent / 'unrelated.tmp'
                unrelated.write_text('retain')
                for failure in (OSError('injected replacement failure'), KeyboardInterrupt()):
                    with patch.object(watcher.os, 'replace', side_effect=failure):
                        with self.assertRaises(type(failure)):
                            watcher.manage('add', 'example/new')
                    self.assertEqual(config.read_bytes(), before)
                    self.assertEqual(unrelated.read_text(), 'retain')
                    self.assertEqual(list(config.parent.glob('*.tmp')), [unrelated])
                # A colliding file was not created by this invocation: preserve it.
                collision = config.with_name(config.name + f'.{os.getpid()}.tmp')
                collision.write_text('also retain')
                if os.name != 'nt':
                    collision.chmod(0o600)
                with self.assertRaises(FileExistsError):
                    watcher.manage('add', 'example/new')
                self.assertEqual(collision.read_text(), 'also retain')
                self.assertEqual(config.read_bytes(), before)
                collision.unlink()
                watcher.manage('add', 'example/new')  # Failure released ownership.
                self.assertEqual(watcher.enrolled(), ['example/keep', 'example/new'])
                if os.name != 'nt':
                    self.assertEqual(config.stat().st_mode & 0o777, 0o600)
                    self.assertEqual(config.with_name(config.name + '.lock').stat().st_mode & 0o777, 0o600)

    def test_mixed_transition_and_failed_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config/repos.toml'
            self.enterContext(patch.object(watcher, 'CONFIG', config))
            watcher.save(['example/legacy', binding('example/app')])
            self.assertEqual(watcher.doctor()['configuration']['repository_count'], 2)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                watcher.manage('list', None)
            self.assertEqual(out.getvalue(), 'example/legacy\nexample/app\n')
            before = config.read_bytes()
            with self.assertRaisesRegex(ValueError, 'unbound'):
                watcher.manage('add', 'example/legacy')
            for data in (None, metadata('example/moved'), metadata('example/legacy') | {'node_id': ''},
                         metadata('example/legacy') | {'id': True}, metadata('example/legacy') | {'owner': {}}):
                with patch.object(watcher, 'repo_read', return_value=(data, 'available')), self.assertRaises(ValueError):
                    watcher.manage('bind', 'example/legacy')
                self.assertEqual(config.read_bytes(), before)
            with patch.object(watcher, 'repo_read', return_value=(metadata('example/legacy', 11), 'available')):
                with patch.object(watcher.os, 'replace', side_effect=OSError()), self.assertRaises(OSError):
                    watcher.manage('bind', 'example/legacy')
                self.assertEqual(config.read_bytes(), before)
                watcher.manage('bind', 'example/legacy')
                self.assertEqual(watcher.enrollment_entries()[0]['origin'], 'readback')
                self.assertEqual(watcher.enrollment_entries()[1], binding('example/app'))
            watcher.manage('revoke', 'EXAMPLE/LEGACY')
            self.assertEqual(watcher.enrollment_entries(), [binding('example/app')])
            for fields in ({'bound_at': '😀'}, {'repository_id': ''}, {'database_id': False},
                           {'unknown': 1}, {'owner': 'other'}):
                with self.assertRaises(ValueError):
                    watcher.save([binding('example/app') | fields])
            self.assertEqual(watcher.enrollment_entries(), [binding('example/app')])

    def test_rename_requires_same_identity_and_reconciled_custody(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config/repos.toml'
            self.enterContext(patch.object(watcher, 'CONFIG', config))
            self.enterContext(patch.object(watcher, 'STATE', Path(folder) / 'state'))
            watcher.save([binding('example/app')])
            before = config.read_bytes()
            for changed in ({'id': 9}, {'node_id': 'another'}):
                with patch.object(watcher, 'repo_read', return_value=(metadata('example/app') | changed, 'available')):
                    for action in ('add', 'bind'):
                        with self.assertRaises(ValueError):
                            watcher.manage(action, 'example/app')
                        self.assertEqual(config.read_bytes(), before)
            with patch.object(watcher, 'repo_read', return_value=(metadata('other/app'), 'available')):
                with self.assertRaisesRegex(ValueError, 'Duplicate'):
                    watcher.manage('add', 'other/app')
                for unresolved in ({'issues': {'example/app#2': {}}}, {'hold': {'reason': 'unverified'}},
                                   {'pending': {'issues': ['example/app#2']}},
                                   {'recovery_checks': [{'issues': ['example/app#2']}]},
                                   {'recovery_refs': ['example/app#2']}):
                    with patch.object(watcher, 'load_run_state', return_value=unresolved), self.assertRaises(RuntimeError):
                        watcher.manage('bind', 'example/app')
                    self.assertEqual(config.read_bytes(), before)
                with watcher.platform.open_lock(watcher.STATE / 'watcher.lock') as lock:
                    watcher.platform.lock_exclusive(lock)
                    with self.assertRaisesRegex(RuntimeError, 'Drain'):
                        watcher.manage('bind', 'example/app')
                watcher.manage('bind', 'example/app')
                self.assertEqual(watcher.enrolled(), ['other/app'])
                self.assertEqual(watcher.admission_check(watcher.enrollment_entries()[0])[0], 'verified')

    def test_watcher_filters_discovery_and_rechecks_before_launch(self):
        # Intercept all remote and native effects. Use actual admission, dispatch,
        # pending state, lock and recovery paths under a disposable profile.
        with tempfile.TemporaryDirectory() as folder, contextlib.ExitStack() as stack:
            home = Path(folder)
            config, state = home / 'config/repos.toml', home / 'state'
            for name, value in [('CONFIG', config), ('STATE', state), ('STOP_REQUEST', state / 'stop-request')]:
                stack.enter_context(patch.object(watcher, name, value))
            stack.enter_context(patch('graph_update.record_launch'))
            stack.enter_context(patch.object(watcher.platform, 'native_journal', return_value=home / 'journal'))
            stack.enter_context(patch.object(watcher, 'native_session', return_value='synthetic'))
            stack.enter_context(patch.object(watcher.subprocess, 'run', side_effect=AssertionError('external call')))
            repos = ['example/' + name for name in ('ok', 'lost', 'moved', 'gone', 'late', 'legacy')]
            ok, lost, moved, gone, late, legacy = repos
            watcher.save([binding(name, i) for i, name in enumerate(repos[:-1], 1)] + [legacy])
            live = {ok: metadata(ok, 1), lost: metadata(lost, 20), moved: metadata('other/app', 3),
                    gone: None, late: metadata(late, 5)}
            def lookup(endpoint):
                repo = endpoint.removeprefix('repos/')
                return live[repo], 'available' if live[repo] else 'timeout'
            stack.enter_context(patch.object(watcher, 'repo_read', side_effect=lookup))
            ready = stack.enter_context(patch.object(watcher, 'ready_metadata', return_value=[
                {'number': 1, 'updatedAt': 'now', 'labels': [{'name': 'status:ready'}]}]))
            report = watcher.queue_report()
            self.assertFalse(report['complete'])
            self.assertEqual([r['identity'] for r in report['repositories']],
                             ['verified', 'rebound', 'renamed', 'unavailable', 'verified', 'unbound'])
            self.assertEqual([c.args[0] for c in ready.call_args_list], [ok, late])
            ready.reset_mock()
            stack.enter_context(patch.object(watcher, 'activation_source', return_value={'status': 'verified', 'identity': 'trial'}))
            deps = stack.enter_context(patch.object(watcher, 'dependency_changes', return_value=({}, [], 0)))
            retire = stack.enter_context(patch.object(watcher, 'retirement_changes', return_value=({}, [], 0)))
            def before(keys):
                self.assertTrue(set(keys) <= {ok + '#1', late + '#1'})
                live[late] = metadata(late, 99)
                return {k: {'disposition': 'claimed' if launch.called else 'ready'} for k in keys}
            stack.enter_context(patch.object(watcher, 'read_dispositions', side_effect=before))
            launch = stack.enter_context(patch.object(watcher, 'launch', return_value=0))
            watcher.platform.prepare_state(state)
            run = watcher.load_run_state()
            run['pending'] = {'issues': [gone + '#1'], 'repositories': [gone], 'prior_session': 'synthetic',
                              'before': {gone + '#1': {'ready_epoch': 'old'}}}
            watcher.save_run_state(run)
            watcher.watch(1, once=True)
            self.assertEqual([c.args[0] for c in ready.call_args_list], [ok, late])
            self.assertEqual(deps.call_args.args[0], [ok, late])
            self.assertEqual(retire.call_args.args[0], [ok, late])
            launch.assert_called_once()
            self.assertEqual(launch.call_args.args[0], [ok])
            self.assertEqual(launch.call_args.args[-1]['ready_candidates'], [ok + '#1'])
            self.assertNotIn(gone, json.dumps(launch.call_args.args[-1]))
            self.assertEqual(watcher.load_run_state()['issues'][gone + '#1']['ready_epoch'], 'old')
            live[ok] = None
            watcher.watch(1, once=True)
            launch.assert_called_once()

    def test_list_and_invalid_name_do_not_create_state(self):
        with tempfile.TemporaryDirectory(prefix='Community enrollment list ') as folder:
            config = Path(folder) / 'absent/repos.toml'
            with patch.object(watcher, 'CONFIG', config), contextlib.redirect_stdout(io.StringIO()):
                watcher.manage('list', None)
                with self.assertRaises(ValueError):
                    watcher.manage('add', 'invalid')
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == '__main__':
    unittest.main()

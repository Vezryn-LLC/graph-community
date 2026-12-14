# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Offline local source identity, including Git and history-free archives."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import graph_update
from ci import check


class VersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = check.check_payload(check.ROOT)

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='Version fixture ')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'source'
        manifest = json.loads(self.payload['MANIFEST.json'])
        for name, content in self.payload.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            path.chmod(int(manifest['files'][name]['mode'], 8) if name != 'MANIFEST.json' else 0o644)
        self.root_patch = patch.object(graph_update, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args],
                                       text=True, stderr=subprocess.PIPE).strip()

    def test_archive_report_plain_json_and_update_unavailable(self):
        with patch.object(graph_update.subprocess, 'run', side_effect=AssertionError('unexpected command')):
            value = graph_update.snapshot()
        source = value['source']
        self.assertEqual(value['schema_version'], 1)
        self.assertEqual(value['release_version'], '0.2.0')
        self.assertEqual(value['publisher_verification'], 'not performed')
        self.assertEqual(value['native_git_context'], 'missing')
        self.assertEqual(value['installed'], source['manifest_sha256'])
        self.assertEqual(value['runtime_identity'], 'unknown')
        self.assertEqual(source, {'kind': 'archive', 'revision': None, 'dirty': None,
                                 'git_state': 'not-present', 'manifest_state': 'verified',
                                 'manifest_sha256': hashlib.sha256(self.payload['MANIFEST.json']).hexdigest()})
        for args in (['version'], ['version', '--json'], ['check-update', '--json']):
            output = io.StringIO()
            with patch.object(sys, 'argv', ['graph_update.py', *args]), contextlib.redirect_stdout(output):
                self.assertEqual(graph_update.main(), 0)
            self.assertNotIn(str(self.root), output.getvalue())
            if '--json' in args:
                self.assertEqual(json.loads(output.getvalue()), value)
            else:
                self.assertIn('source version 0.2.0', output.getvalue())
                self.assertIn('Publisher verification: not performed', output.getvalue())
                self.assertIn('Native Git context: missing', output.getvalue())
                self.assertIn('clean pinned checkout', output.getvalue())
                self.assertIn('dirty: unknown', output.getvalue())
                self.assertIn('Manifest verification: verified', output.getvalue())
        self.assertFalse(value['eligible'])
        with self.assertRaisesRegex(RuntimeError, 'unavailable'):
            graph_update.activate()

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux native sandbox projection')
    def test_empty_sandbox_mount_never_relaxes_host_or_package_checks(self):
        projected = [self.root / name for name in ('.agents', '.aws')]
        for path in projected:
            path.mkdir()
        def rejected():
            with self.assertRaises(AssertionError):
                check.check_payload(self.root, admitted_sandbox=True)
        rejected()  # Arbitrary empty directories are not a native mount.
        with patch.object(os.path, 'ismount', return_value=True), patch.object(os, 'statvfs') as fs:
            fs.return_value.f_flag = 0
            rejected()
            fs.return_value.f_flag = os.ST_RDONLY
            with self.assertRaises(AssertionError):
                check.check_payload(self.root)
            self.assertEqual(graph_update.source_identity()['manifest_state'], 'invalid')
            self.assertEqual(check.check_payload(self.root, admitted_sandbox=True), self.payload)
            other = self.root.parent / 'empty'
            other.mkdir()
            for path in projected:
                (path / 'data').touch()
                rejected()
                (path / 'data').unlink()
                path.rmdir()
                path.symlink_to(other)
                rejected()
                path.unlink()
                path.mkdir()
            (self.root / 'README.md').write_text('edited')
            rejected()

    def test_clean_dirty_git_and_unavailable_git(self):
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', 'fixture')
        value = graph_update.snapshot()
        source = value['source']
        self.assertEqual(value['native_git_context'], 'clean')
        self.assertEqual(value['release_version'], '0.2.0')
        self.assertEqual(value['installed'], self.git('rev-parse', 'HEAD'))
        self.assertEqual(source['revision'], self.git('rev-parse', 'HEAD'))
        self.assertFalse(source['dirty'])
        self.assertEqual(source['manifest_state'], 'verified')
        (self.root / 'README.md').write_text('modified\n')
        value = graph_update.snapshot()
        source = value['source']
        self.assertEqual(value['native_git_context'], 'unverified')
        self.assertIsNone(value['release_version'])
        self.assertIsNone(value['installed'])
        self.assertTrue(source['dirty'])
        self.assertEqual(source['manifest_state'], 'invalid')
        with patch.object(graph_update.subprocess, 'run', side_effect=FileNotFoundError('private diagnostic')):
            source = graph_update.source_identity()
        self.assertEqual(source['git_state'], 'unavailable')
        self.assertIsNone(source['revision'])
        self.assertIsNone(source['dirty'])
        self.assertNotIn('private diagnostic', json.dumps(source))

    def test_package_identity_must_match_verified_source(self):
        for key, replacement in (('package', 'another'), ('release_version', '9.9.9')):
            with self.subTest(key=key):
                manifest = json.loads(self.payload['MANIFEST.json'])
                manifest[key] = replacement
                (self.root / 'MANIFEST.json').write_text(json.dumps(manifest))
                value = graph_update.snapshot()
                self.assertEqual(value['source']['manifest_state'], 'invalid')
                self.assertIsNone(value['release_version'])
                self.assertIsNone(value['installed'])

    def test_manifest_missing_corrupt_wrong_shape_and_changed_payload(self):
        manifest = self.root / 'MANIFEST.json'
        manifest.unlink()
        self.assertEqual(graph_update.source_identity()['manifest_state'], 'missing')
        for content in (b'{broken', b'[]', b'{"files": null}'):
            manifest.write_bytes(content)
            source = graph_update.source_identity()
            self.assertEqual(source['manifest_state'], 'invalid')
            self.assertEqual(source['manifest_sha256'], hashlib.sha256(content).hexdigest())
        manifest.write_bytes(self.payload['MANIFEST.json'])
        (self.root / 'README.md').write_text('modified\n')
        self.assertEqual(graph_update.source_identity()['manifest_state'], 'invalid')
        (self.root / 'README.md').write_bytes(self.payload['README.md'])
        broken = b'def broken(\n'
        (self.root / 'graph_update.py').write_bytes(broken)
        value = json.loads(self.payload['MANIFEST.json'])
        value['files']['graph_update.py']['sha256'] = hashlib.sha256(broken).hexdigest()
        manifest.write_text(json.dumps(value))
        self.assertEqual(graph_update.source_identity()['manifest_state'], 'invalid')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux lifetime and argv fixture')
    def test_local_lifetime_drift_and_drain_are_independent_of_remote_trust(self):
        state = self.root.parent / 'state'
        state.mkdir(mode=0o700)
        overrides = self.root.parent / 'library'
        with patch.dict(os.environ, VEZRYN_GRAPH_LIBRARY=str(overrides)), \
             patch.object(graph_update, 'STATE', state), \
             patch.object(graph_update.platform, 'process_command',
                          return_value=[b'python', os.fsencode(self.root / 'watcher.py'), b'watch']) as argv:
            graph_update.record_launch()
            live = graph_update.snapshot()
            self.assertEqual(live['runtime_identity'], 'verified')
            self.assertEqual(live['running'], live['source']['manifest_sha256'])
            self.assertFalse(live['eligible'])
            with patch.object(graph_update.platform, 'process_start', return_value='reused'):
                self.assertEqual(graph_update.snapshot()['runtime_identity'], 'unknown')
            with patch.dict(os.environ, CODEX_HOME=str(self.root.parent / 'different')):
                self.assertEqual(graph_update.snapshot()['runtime_identity'], 'unknown')
            (overrides / 'playbooks').mkdir(parents=True)
            (overrides / 'playbooks/local.md').write_text('Only for this profile')
            self.assertEqual(graph_update.snapshot()['runtime_identity'], 'mismatch')
            graph_update.record_launch()
            self.assertNotEqual(graph_update.snapshot()['guidance'], live['guidance'])
            (state / 'stop-request').touch()
            self.assertEqual(graph_update.snapshot()['service'], 'draining')
            (self.root / 'watcher.py').write_text('# changed')
            self.assertFalse(graph_update.snapshot()['runtimeMatches'])
            argv.return_value = [b'python', b'other.py', b'watch']
            self.assertEqual(graph_update.snapshot()['runtime_identity'], 'unknown')

    def test_archive_does_not_inherit_parent_git(self):
        subprocess.run(['git', '-C', self.temporary.name, 'init', '-q'], check=True)
        with patch.object(graph_update.subprocess, 'run', side_effect=AssertionError('parent Git queried')):
            self.assertEqual(graph_update.source_identity()['git_state'], 'not-present')


if __name__ == '__main__':
    unittest.main()

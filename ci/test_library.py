# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Offline library/packaging regressions; fake client, no model or GitHub calls."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import library
import watcher

spec = importlib.util.spec_from_file_location('package_check', ROOT / 'ci/check.py')
package_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_check)


class LibraryTests(unittest.TestCase):
    def test_explain_provenance_and_missing_invalid_locations(self):
        with tempfile.TemporaryDirectory(prefix='Community provenance ') as folder:
            base = Path(folder)
            root, overrides = base / 'bundled files', base / 'local overrides'
            (root / 'playbooks').mkdir(parents=True)
            (root / 'playbooks/deliver.md').write_text('# Bundled\n')
            (root / 'playbooks/keep.md').write_text('# Keep\n')
            initial = library.instructions(root, overrides)
            report = library.explain(root, overrides)
            self.assertEqual(report['override_root'], 'missing')
            self.assertFalse(overrides.exists())
            self.assertTrue(all(row['provenance'] == 'bundled' for row in report['entries']))
            self.assertEqual(library.instructions(root, overrides), initial)
            (overrides / 'playbooks').mkdir(parents=True)
            replacement = overrides / 'playbooks/deliver.md'
            replacement.write_text('# Local\n')
            (overrides / 'playbooks/local.md').write_text('# New local guidance\n')
            marker = overrides / 'playbooks/deliver.md.disabled'
            marker.touch()
            (overrides / 'playbooks/invalid.md').mkdir()
            before = library.instructions(root, overrides)
            report = library.explain(root, overrides)
            rows = {row['name']: row for row in report['entries']}
            self.assertEqual(rows['playbooks/deliver.md']['provenance'], 'disabled')
            self.assertNotIn('playbooks/deliver.md', library.resolve(root, overrides))
            self.assertEqual(rows['playbooks/keep.md']['provenance'], 'bundled')
            self.assertEqual(rows['playbooks/local.md']['provenance'], 'overridden')
            self.assertEqual(rows['playbooks/invalid.md']['provenance'], 'missing')
            self.assertEqual(rows['playbooks/invalid.md']['diagnostics'], ['invalid_override_file'])
            self.assertNotIn(str(base), json.dumps(report))
            self.assertNotIn('# Local', json.dumps(report))
            self.assertEqual(library.instructions(root, overrides), before)
            marker.unlink()
            self.assertEqual(library.explain(root, overrides)['entries'][0]['provenance'], 'overridden')
            invalid_root = base / 'not a directory'
            invalid_root.write_text('private content')
            self.assertEqual(library.explain(root, invalid_root)['override_root'], 'invalid')
            self.assertEqual(library.resolve(root, invalid_root), {})
            with patch.object(library, 'resolve', side_effect=PermissionError(str(base))):
                failed = library.explain(root, overrides)
            self.assertEqual(failed['diagnostic'], 'library_inspection_unavailable')
            self.assertNotIn(str(base), json.dumps(failed))

    @unittest.skipIf(os.name == 'nt', 'Symlink creation may require Windows privileges')
    def test_broken_local_choices_never_reactivate_defaults(self):
        with tempfile.TemporaryDirectory(prefix='Community symlink provenance ') as folder:
            base = Path(folder)
            root, overrides = base / 'bundled', base / 'overrides with spaces'
            for directory in (root / 'playbooks', overrides / 'playbooks'):
                directory.mkdir(parents=True)
            (root / 'playbooks/check.md').write_text('# Default\n')
            target = base / 'local target.md'
            target.write_text('# Local\n')
            link = overrides / 'playbooks/check.md'
            link.symlink_to(target)
            report = library.explain(root, overrides)['entries'][0]
            self.assertEqual(report['provenance'], 'overridden')
            self.assertTrue(report['override_symlink'])
            self.assertEqual(library.resolve(root, overrides)['playbooks/check.md'], target)
            target.unlink()
            report = library.explain(root, overrides)['entries'][0]
            self.assertEqual(report['provenance'], 'missing')
            self.assertEqual(report['diagnostics'], ['invalid_override_file'])
            self.assertEqual(library.resolve(root, overrides), {})
            marker = overrides / 'playbooks/check.md.disabled'
            marker.symlink_to(base / 'absent marker target')
            report = library.explain(root, overrides)['entries'][0]
            self.assertEqual(report['provenance'], 'disabled')
            self.assertIn('broken_disable_marker', report['diagnostics'])
            link.unlink()
            self.assertEqual(library.resolve(root, overrides), {})
            target.write_text('# Local\n')
            marker.unlink()
            marker.symlink_to(target)
            self.assertEqual(library.explain(root, overrides)['entries'][0]['provenance'], 'disabled')
            self.assertEqual(library.resolve(root, overrides), {})

    def test_explain_cli_is_opt_in_and_read_only(self):
        with tempfile.TemporaryDirectory(prefix='Community explanation CLI ') as folder:
            base = Path(folder)
            overrides = base / 'overrides'
            env = dict(os.environ, HOME=str(base), USERPROFILE=str(base),
                       VEZRYN_GRAPH_CONFIG=str(base / 'config/repos.toml'),
                       VEZRYN_GRAPH_STATE=str(base / 'state'), VEZRYN_GRAPH_LIBRARY=str(overrides))
            def run(*args):
                return subprocess.run([sys.executable, '-B', str(ROOT / 'watcher.py'), 'library', *args],
                                      env=env, capture_output=True, text=True, check=True)
            normal = run().stdout
            self.assertEqual(normal, library.instructions(ROOT, overrides) + '\n')
            report = json.loads(run('--explain').stdout)
            self.assertEqual(report['version'], 1)
            self.assertEqual(report['override_root'], 'missing')
            self.assertEqual(len(report['entries']), 47)
            self.assertNotIn(str(ROOT), json.dumps(report))
            self.assertEqual(list(base.iterdir()), [])
            self.assertEqual(run().stdout, normal)

    def test_fresh_defaults_overrides_disable_and_replacement(self):
        with tempfile.TemporaryDirectory(prefix='Community library ') as folder:
            base = Path(folder)
            install, overrides = base / 'app', base / 'local library'
            for name in ('policies', 'playbooks', 'skills'):
                shutil.copytree(ROOT / name, install / name)
            initial = library.resolve(install, overrides)
            self.assertEqual(len(initial), 47)
            self.assertEqual(sum(name.startswith('playbooks/') for name in initial), 25)
            self.assertEqual(sum(name.startswith('skills/') for name in initial), 15)
            self.assertTrue(all(path.is_relative_to(install) for path in initial.values()))
            self.assertIn('policies/CREATIVE_ROUTING.md', initial)
            with patch.object(watcher, 'CONFIG', base / 'config/repos.toml'):
                self.assertEqual(watcher.enrolled(), [])
            replacement = overrides / 'playbooks/implement-and-deliver.md'
            replacement.parent.mkdir(parents=True)
            replacement.write_text('# Local delivery\nUse the authorized local workflow.\n')
            self.assertEqual(library.resolve(install, overrides)[replacement.relative_to(overrides).as_posix()], replacement)
            # Replacing installed defaults must not replace operator files.
            (install / 'playbooks/implement-and-deliver.md').write_text('# Changed installed default\n')
            self.assertEqual(library.resolve(install, overrides)['playbooks/implement-and-deliver.md'].read_text(), replacement.read_text())
            marker = replacement.with_name(replacement.name + '.disabled')
            marker.touch()
            self.assertNotIn('playbooks/implement-and-deliver.md', library.resolve(install, overrides))
            marker.unlink()
            replacement.unlink()
            self.assertEqual(library.resolve(install, overrides)['playbooks/implement-and-deliver.md'], install / 'playbooks/implement-and-deliver.md')
            skill = overrides / 'skills/change-aware-verification/SKILL.md.disabled'
            skill.parent.mkdir(parents=True)
            skill.touch()
            self.assertNotIn('skills/change-aware-verification/SKILL.md', library.resolve(install, overrides))
            custom = base / 'custom/playbooks/local-check.md'
            custom.parent.mkdir(parents=True)
            custom.write_text('# Local check\n')
            with patch.dict(os.environ, {'VEZRYN_GRAPH_LIBRARY': str(custom.parents[1])}):
                prompt = watcher.coordinator_prompt(['example/project'])
                self.assertIn(str(custom), prompt)
                self.assertNotIn(str(overrides), prompt)

    @unittest.skipIf(os.name == 'nt', 'POSIX fake-client executable; not a native Windows trial')
    def test_routed_literal_handoff_through_existing_launch(self):
        with tempfile.TemporaryDirectory(prefix='Community handoff ') as folder:
            base = Path(folder)
            client, packet = base / 'fake-client', base / 'packet.json'
            client.write_text(f'''#!{sys.executable}
import json, os, pathlib, sys
prompt = sys.stdin.read()
paths = dict((line[2:].split(" => ", 1)[0], json.loads(line[2:].split(" => ", 1)[1]))
             for line in prompt.splitlines() if line.startswith("- ") and " => " in line)
selected = json.loads(os.environ["TEST_SELECTED"])
missing = [name for name in selected if name not in paths]
pathlib.Path(os.environ["TEST_PACKET"]).write_text(json.dumps({{"argv": sys.argv[1:], "missing": missing,
 "original_issue": os.environ["TEST_ISSUE"],
 "instructions": [pathlib.Path(paths[name]).read_text() for name in selected if name in paths]}}))
''')
            client.chmod(0o755)
            overrides = base / 'overrides'
            replacement = overrides / 'playbooks/implement-and-deliver.md'
            replacement.parent.mkdir(parents=True)
            replacement.write_text('# Whole local replacement\nDeliver this exact text.\n')
            routes = (
                ('implement-and-deliver', 'change-aware-verification'),
                ('diagnose-and-repair', 'repair-and-resume'),
                ('document-and-verify', 'outcome-driven-engineering'),
                ('rapid-prototype', 'prototype-first'),
                ('investigate-and-recommend', 'execution-intent-preservation'),
                ('integrate-and-verify', 'source-custody'),
                ('pr-maintenance', 'change-aware-verification'),
                ('launch-and-observe', 'observable-progress'),
                ('pause-and-recover', 'context-continuity'),
            )
            state = base / 'state'
            env = {'VEZRYN_GRAPH_LIBRARY': str(overrides), 'TEST_PACKET': str(packet),
                   'TEST_ISSUE': 'https://github.com/example/project/issues/1'}
            def launch():
                run = {'version': 2, 'pending': {'issues': [], 'repositories': ['example/project']},
                       'hold': None, 'issues': {}}
                status = watcher.launch(['example/project'], state=run)
                self.assertGreater(run['pending']['process']['pid'], 0)
                return status
            # Only discovery/prerequisite checks are substituted. The real launch
            # function creates the process, streams its inventory and waits for it.
            with patch.dict(os.environ, env), patch.object(watcher, 'STATE', state), \
                 patch.object(watcher, 'STOP_REQUEST', state / 'stop-request'), \
                 patch.object(watcher.platform, 'launch_prerequisites'), \
                 patch.object(watcher.platform, 'executable', return_value=str(client)):
                for playbook, skill in routes:
                    selected = [f'playbooks/{playbook}.md', f'skills/{skill}/SKILL.md']
                    with self.subTest(playbook=playbook), patch.dict(os.environ, {'TEST_SELECTED': json.dumps(selected)}):
                        self.assertEqual(launch(), 0)
                        result = json.loads(packet.read_text())
                        self.assertEqual(result['argv'], ['exec', '--json', '-C', str(ROOT), '-'])
                        self.assertEqual(result['original_issue'], env['TEST_ISSUE'])
                        self.assertEqual(result['missing'], [])
                        effective = library.resolve(ROOT, overrides)
                        self.assertEqual(result['instructions'], [effective[name].read_text() for name in selected])
                replacement.with_name(replacement.name + '.disabled').touch()
                with patch.dict(os.environ, {'TEST_SELECTED': json.dumps(['playbooks/implement-and-deliver.md'])}):
                    self.assertEqual(launch(), 0)
                    result = json.loads(packet.read_text())
                    self.assertEqual(result['missing'], ['playbooks/implement-and-deliver.md'])
                    self.assertEqual(result['instructions'], [])

    def test_package_content_links_and_foreign_history_rejection(self):
        package_check.check_content('allowed', b'VEZRYN_GRAPH_CONFIG https://github.com/Vezryn-LLC/graph-community')
        for content in (b'/' + b'home/example/private', b'Vezryn' + b'-LLC/private-source',
                        b'gh' + b'p_' + b'x' * 24, b'-----BEGIN ' + b'PRIVATE KEY-----'):
            with self.subTest(content=content), self.assertRaises(AssertionError):
                package_check.check_content('contaminated', content)
        with tempfile.TemporaryDirectory(prefix='Community payload contamination ') as folder:
            root = Path(folder)
            for name in package_check.PAYLOAD_FILES | {'MANIFEST.json'}:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            # Editing the hash manifest cannot authorize an unreviewed source path.
            manifest = json.loads((root / 'MANIFEST.json').read_text())
            (root / 'operational.log').write_text('synthetic local state')
            manifest['files']['operational.log'] = {'sha256': 'unused', 'mode': '0o644'}
            (root / 'MANIFEST.json').write_text(json.dumps(manifest))
            rejected = subprocess.run([sys.executable, '-B', str(root / 'ci/check.py')],
                                      capture_output=True, text=True)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn('operational.log', rejected.stderr)
        with tempfile.TemporaryDirectory(prefix='Community foreign history ') as folder:
            root = Path(folder)
            self.assertIn('archive', package_check.check_history(root))
            (root / 'a.md').write_text('[missing](missing.md)\n')
            with self.assertRaises(AssertionError):
                package_check.check_links(root, ['a.md'])
            (root / 'missing.md').write_text('# Present\n')
            self.assertEqual(package_check.check_links(root, ['a.md']), 1)
            subprocess.run(['git', '-c', 'init.templateDir=', 'init', '-q', str(root)], check=True)
            subprocess.run(['git', '-C', str(root), '-c', 'user.name=Example', '-c',
                            'user.email=example@example.invalid', '-c', 'core.hooksPath=' + os.devnull,
                            'commit', '-q', '--allow-empty', '-m', 'Unrelated root'], check=True)
            with self.assertRaisesRegex(AssertionError, 'Unexpected Git roots'):
                package_check.check_history(root)


class PacketTests(unittest.TestCase):
    issue = 'https://github.com/example/project/issues/7'

    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='Worker guidance ')
        self.addCleanup(directory.cleanup)
        home = Path(directory.name)
        self.local = home / 'overrides'
        self.env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                        VEZRYN_GRAPH_LIBRARY=str(self.local), VEZRYN_GRAPH_CONFIG=str(home / 'repos.toml'),
                        VEZRYN_GRAPH_STATE=str(home / 'state'))

    def cli(self, *args, failure=False):
        result = subprocess.run([sys.executable, '-B', str(ROOT / 'watcher.py'), 'library', *args],
                                capture_output=True, env=self.env)
        if failure:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b'')
            self.assertNotIn(str(self.local).encode(), result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def hook(self, event):
        result = subprocess.run([sys.executable, '-B', str(ROOT / '.codex/hooks/lifecycle.py')],
                                input=json.dumps({'hook_event_name': event}), text=True,
                                env=self.env, capture_output=True, check=True)
        message = json.loads(result.stdout)['hookSpecificOutput']['additionalContext']
        limit = json.loads((ROOT / '.codex/hooks.json').read_text())['hooks'][event][0]['hooks'][0]
        self.assertLessEqual(len(message.encode()), limit['additionalContextLimit'])
        return message

    def test_core_and_topics_respect_whole_replacements_and_code_examples(self):
        policy = self.local / 'policies/ISSUE_SELECTION.md'
        policy.parent.mkdir(parents=True)
        body = b'# Local rules\n```md\n<!-- graph-on-demand -->\n## Example\n```\n## Always\nCheck owner.'
        policy.write_bytes(body)
        self.assertIn(body, self.cli('--core'))
        self.cli('--read', 'ISSUE_SELECTION#resolve-blocked-dependencies', failure=True)
        topic = b'## Test one\n~~~md\n## Example\n~~~\nOnly for tests.'
        policy.write_bytes(body + b'\n<!-- graph-on-demand -->\n' + topic)
        brief = self.cli('--core')
        self.assertIn(b'ISSUE_SELECTION topics: test-one', brief)
        self.assertNotIn(b'Only for tests.', brief)
        self.assertIn(b'plan-large-delivery', brief)
        self.assertNotIn(b'# Visible work', brief)
        self.assertEqual(self.cli('--read', 'ISSUE_SELECTION#test-one'), topic + b'\n')
        for suffix in (b'\n## Test one\nduplicate', b'\n<!-- graph-on-demand -->', b'\n## '):
            policy.write_bytes(body + b'\n<!-- graph-on-demand -->\n' + topic + suffix)
            with self.assertRaises(ValueError):
                library.core(library.resolve(ROOT, self.local))
            self.assertEqual(self.cli('--read', 'ISSUE_SELECTION'), policy.read_bytes() + b'\n')

    def test_all_delivery_boundaries_and_selected_methods(self):
        entries = library.resolve(ROOT, self.local)
        topics = library.sections(library.document(entries, 'policies/DELEGATION.md'))[1]
        paths = [('at-merge', 'implement-and-deliver', 'change-aware-verification'),
                 ('draft-only', 'prepare-draft-pr', 'source-custody'),
                 ('staged', 'design-and-prototype', 'visual-critique'),
                 ('evidence-only', 'investigate-and-recommend', 'evidence-review'),
                 ('contribution', 'independent-review', 'interaction-accessibility')]
        self.assertEqual(set(library.MODES), {row[0] for row in paths})
        for mode, playbook, skill in paths:
            with self.subTest(mode=mode):
                output = library.packet(entries, [self.issue, mode, playbook, skill, skill])
                self.assertEqual(output.splitlines()[0], self.issue)
                self.assertIn(topics['worker-instructions'], output)
                self.assertEqual('Graph retirement pending' in output, mode != 'contribution')
                for selected in library.MODES:
                    self.assertEqual(topics[selected] in output, mode == selected)
                for name in ('policies/ENGINEERING.md', f'playbooks/{playbook}.md', f'skills/{skill}/SKILL.md'):
                    self.assertEqual(output.count(entries[name].read_bytes().decode()), 1)
        for args in (['example/project#7', 'staged', 'implement-and-deliver'],
                     [self.issue, 'release', 'implement-and-deliver'],
                     [self.issue, 'staged', '../policies/ENGINEERING']):
            with self.assertRaises(ValueError):
                library.packet(entries, args)
        for policy, name in [('ISSUE_LIFECYCLE', 'parent-delivery'), ('ISSUE_LIFECYCLE', 'activation-recovery'),
                             ('DELEGATION', 'interruption-and-handoff'), ('ROUTING_MATRIX', 'specialist-methods')]:
            self.assertIn(name, library.sections(entries[f'policies/{policy}.md'].read_bytes().decode())[1])

    def test_prompt_hooks_and_private_packet_share_effective_inputs(self):
        key = 'policies/ENGINEERING.md'
        policy = self.local / key
        policy.parent.mkdir(parents=True)
        literal = '# Only this replacement\r\nKeep this — exactly.\r\n'.encode()
        policy.write_bytes(literal)
        packet = ['--packet', self.issue, 'staged', 'implement-and-deliver']
        output = self.cli(*packet)
        self.assertIn(literal, output)
        self.assertIn(hashlib.sha256(literal).hexdigest().encode(), output)
        self.assertIn('library --core', self.hook('SessionStart'))
        self.assertIn(literal.decode(), self.hook('SubagentStart'))
        with patch.dict(os.environ, self.env):
            prompt = watcher.coordinator_prompt(['example/project'])
            self.assertIn('library --packet', prompt)
            self.assertIn(json.dumps(str(policy.resolve())), prompt)
            self.assertNotIn(json.dumps(str(ROOT / key)), prompt)
            policy.write_text('long replacement ' * 100)
            self.assertIn('complete effective ENGINEERING', self.hook('SubagentStart'))
            policy.write_bytes(b'\xff')
            self.cli(*packet, failure=True)
            self.assertIn('unavailable', self.hook('SubagentStart'))
            marker = policy.with_name(policy.name + '.disabled')
            if os.name != 'nt':
                policy.unlink()
                policy.symlink_to(self.local / 'missing')
                self.assertNotIn(key, watcher.coordinator_prompt(['example/project']))
                self.cli('--core', failure=True)
                self.cli(*packet, failure=True)
                self.assertIn('unavailable', self.hook('SubagentStart'))
                policy.unlink()
                marker.symlink_to(self.local / 'missing')
            else:
                marker.touch()
            self.assertNotIn(key, watcher.coordinator_prompt(['example/project']))
            self.assertIn('unavailable', self.hook('SubagentStart'))
            self.cli('--core', failure=True)
            self.cli(*packet, failure=True)

    def test_missing_worker_terms_and_disabled_methods_never_fall_back(self):
        terms = self.local / 'policies/DELEGATION.md'
        terms.parent.mkdir(parents=True)
        terms.write_text('Only local instructions.')
        args = ['--packet', self.issue, 'staged', 'design-and-prototype', 'visual-critique']
        self.cli(*args, failure=True)
        terms.write_text('Local\n<!-- graph-on-demand -->\n## Worker instructions\nLocal role\n'
                         '## Staged\nLocal boundary\n## Worker closeout\nLocal handoff\n')
        self.assertIn(b'Local boundary', self.cli(*args))
        for key in ('skills/visual-critique/SKILL.md', 'playbooks/design-and-prototype.md'):
            marker = self.local / (key + '.disabled')
            marker.parent.mkdir(parents=True)
            marker.touch()
            self.cli(*args, failure=True)
            marker.unlink()


if __name__ == '__main__':
    unittest.main()

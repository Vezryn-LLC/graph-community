# Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026).
"""Fixed local Graph revision checks and explicit, drain-first activation.

No caller-selected repository, executable, shell command or service is accepted.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import stat
from pathlib import Path
import subprocess
import sys
import time

# Runtime commands must leave the reviewed payload unchanged.
sys.dont_write_bytecode = True
import graph_platform as platform
import library
import recovery

ROOT = Path(__file__).resolve().parent
_, STATE = platform.paths()
RUNTIME = ('watcher.py', 'recovery.py', 'inference.py', 'reporting.py', 'library.py', 'graph_update.py', 'graph_platform.py')


def read_json(path):
    try:
        value = recovery.read(path)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, RuntimeError, RecursionError):
        return {}


def runtime_hash():
    digest = hashlib.sha256()
    names = (*RUNTIME, 'graph_windows_native.py') if platform.platform_name() == 'windows' else RUNTIME
    for name in names:
        digest.update(name.encode())
        digest.update((ROOT / name).read_bytes())
    return digest.hexdigest()


def local_context():
    config = platform.paths()[0].absolute()
    overrides = Path(os.environ.get('VEZRYN_GRAPH_LIBRARY', config.parent / 'library')).expanduser()
    native = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
    return {'config': str(config), 'state': str(STATE.absolute()), 'root': str(ROOT),
            'native_home': hashlib.sha256(os.fsencode(native.absolute())).hexdigest(),
            'library': str(overrides.absolute())}


def guidance_digest():
    """Fingerprint effective names and bytes only. Changes require a fresh launch."""
    entries = library.resolve(ROOT, Path(local_context()['library']))
    library.core(entries)  # Missing or invalid standing policies cannot qualify.
    names = [(key, hashlib.sha256(path.read_bytes()).hexdigest()) for key, path in entries.items()]
    return hashlib.sha256(json.dumps(names).encode()).hexdigest()


def installed(source):
    if source['manifest_state'] != 'verified':
        return None
    if source['kind'] == 'archive':
        return source['manifest_sha256']
    if source['git_state'] == 'available' and source['dirty'] is False:
        return source['revision']
    return None


def record_launch():
    """Write local evidence under the watcher lock. Never grant update authority."""
    source = source_identity()
    try:
        guidance = guidance_digest()
    except (OSError, ValueError, RuntimeError):
        guidance = None
    receipt = dict(local_context(), version=2, runner=os.environ.get('VEZRYN_GRAPH_RUNNER_ID'),
                   pid=os.getpid(), start=platform.process_start(os.getpid()), runtime=runtime_hash(),
                   revision=source['revision'], dirty=source['dirty'], installed=installed(source),
                   manifest=source['manifest_sha256'], guidance=guidance, launchedAt=int(time.time()))
    recovery.publish(STATE / 'watcher-launch.json', receipt)


def source_identity(*, admitted_sandbox=False):
    """Inspect this source tree only; never use a containing checkout's identity."""
    source = {'kind': 'git' if (ROOT / '.git').exists() else 'archive',
              'revision': None, 'dirty': None, 'git_state': 'not-present',
              'manifest_sha256': None, 'manifest_state': 'missing'}
    if source['kind'] == 'git':
        source['git_state'] = 'unavailable'
        env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0')
        def inspect(*args):
            result = subprocess.run((platform.executable('git'), '--no-replace-objects',
                                     '-c', 'core.fsmonitor=false', *args), cwd=ROOT,
                                    env=env, capture_output=True, text=True, timeout=5,
                                    check=True)
            return result.stdout.strip()
        try:
            if Path(inspect('rev-parse', '--show-toplevel')).resolve() == ROOT.resolve():
                revision = inspect('rev-parse', '--verify', 'HEAD')
                if re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', revision):
                    source['revision'] = revision
                    source['dirty'] = bool(inspect('status', '--porcelain', '--untracked-files=normal'))
                    source['git_state'] = 'available'
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
            pass  # No Git stderr or local paths in the public report.
    manifest = ROOT / 'MANIFEST.json'
    try:
        if manifest.is_symlink():
            source['manifest_state'] = 'invalid'
        elif manifest.exists():
            source['manifest_state'] = 'invalid'
            source['manifest_sha256'] = hashlib.sha256(manifest.read_bytes()).hexdigest()
            # The archive builder and version command share one payload contract.
            # Its assertions must be enabled before claiming verification.
            if sys.flags.optimize:
                source['manifest_state'] = 'unavailable'
            else:
                from ci.check import check_payload
                payload = check_payload(ROOT, admitted_sandbox=admitted_sandbox)
                if hashlib.sha256(payload['MANIFEST.json']).hexdigest() != source['manifest_sha256']:
                    return source
                source['manifest_state'] = 'verified'
    except ImportError:
        source['manifest_state'] = 'unavailable'
    except (OSError, ValueError, AssertionError, KeyError, TypeError, SyntaxError, RecursionError, OverflowError):
        source['manifest_state'] = 'invalid'
    return source


def runtime_evidence(source):
    """The launch receipt belongs to one private profile and one live process."""
    result = dict(service='unknown', runtime_identity='unknown', runtimeMatches=None,
                  installed=installed(source), dirty=source['dirty'], running=None,
                  runningDirty=None, guidance=None)
    try:
        if os.name == 'posix':
            info = STATE.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                return result
        platform.check_private(STATE, directory=True)
        receipt = read_json(STATE / 'watcher-launch.json')
        if (receipt.get('version') != 2 or recovery.lifetime(receipt) != 'active'
                or any(receipt.get(k) != v for k, v in local_context().items())):
            return result
        pid = receipt['pid']
        if platform.platform_name() == 'linux':
            argv = platform.process_command(pid)
            if b'watch' not in argv[2:]:
                return result
            script = Path(os.fsdecode(argv[argv.index(b'watch', 2) - 1]))
            if not script.is_absolute():
                script = Path(f'/proc/{pid}/cwd') / script
            if script.resolve(strict=True) != ROOT / 'watcher.py':
                return result
        running = receipt.get('installed')
        if not isinstance(running, str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', running):
            running = None
        dirty = receipt.get('dirty')
        result.update(runtime_identity='mismatch', runtimeMatches=False, running=running,
                      runningDirty=dirty if type(dirty) is bool else None)
        result['guidance'] = guidance_digest()
        matches = (running is not None and running == result['installed']
                   and receipt.get('manifest') == source['manifest_sha256']
                   and receipt.get('runtime') == runtime_hash()
                   and receipt.get('guidance') == result['guidance'])
        if recovery.lifetime(receipt) != 'active':
            return result
        result.update(service='draining' if library.present(STATE / 'stop-request') else 'running',
                      runtime_identity='verified' if matches else 'mismatch', runtimeMatches=matches)
    except (OSError, RuntimeError, ValueError, OverflowError, IndexError):
        pass
    return result


def snapshot(check_remote=False):
    source = source_identity()
    version = None
    if source['manifest_state'] == 'verified':
        # check_payload matched both the declared version and the entire payload.
        from ci.check import RELEASE_VERSION
        version = RELEASE_VERSION
    context = 'missing' if source['kind'] == 'archive' else 'unverified'
    if source['kind'] == 'git' and installed(source):
        context = 'clean'
    return {**platform.capabilities(), 'schema_version': 1,
            'package': 'graph-community', 'release_version': version,
            'publisher_verification': 'not performed', 'native_git_context': context,
            'source': source, **runtime_evidence(source),
            'summary': 'No reviewed Community update origin', 'eligible': False,
            'diagnostic': 'Automatic updates unavailable. Drain before switching reviewed installations.'}


def plain_report(value):
    source = value['source']
    dirty = 'unknown' if source['dirty'] is None else ('yes' if source['dirty'] else 'no')
    return '\n'.join((
        f"Graph Community source report (schema {value['schema_version']})",
        f"Package: {value['package']} (source version {value['release_version'] or 'unknown'})",
        f"Publisher verification: {value['publisher_verification']}",
        f"Native Git context: {value['native_git_context']}. "
        "Native work requires a clean pinned checkout and trusted project hooks.",
        f"Source: {source['kind']}; Git: {source['git_state']}",
        f"Revision: {source['revision'] or 'unknown'}; dirty: {dirty}",
        f"Manifest SHA256: {source['manifest_sha256'] or 'unknown'}",
        f"Manifest verification: {source['manifest_state']}",
        f"Installed: {value['installed'] or 'unknown'}",
        f"Runtime identity: {value['runtime_identity']}; service: {value['service']}",
        value['summary'], value['diagnostic']))


def activate():
    raise RuntimeError('No reviewed Community update origin; source activation unavailable')


def main():
    args = sys.argv[1:]
    if (not args or args[0] not in ('version', 'check-update', 'apply-update')
            or args[1:] not in ([], ['--json'])):
        print('Usage: graph {version|check-update|apply-update} [--json]', file=sys.stderr)
        return 2
    try:
        value = activate() if args[0] == 'apply-update' else snapshot()
        print(json.dumps(value) if '--json' in args else plain_report(value))
        return 0
    except (RuntimeError, OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

"""Opt-in native routing. Only explicit native readiness uses the client for access checks."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import time
import tomllib

import graph_platform as platform
import recovery

MAX_AGE = 300
IDENTIFIER = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}')
MODEL = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,127}')
EFFORT = re.compile(r'[a-z][a-z0-9_-]{0,31}')
READ_ERRORS = (OSError, ValueError, TypeError, RuntimeError, RecursionError, OverflowError)


class Unavailable(Exception):
    """Only fixed, operator-safe diagnostics cross this boundary."""


def require(ok, reason):
    if not ok:
        raise Unavailable(reason)


def inventory(config):
    try:
        path = config.with_name('inference.toml')
        try:
            path.lstat()
        except FileNotFoundError:
            return None
        with platform.private_read(path, limit=65536) as source:
            data = tomllib.load(source)
        profiles = data.get('profiles')
        require(type(data.get('version')) is int and data['version'] == 1
                and not set(data) - {'version', 'profiles', 'authority'}
                and ('authority' not in data or IDENTIFIER.fullmatch(data['authority']))
                and isinstance(profiles, dict) and profiles
                and len({name.lower() for name in profiles}) == len(profiles),
                'Check inference.toml version, authority and unique profile names.')
        for name, route in profiles.items():
            require(IDENTIFIER.fullmatch(name) and isinstance(route, dict)
                    and set(route) - {'readiness'} == {'provider', 'model', 'reasoning_effort'}
                    and ('readiness' not in route or (route['readiness'] == 'native'
                                                      and route['provider'] == 'openai'))
                    and IDENTIFIER.fullmatch(route['provider']) and MODEL.fullmatch(route['model'])
                    and EFFORT.fullmatch(route['reasoning_effort']),
                    'Check provider, model, reasoning_effort and optional native readiness in inference.toml.')
        return data
    except READ_ERRORS:
        raise Unavailable('Check inference.toml syntax and private permissions.') from None


def visible_model(data, route):
    rows = data.get('models') if isinstance(data, dict) else None
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows),
            'Supply a model catalog with a models array.')
    selected = [row for row in rows if row.get('slug') == route['model']]
    require(len(selected) == 1 and selected[0].get('visibility') == 'list',
            'The selected model must appear once and be visible in both catalogs.')
    entry = selected[0]
    levels = entry.get('supported_reasoning_levels')
    require(isinstance(levels, list) and all(isinstance(level, dict) for level in levels)
            and sum(level.get('effort') == route['reasoning_effort'] for level in levels) == 1,
            'Confirm the configured reasoning effort in both catalogs.')
    window = entry.get('context_window')
    require(type(window) is int and window > 0, 'Confirm the model context window.')
    return window


def native_json(raw):
    def unambiguous(pairs):
        row = dict(pairs)
        require(len(row) == len(pairs), 'Ambiguous native response. Check the client and service.')
        return row
    return json.loads(raw, object_pairs_hook=unambiguous)


def check_capacity(binary, cwd):
    """Make a zero-generation service read. Do not log account replies."""
    # Keep stdin open through the reply. Closing a batch pipe can stop the
    # server before it has processed the request.
    command = [binary, '--strict-config', 'app-server', '--listen', 'stdio://']
    failure = 'Native service unavailable. Check subscription access and retry the same profile.'
    with subprocess.Popen(command, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, bufsize=0) as proc:
        try:
            deadline = time.monotonic() + 12
            buffered = b''
            with selectors.DefaultSelector() as reader:
                reader.register(proc.stdout, selectors.EVENT_READ)

                def exchange(method, params, number=None):
                    nonlocal buffered
                    message = {'method': method, 'params': params}
                    if number is not None:
                        message['id'] = number
                    proc.stdin.write(json.dumps(message).encode() + b'\n')
                    while number is not None:
                        remaining = deadline - time.monotonic()
                        require(remaining > 0, failure)
                        if b'\n' not in buffered:
                            require(reader.select(remaining), failure)
                            chunk = os.read(proc.stdout.fileno(), 65536)
                            require(chunk and len(buffered) + len(chunk) <= 1024 * 1024, failure)
                            buffered += chunk
                            continue
                        line, buffered = buffered.split(b'\n', 1)
                        response = native_json(line)
                        require(isinstance(response, dict), failure)
                        if 'id' not in response and 'method' in response:
                            continue  # Native notification.
                        require(type(response.get('id')) is int and response['id'] == number
                                and 'error' not in response and isinstance(response.get('result'), dict), failure)
                        return response['result']

                require(exchange('initialize', {'clientInfo': {'name': 'graph', 'version': '1'},
                                                'capabilities': {}}, 1), failure)
                exchange('initialized', {})
                limits = exchange('account/rateLimits/read', {}, 2).get('rateLimits')
                require(isinstance(limits, dict) and isinstance(limits.get('primary'), dict), failure)
                for window in (limits['primary'], limits.get('secondary')):
                    if window is not None:
                        used = window.get('usedPercent') if isinstance(window, dict) else None
                        require(type(used) in (int, float) and 0 <= used <= 100, failure)
                        require(used < 100, 'Native capacity exhausted. Wait for availability on the same profile.')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()


def native_catalog(binary, route):
    """Only the installed client reads login material and refreshes its cache."""
    cwd = Path(__file__).resolve().parent

    def client(*args):
        return subprocess.run([binary, *args], cwd=cwd, timeout=12,
                              stdin=subprocess.DEVNULL, capture_output=True, check=True)

    login = client('login', 'status')
    require((login.stdout + b'\n' + login.stderr).strip() == b'Logged in using ChatGPT',
            'Verify the native subscription login in the selected home.')
    catalog = native_json(client('debug', 'models').stdout)
    window = visible_model(catalog, route)
    require(catalog.get('provider', 'openai') == 'openai', 'Native provider mismatch.')
    check_capacity(binary, cwd)
    return window


def check_native(home, native, route):
    require(platform.platform_name() in ('linux', 'macos'),
            'Native access checks require a supported POSIX host. Use monitored profiles on Windows.')
    info = home.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and not info.st_mode & 0o077,
            'Use a private native home.')
    platform.check_private(home, directory=True)
    try:
        (Path(__file__).resolve().parent / '.codex' / 'config.toml').lstat()
    except FileNotFoundError:
        pass
    else:
        raise Unavailable('Resolve competing project configuration before native readiness checks.')
    require(native.get('forced_login_method') == 'chatgpt'
            and native.get('model_provider', 'openai') == 'openai'
            and native.get('model', route['model']) == route['model']
            and native.get('model_reasoning_effort', route['reasoning_effort']) == route['reasoning_effort']
            and 'openai' not in native.get('model_providers', {})
            and not native.keys() & {'model_catalog_json', 'openai_base_url', 'chatgpt_base_url'}
            and not os.environ.keys() & {'OPENAI_API_KEY', 'CODEX_API_KEY', 'OPENAI_BASE_URL',
                                         'CHATGPT_BASE_URL', 'CODEX_PROFILE'},
            'Use the built-in provider with forced_login_method = "chatgpt", the selected model and effort, '
            'and no competing profile, login, catalog or endpoint overrides.')


def execution_policy(native):
    """Compare the user's execution settings independently of transport and model."""
    agents = native.get('agents', {})
    require(isinstance(agents, dict), 'Check the native agents table.')
    capacity = ('max_concurrent_threads_per_session', 'max_threads')
    values = [agents[key] for key in capacity if key in agents]
    require(not values or len(values) == 1 and type(values[0]) is int and values[0] > 0,
            'Use one positive native agents thread limit or omit it for native defaults.')
    threads = values[0] if values else None
    keys = ('agents', 'features', 'approval_policy', 'approvals_reviewer',
            'sandbox_mode', 'sandbox_workspace_write', 'hooks')
    settings = {key: native[key] for key in keys if key in native}
    settings['agents'] = {key: value for key, value in agents.items() if key not in capacity}
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True, default=str).encode()).hexdigest()
    return {'requested_max_threads': threads, 'digest': digest}


def resolve(data, name, executable=None, *, renew=False, pinned=None, policy=None, previous=None, admitted=False):
    require(data and name in data['profiles'], 'Restore the selected profile or check graph inference list.')
    route = data['profiles'][name]
    try:
        home = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
        require(home.is_absolute(), 'Use an absolute native home.')
        config = home / 'config.toml'
        with platform.private_read(config) as source:
            raw = source.read()
        native = tomllib.loads(raw.decode())
        settings = execution_policy(native)
        if previous is not None:
            require(previous == settings,
                    'Native execution settings changed across providers. Restore the same settings or '
                    'explicitly reselect the original provider with the intended policy while drained.')
        if policy is not None:
            policy.update(settings)
        provider = route['provider']
        providers = native.get('model_providers', {})
        require('profile' not in native and isinstance(providers, dict)
                and (provider == 'openai' or isinstance(providers.get(provider), dict)),
                'Check the explicit native provider definition and remove ambiguous profile selection.')
        static = 'model_catalog_json' in native
        path = Path(native['model_catalog_json']) if static else home / 'models_cache.json'
        require(path.is_absolute(), 'Use an absolute native model catalog path.')
        binary = Path(executable or platform.executable('codex')).resolve(strict=True)

        info = binary.stat()

        def identity(window):
            profile = dict(route, version=1, role='coordinator', harness='codex-exec',
                           name=name, window=window, authority=data.get('authority'),
                           instance=hashlib.sha256(str(home.resolve()).encode()).hexdigest())
            inputs = [profile, hashlib.sha256(raw).hexdigest(), str(binary), info.st_size, info.st_mtime_ns]
            profile['revision'] = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()
            return profile

        if pinned is not None:
            # Reject drift before contacting even the newly configured client.
            require(identity(pinned.get('window')) == pinned,
                    'Profile changed. Restore the pinned inputs and inspect graph inference list.')
        if route.get('readiness') == 'native':
            check_native(home, native, route)
            if admitted and pinned is not None and not renew:
                # Already admitted. Only check immutable inputs against the pin.
                # An execution can outlast the readiness cache.
                return pinned
            if renew:
                # A missing cache is normal. Never ask the native client to
                # refresh through a link or a file owned by someone else.
                try:
                    with platform.private_read(path, shared=True):
                        pass
                except FileNotFoundError:
                    pass
                observed = native_catalog(binary, route)
                check_native(home, native, route)
                current = binary.stat()
                require((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
                        == (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns)
                        and Path(platform.executable('codex')).resolve(strict=True) == binary,
                        'Native launcher changed during readiness check.')
                with platform.private_read(config) as source:
                    require(raw == source.read(), 'Native configuration changed during readiness check.')
            # The native client can publish a readable cache within its private
            # home. This exception does not apply to operator evidence.
            with platform.private_read(path, shared=True) as source:
                platform.check_private(path, shared=True)
                catalog = native_json(source.read())
        else:
            catalog = recovery.read(path)
        window = visible_model(catalog, route)
        if renew and route.get('readiness') == 'native':
            require(window == observed, 'Check the native service and cached context windows.')
        require(catalog.get('provider', provider) == provider and native.get('model_context_window', window) == window,
                'The native provider or context window does not match.')
        if not static:
            stamp = datetime.fromisoformat(catalog.get('fetched_at', ''))
            require(stamp.tzinfo and 0 <= (datetime.now(timezone.utc) - stamp).total_seconds() <= MAX_AGE,
                    'Refresh the native model cache for this provider.')
        return identity(window)
    except subprocess.SubprocessError:
        raise Unavailable('Native access check failed or timed out. Check the client and service.') from None
    except READ_ERRORS:
        raise Unavailable('Check the native launcher, home, private config and current model catalog.') from None


def observation(state, kind, profile):
    try:
        row = recovery.read(state / f"{kind}-{profile['revision']}.json")
        stamp = row.get('observed_at') if isinstance(row, dict) else None
        if (type(stamp) is int and 0 <= time.time() - stamp <= MAX_AGE
                and type(row.get('version')) is int and row['version'] == 1
                and row.get('revision') == profile['revision'] and row.get(kind) == profile[kind]
                and row.get('status') == 'available'):
            return row
    except READ_ERRORS:
        pass
    raise Unavailable(f'Restore {kind} access and publish fresh private {kind} evidence for this revision.')


def check_observations(state, profile):
    if profile.get('readiness') != 'native':
        provider = observation(state, 'provider', profile)
        require(visible_model(provider, profile) == profile['window'],
                'Refresh matching provider and native context windows.')
    if profile['authority']:
        observation(state, 'authority', profile)


TRANSITION = ('Preserve the original profile. Reconcile existing work with its compatible reader '
              'before upgrade. See docs/INFERENCE.md for drained native adoption or empty-profile selection.')


def legacy_selection(state, runs):
    if 'selection' in runs:
        return False
    if any((runs.get(key) or {}).get('profile') is not None for key in ('pending', 'last_run')):
        return True
    for name in ('inference-request.json', 'inference-active.json'):
        try:
            (state / name).lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise Unavailable('Check access to the prior inference selection.') from None
        return True
    return False


def admission(config, state, runs, executable=None, *, policy=None):
    """No implicit default after selection, including across watcher restarts."""
    require(not legacy_selection(state, runs), TRANSITION)
    data = inventory(config)
    pending = (runs.get('pending') or {}).get('profile')
    if data is None and 'selection' not in runs:
        return None
    selected = runs.get('selection')
    require(isinstance(selected, dict) and isinstance(selected.get('name'), str),
            'Use graph inference list and explicitly select a qualified profile while stopped.')
    require(pending is None or pending == selected, 'Pending admission has a different selection. Preserve custody.')
    profile = resolve(data, selected['name'], executable, renew=True, pinned=selected, policy=policy)
    require(profile == selected and (profile.get('readiness') != 'native' or data == inventory(config)),
            'Profile changed. Restore the pinned inputs and inspect graph inference list.')
    check_observations(state, profile)
    return profile


def choose(data, state, runs, name):
    current = runs.get('selection', (runs.get('last_run') or {}).get('profile') or {})
    require(isinstance(current, dict) and (not current.get('authority')
            or current['authority'] == (data or {}).get('authority')),
            'Restore the configured external authority before changing profiles.')
    require(not (runs.get('hold') or runs.get('pending') or runs['issues']
                 or runs.get('recovery_checks') or runs.get('recovery_refs')
                 or (runs.get('source_activation') or {}).get('pending_reconciliation')
                 or (runs.get('source_activation') or {}).get('pending_repositories')),
            'Preserve the current selection until all work and recovery checks are reconciled.')
    policy = {}
    target = (data or {}).get('profiles', {}).get(name, {})
    switching = current.get('provider') and current['provider'] != target.get('provider')
    # Legacy pins already cover the full config bytes. Keep their exact shape
    # and capture the separate cross-provider baseline on explicit selection.
    previous = runs.get('execution_policy')
    if switching and 'selection' in runs and previous is None:
        previous = {}
        try:
            resolve(data, current.get('name'), pinned=current, policy=previous)
        except Unavailable:
            raise Unavailable('Restore and explicitly reselect the original profile while drained '
                              'to record execution settings before switching provider.') from None
    profile = resolve(data, name, renew=True, policy=policy, previous=previous if switching else None)
    check_observations(state, profile)
    runs['execution_policy'] = policy
    runs['selection'] = profile
    return profile


def durable_work_root(path):
    """Check storage for an existing operator grant. Never create or grant it."""
    if any(path.is_relative_to(base) for base in ('/tmp', '/var/tmp', '/run', '/dev', '/proc', '/sys')):
        return False
    result = subprocess.run(['findmnt', '-no', 'FSTYPE', '-T', str(path)], timeout=5, text=True,
                            stdin=subprocess.DEVNULL, capture_output=True, check=True)
    return result.stdout.strip() in {'ext4', 'btrfs', 'xfs', 'zfs', 'f2fs'}


def verify_work_root(path, protected, old, current):
    reason = 'Specify only the approved empty private task directory outside the runtime and controls.'
    info = path.lstat()
    home = Path.home().resolve()
    require(path.is_absolute() and path.resolve(strict=True) == path and stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
            and not home.is_relative_to(path) and not any(path.iterdir())
            and all(not path.is_relative_to(p.resolve()) and not p.resolve().is_relative_to(path)
                    for p in protected)
            and durable_work_root(path), reason)
    before = old.setdefault('sandbox_workspace_write', {})
    after = current.get('sandbox_workspace_write', {})
    grants = before.get('writable_roots', [])
    require(old.get('sandbox_mode') == 'workspace-write' and isinstance(grants, list)
            and str(path) not in grants and after.get('writable_roots') == [*grants, str(path)], reason)
    before['writable_roots'] = [*grants, str(path)]


def verified_worker_journal(path, root, last, workers, issues):
    """Prove lifecycle closure without inferring which task any worker owned."""
    reason = 'Verify the complete original lifecycle journal, scope outcomes and every worker exit.'
    count = workers['starts']
    scopes = last.get('observed_dispositions')
    require(count > 0 and all(type(workers.get(k)) is int and workers[k] == count
            for k in ('attempts', 'returns', 'unmatched_starts', 'unscoped', 'ambiguous_spawn'))
            and isinstance(scopes, dict) and scopes
            and all(re.fullmatch(r'[a-z0-9-]+/[a-z0-9_.-]+#[1-9][0-9]*', key)
                    and (value in ('closed', 'blocked', 'awaiting_merge', 'removed_from_eligible_scope')
                         or key in issues and issues[key]['observation']['disposition'] == value)
                    for key, value in scopes.items())
            and path and path.is_absolute() and path.resolve(strict=True) == path
            and path == Path(root) / '.graph/subagent-events.jsonl', reason)
    directory = path.parent.lstat()
    require(stat.S_ISDIR(directory.st_mode) and directory.st_uid == os.getuid()
            and not directory.st_mode & 0o077, reason)
    starts, stops, attempts, returns = set(), set(), [], []
    call_scopes = {}
    digest = hashlib.sha256()
    with platform.private_read(path, limit=256 * 1024 * 1024) as journal:
        original = os.fstat(journal.fileno())
        for line in journal:
            require(line.endswith(b'\n') and len(line) <= 65536, reason)
            digest.update(line)
            row = native_json(line)
            require(isinstance(row, dict) and isinstance(row.get('session_id'), str), reason)
            if row['session_id'] != last['session']:
                continue
            event = row.get('event')
            agent = row.get('agent_id')
            if event in ('spawn_attempted', 'spawned'):
                # Name-only returns may have neither an issue nor a call ID.
                # Never pair by position, name, time or number of events.
                require(not agent, reason)
                call = row.get('call_digest')
                require(call is None or isinstance(call, str) and re.fullmatch('[a-f0-9]{64}', call), reason)
                if 'source_issue' in row:
                    url = re.fullmatch(r'https://github[.]com/([a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+)/issues/([1-9][0-9]*)',
                                       row['source_issue'])
                    require(url, reason)
                    key = url[1].lower() + '#' + url[2]
                    require(key in scopes and (not call or call_scopes.setdefault(call, key) == key), reason)
                if event == 'spawn_attempted':
                    require(call is None or call not in attempts, reason)
                    attempts.append(call)
                else:
                    require(len(returns) < len(attempts) and
                            (call is None or call in attempts and call not in returns), reason)
                    returns.append(call)
                continue
            require(isinstance(agent, str) and re.fullmatch('[A-Za-z0-9_-]{8,128}', agent), reason)
            if event == 'subagent_started':
                require(agent not in starts, reason)
                starts.add(agent)
            else:
                require(event == 'subagent_stopped' and agent in starts and agent not in stops, reason)
                stops.add(agent)
        final = path.stat()
        require((original.st_dev, original.st_ino, original.st_size, original.st_mtime_ns)
                == (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns)
                and starts == stops and len(starts) == len(attempts) == len(returns) == count
                and set(attempts) == set(returns), reason)
    return digest.hexdigest()


def prior_native_settings(config, previous, profile, active, work_root, state, old_root):
    """Match a retained v1 config to the prior admission, including CLI overrides."""
    home = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
    with platform.private_read(previous) as f:
        raw = f.read()
    with platform.private_read(home / 'config.toml') as f:
        current = tomllib.loads(f.read().decode())
    old = tomllib.loads(raw.decode())
    reason = 'Restore the admitted native home, previous configuration and execution settings.'
    require(home.is_absolute()
            and profile.get('instance') == hashlib.sha256(('graph-codex-profile/v1/' + str(home)).encode()).hexdigest()
            and profile.get('revision') == hashlib.sha256(raw + profile['model'].encode()).hexdigest()
            and old.get('model') == profile['model']
            and old.get('model_reasoning_effort') == profile['reasoning_effort']
            and old.get('model_provider', 'openai') == 'openai'
            and old.get('forced_login_method') == 'chatgpt', reason)
    limit = profile.get('worker_limit')
    require(limit is None or type(limit) is int and limit > 0, reason)
    require(execution_policy(current)['requested_max_threads'] == limit, reason)
    controls = [key for key in ('approval_policy', 'sandbox_mode', 'sandbox_workspace_write') if key in old]
    require(active.get('execution_controls') == controls, reason)
    try:
        with platform.private_read(config.with_name('execution.toml'), 4096) as f:
            shared = tomllib.load(f)
    except FileNotFoundError:
        require(execution_policy(old)['requested_max_threads'] == limit, reason)
    else:
        # v1 applied this shared limit as a command-line override.
        require(set(shared) == {'agents'} and len(shared['agents']) == 1
                and execution_policy(shared)['requested_max_threads'] == limit and limit is not None, reason)
    for settings in (old, current):
        agents = settings.pop('agents', {})
        require(not set(agents) - {'max_threads', 'max_concurrent_threads_per_session'}, reason)
    # The operator can add trust for this exact reviewed checkout. Never
    # generate trust, replace existing entries or accept unrelated additions.
    root = Path(__file__).resolve().parent
    if work_root is not None:
        controls = [root, Path(old_root), config.parent, state, home, previous.parent,
                    Path(os.environ.get('VEZRYN_GRAPH_LIBRARY', config.parent / 'library')).expanduser()]
        controls.extend(Path.home() / key for key in ('.config', '.local', '.ssh', '.gnupg', '.codex', '.agents'))
        verify_work_root(work_root, controls, old, current)
    for table in ('projects', 'hooks'):
        before, after = old.pop(table, {}), current.pop(table, {})
        require(isinstance(before, dict) and isinstance(after, dict), reason)
        if table == 'hooks':
            require(not (set(before) | set(after)) - {'state'}, reason)
            before, after = before.get('state', {}), after.get('state', {})
        require(isinstance(before, dict) and isinstance(after, dict)
                and all(after.get(key) == entry for key, entry in before.items()), reason)
        for key in after.keys() - before.keys():
            if table == 'projects':
                require(key == str(root) and after[key] == {'trust_level': 'trusted'}, reason)
            else:
                require(key.startswith(str(root / '.codex/hooks.json') + ':')
                        and isinstance(after[key], dict) and set(after[key]) == {'trusted_hash'}
                        and isinstance(after[key]['trusted_hash'], str) and after[key]['trusted_hash'], reason)
    require(json.dumps(old, sort_keys=True, default=str) == json.dumps(current, sort_keys=True, default=str), reason)


def adoption_evidence(config, state, runs, data, name, previous, session, work_root, journal):
    """Allow one transition only for drained, explicitly pinned native v1."""
    reason = 'Reconcile prior ownership and private receipts with the compatible reader before adoption.'
    require(platform.platform_name() == 'linux' and runs['version'] == 1
            and not {'selection', 'execution_policy', 'prior_installation', 'acknowledged'} & runs.keys()
            and not (runs['pending'] or runs['hold'] or runs.get('recovery_checks') or runs.get('recovery_refs'))
            and all(row.get('quarantined') is True and not row.get('custody_pending')
                    and row['observation']['disposition'] in {'ready', 'blocked', 'unknown_blocked',
                        'unknown_awaiting_merge', 'retirement_handoff_unresolved'}
                    and 'status:in-progress' not in row['observation'].get('labels', [])
                    for row in runs['issues'].values()), reason)
    last = runs.get('last_run') or {}
    prior = last.get('profile')
    target = (data or {}).get('profiles', {}).get(name, {})
    active = recovery.read(state / 'inference-active.json')
    requested = recovery.read(state / 'inference-request.json')
    require(isinstance(prior, dict) and isinstance(active, dict) and isinstance(requested, dict)
            and requested.get('name') == name == prior.get('name')
            and prior.get('version') == 1 and prior.get('role') == 'coordinator'
            and prior.get('harness') == 'codex-exec' and active.get('kind') == 'codex'
            and active.get('explicit') is True and active.get('ready') is True
            and target.get('readiness') == 'native' and target['provider'] == 'openai'
            and all(target[k] == prior.get(k) for k in ('provider', 'model', 'reasoning_effort'))
            and all(active.get(k) == prior.get(k) for k in
                    ('name', 'provider', 'model', 'reasoning_effort', 'worker_limit', 'revision', 'window'))
            and all(not row.get('authority') or row['authority'] == data.get('authority')
                    for row in (active, requested, prior, runs)), reason)
    require(session and last.get('session') == session == last.get('native_thread_id', session)
            and type(last.get('exit_status')) is int and not last.get('launch_error')
            and recovery.lifetime({'pid': active.get('watcher_pid'), 'start': active.get('watcher_start')}) == 'absent',
            reason)
    launches = recovery.read(state / 'launch-receipts.json')
    require(isinstance(launches, dict) and launches.get('version') == 1
            and isinstance(launches.get('receipts'), list) and launches['receipts']
            and all(recovery.lifetime(item) == 'absent' for item in launches['receipts']), reason)
    admission_id = last.get('admission_id')
    matches = [r for r in launches['receipts'] if r.get('admission') == admission_id or r.get('session') == session]
    require(isinstance(admission_id, str) and admission_id and matches == launches['receipts'][-1:]
            and matches[0].get('session') == session and matches[0].get('admission') == admission_id, reason)
    watcher = recovery.read(state / 'watcher-launch.json')
    require(isinstance(watcher, dict) and isinstance(watcher.get('root'), str)
            and Path(watcher['root']).is_absolute() and watcher.get('pid') == active['watcher_pid']
            and watcher.get('start') == active['watcher_start'], reason)
    workers = runs.get('worker_evidence')
    # v1 reports mapped stop events only when observed. Count parity
    # cannot prove exit. Require the reconciled session and its exact host.
    require(isinstance(workers, dict) and workers.get('session') == session and workers.get('host') == 'absent'
            and all(type(workers.get(k)) is int and workers[k] >= 0
                    for k in ('attempts', 'returns', 'starts', 'unmatched_starts', 'unmatched_stops'))
            and not any(workers.get(k) for k in ('unmatched_stops', 'unverified_scopes', 'history_lost'))
            and not runs.get('history_lost')
            and (not runs.get('nonstart') or runs['nonstart'].get('done') is True), reason)
    activation = runs.get('source_activation')
    wakes = recovery.read(state / 'dependency-wakes.json')
    require(isinstance(wakes, dict) and isinstance(activation, dict)
            and activation.get('status') in ('verified', 'unverified')
            and isinstance(activation.get('last_verified'), str) and activation['last_verified']
            and (activation['status'] != 'verified' or activation.get('identity') == activation['last_verified'])
            and isinstance(wakes.get('runtime-source', {}), dict), reason)
    reconciled = runs.get('reconciled_wakes')
    if reconciled is not None:
        require(isinstance(reconciled, dict) and isinstance(reconciled.get('admission'), str)
                and reconciled['admission'] and isinstance(reconciled.get('digests'), list)
                and all(isinstance(d, str) and re.fullmatch('[a-f0-9]{64}', d)
                        for d in reconciled['digests']), reason)
    prior_native_settings(config, previous, prior, active, work_root, state, watcher.get('root'))
    original = {key: runs[key] for key in ('last_run', 'source_activation', 'worker_evidence', 'reconciled_wakes')
                if key in runs}
    if journal or any(workers.get(k) for k in ('unmatched_starts', 'unscoped', 'ambiguous_spawn')):
        original['journal_digest'] = verified_worker_journal(journal, watcher.get('root'), last, workers, runs['issues'])
    original['watcher'] = watcher
    original['wake_digest'] = hashlib.sha256(json.dumps(wakes, sort_keys=True).encode()).hexdigest()
    return original


def report(config, state, runs, listing):
    if listing:
        data = inventory(config)
        rows = []
        for name in sorted((data or {}).get('profiles', {})):
            item = {'name': name, 'ready': False}
            try:
                item.update(resolve(data, name))
                require(item.get('readiness') != 'native',
                        'Offline listing. Use inference status for the selected native profile.')
                check_observations(state, item)
                item['ready'] = True
            except Unavailable as error:
                item['reason'] = str(error)
            rows.append(item)
        return {'profiles': rows}
    try:
        require(not runs.get('unreadable'), 'Preserve and verify prior recovery records.')
        settings = {}
        profile = admission(config, state, runs, policy=settings)
        reason = 'Qualified native access' if (profile or {}).get('readiness') == 'native' else 'Qualified local evidence'
        return {'selected': profile, 'ready': True if profile else None,
                'requested_max_threads': settings.get('requested_max_threads'),
                'reason': reason if profile else 'Native defaults, readiness unknown'}
    except Unavailable as error:
        return {'ready': False, 'reason': str(error)}


def arguments(profile):
    if not profile:
        return []
    return ['--strict-config', '-c', 'model_provider=' + json.dumps(profile['provider']),
            '-m', profile['model'], '-c', 'model_reasoning_effort=' + json.dumps(profile['reasoning_effort'])]

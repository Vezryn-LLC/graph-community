# Native inference profiles

An installation with no inference configuration or prior selection uses the
ordinary Codex command and its existing native defaults. No hosted account or
external approval product is required by Graph. Pin a supported native
subscription with automatic checks below, or supply observations for a local,
self-hosted or monitored provider. Selection is explicit. Neither route
signs you in or generates a model response to check readiness.

## Configure and inspect

Keep private files outside source. Use the same configuration, state, native
home and launcher for controls and the watcher. Linux binds an explicit
absolute `CODEX_HOME` at install time. Drain before reinstalling a unit that
lacks this binding. macOS retains its paired private directory requirements.
Start the manual Windows runner from the same configured environment. See
[platform instructions](../PLATFORMS.md) and [profile controls](../QUICKSTART.md).

Place `inference.toml` beside the chosen `repos.toml`. Use private directories
(mode 0700 on Unix) and regular single-link private files (0600) for settings,
native config, maintained catalogs and observations. Keep secrets out of Graph
configuration. Check the selected client's strict configuration, model and effort
options before use. Replace fictional model names and capabilities in the
examples with values from your installation.

## Native subscription without a monitor

The opt-in adapter uses the installed Codex client on Linux and macOS.
This route needs its built-in `openai` provider, an existing ChatGPT login,
a visible model with a supported reasoning effort, and working native
`login status`, `debug models` and stdio app-server access. The client needs
to refresh its provider catalog and support the account capacity read. A
client without these interfaces stays unavailable. On Windows use the
monitored route. Automated checks use a Linux client fixture. Real account,
client and macOS behavior require host verification.

1. Choose the same private native home and executable for controls and the
   watcher. The default home is `~/.codex`. Confirm the subscription login
   with your own client. Set `forced_login_method = "chatgpt"` in its
   `config.toml`, preserving existing approvals and sandbox settings. If set,
   `model_provider`, `model` and `model_reasoning_effort` must match the
   intended selection. Resolve conflicting API credentials, endpoint
   overrides, named profile selection, custom catalogs or project config
   before opting in. Do not change login methods to work around an outage.
2. While drained, add this profile to `inference.toml`.

```toml
version = 1

[profiles.personal]
readiness = "native"
provider = "openai"
model = "example-model"
reasoning_effort = "high"
```

3. Inspect, select and check the private profile.

```sh
graph inference list --json
graph inference use personal --json
graph inference status --json
```

Listing is offline. A native row cannot claim ready from local files alone.
Before the first service read the cache or revision may be unavailable.
Selection runs the client first, even with a missing or expired cache.
Confirm the selected model, effort and positive context window. If you also
require an independent authority, configure it **before** selection. After
the first catalog refresh, use the listed revision to supply that independent
observation as described below. Repeat selection only once it is available.

**Network and privacy** — native `use` and `adopt`, selected `inference status`,
host `queue --dispatch-only` when dispatch could proceed, watcher admission and
the final prelaunch check use the same client to check access. These checks
can contact the subscription service and refresh client-owned files.
Graph reads login status, catalog and capacity replies in memory. It never
opens the login store or publishes account replies. Plain `status`, ordinary
`queue`, `doctor`, `inference list` and idle watcher scans do not probe the
provider. Ordinary queue discovery still uses GitHub.

At each check the client can renew `models_cache.json` inside its private
home. This single native cache may be owner-written and group/world-readable
on Unix. It must be a regular single-link file. The selected model must agree
in the client output and a provider cache fetched within 300 seconds. Graph
also asks the client for current account rate limits. A stale cache, bundled
catalog alone, service error, unavailable primary limit or exhausted primary
or secondary capacity holds the route. No separate provider receipt is
needed. The watcher checks again when work is available. Restore the same
client, settings, access and capacity, then verify with `graph inference
status`. Never erase pending records. This tests readiness at a moment in
time. The native host still enforces access, approvals and actual execution.

## Monitored and self-hosted profiles

Omit `readiness` for the existing operator-observation route. Graph reads
local evidence only for this route.

1. Configure the provider and access in the user's existing Codex installation.
   Confirm that its native exec supports strict configuration, model and
   reasoning options. Use the current home (`CODEX_HOME` or `~/.codex`).
   A self-hosted provider must have its own entry, for example
   `[model_providers.workstation]` in native `config.toml`. Configure the
   server, native API compatibility and access there. No hosted login is
   required for a self-hosted service that does not need one. Keep any
   required protected-operation integration enforced by the native host.
   Avoid competing default named profiles.
2. Supply a real native model catalog. Use the native configuration's absolute
   `model_catalog_json` path for an explicitly maintained catalog, or let the
   native client maintain `models_cache.json` with an offset-aware ISO
   `fetched_at` from the past five minutes. Check the visible model,
   supported effort and context window for the intended provider. A static
   catalog alone cannot establish availability.
3. Add the monitored profile to `inference.toml`. Use non-sensitive identifiers.

```toml
version = 1
# Only when an independent protected-operation authority is required
# authority = "external"

[profiles.local]
provider = "workstation"
model = "family/model"
reasoning_effort = "medium"
```

```sh
graph inference list --json
graph inference status --json
```

Listing includes a revision for every locally resolvable profile, even before
provider evidence exists. Status checks the selected route in the calling
environment. Native defaults have unknown readiness. A failed check returns
exit 1. Neither command verifies that an installed service is running.

## Supply observations

For monitored providers use the operator's trusted existing monitor. For example, obtain the served
model list from the selected server's model discovery interface and the
supported reasoning levels and context from its current capabilities. Verify
access with the same native identity the service will use. Capture the listed
revision **before** the observation. If the provider cannot demonstrate a
capability, leave the route unavailable. Do not convert a bundled catalog,
login marker, cached success or generic health flag into readiness.

Publish a private `provider-REVISION.json` under the selected Graph state
directory from that observation. Replace `REVISION` with the 64-character
digest and use the observation's original UTC Unix time in whole seconds.
The following shape deliberately uses an expired timestamp.

```json
{
  "version": 1, "observed_at": 0, "revision": "REVISION",
  "provider": "workstation", "status": "available",
  "models": [{
    "slug": "family/model", "visibility": "list", "context_window": 4096,
    "supported_reasoning_levels": [{"effort": "medium"}]
  }]
}
```

For **either route** with `authority` set, its independent integration must publish
`authority-REVISION.json` from a fresh successful check of its availability.

```json
{
  "version": 1, "observed_at": 0, "revision": "REVISION",
  "authority": "external", "status": "available"
}
```

For either producer this example atomically publishes an already normalized,
non-secret observation. Run from the trusted source root with `STATE` set to
the existing private state directory and `OBSERVATION` to the monitor's private
file. Keep provider and authority writers independent. On observed failure,
publish the corresponding status `unavailable` immediately or withdraw the
receipt. Never refresh the timestamp without a new observation.

```sh
python3 -B - "$STATE" "$OBSERVATION" <<'PY'
from pathlib import Path
import re, sys
import recovery

row = recovery.read(Path(sys.argv[2]))
revision = row["revision"]
if not re.fullmatch("[0-9a-f]{64}", revision):
    raise ValueError("Invalid revision")
kind, = (key for key in ("provider", "authority") if key in row)
recovery.publish(Path(sys.argv[1]) / f"{kind}-{revision}.json", row)
PY
```

Graph trusts the local operator and these writers. It checks owner-private
evidence, matching identity, age from zero to 300 seconds and exact catalog
agreement for the selected visible model, effort and positive window. This
does not prove service availability between observations, authenticate the
writers against a malicious local user, or authorize any operation. A required
external authority must still authorize each protected action independently.
Missing, failed or denied integration grants nothing. Graph supplies no broker
or fallback and does not change configured approvals, sandbox or credentials.

## Preserve worker capacity when changing providers

Keep one execution policy across providers. Graph uses your native
`CODEX_HOME/config.toml` and never regenerates it or adds worker-count
arguments. Omit the limit for ordinary native defaults. If the installed
client supports it, a user-selected example is

```toml
[agents]
max_concurrent_threads_per_session = 4
```

For clients using the older spelling use `max_threads` instead. Specify only
one positive integer. If another installation generates native settings from
a separate `execution.toml`, preserve its requested value in this native
table on every regeneration. Graph Community reads the resulting native
file directly. Verify what the watcher actually inherits, including service
environment settings. Never migrate an active session.

1. Drain and reconcile. Select the original profile with `graph inference
   use NAME` and check `graph inference status --json`. For a selected
   route, `requested_max_threads` reports the configured upper bound or
   null for native defaults. No pin means Graph does not inspect that value.
2. Regenerate only the provider inputs in the appropriate private home.
   Preserve agent settings, feature flags, hooks, sandbox, approvals,
   external authority, library and recovery state. Obtain fresh observations
   where required. Select the new profile and compare the reported request.
   Repeat in reverse to return to the original route.
3. A changed execution-policy digest or thread request blocks the switch.
   To deliberately change policy, first reselect the current provider while
   drained with the new settings. Older v2 pins keep their original shape.
   If Graph cannot resolve the exact previous pin offline on a first switch,
   restore and explicitly reselect it first to record the policy baseline.

A native settings edit during a slow readiness check stops that selection
or launch. An endpoint never selects a serial policy. The requested thread
limit is neither a worker guarantee nor a live count. The host may reserve
capacity for the coordinator or enforce additional limits. Report actual
constraints with their observed reason. Exhausted observed capacity holds
admission, preserving the request and all existing custody.

## Select and recover

For the monitored example, verify ownership and drain the watcher before
running the following commands.

```sh
graph inference use local
graph inference status
```

Selection requires fresh evidence. This command writes the pin under the
watcher lock alongside recovery records. It refuses a change with pending
work, holds or unresolved checks. A configured authority remains required
across selections. Keep the entire private state and configuration together.
A detected prior v1 selection stops the watcher before v2 publication.
Do not use ordinary selection to change an installation with outstanding
work. Never reset records or transfer an active claim to change providers.

## Adopt a drained native v1 installation on Linux

This procedure is for an explicit native subscription that must keep its
existing provider, account, native home, model, reasoning effort, execution
policy and capacity. It supports quarantined issue history, pending
retirement handoffs and pending source checks. It cannot change providers,
infer an identity from a profile name or repair missing ownership evidence.
Other prior formats need reconciliation with their compatible reader.

1. **Drain on the original host.** Use the original controls to stop new
   assignments. Prove watcher, coordinator and worker exit. Reconcile the
   exact last native session, journal and process receipts, every claim,
   source and remote effect. Resolve pending admissions, global holds,
   unresolved ownership, recovery checks and partially completed
   non-start scans with the prior reader. Keep unresolved issue history
   quarantined. Do not infer exit from a label or elapsed time.
2. **Preserve a private copy before changing anything.** The operator keeps
   the original runtime and entire state, configuration and native home,
   including the prior `config.toml`, `coordinator.jsonl`, launch and
   worker receipts, activation, wake files, library overrides, source-local
   journals and all affected worktrees. Protect private files and preserve
   originals in place where a journal checkpoint depends on file identity.
   Retain the previous launcher and controls. A later start replaces the
   watcher receipt and the next launch replaces the coordinator log.
3. **Prepare the target while stopped.** Use the [verified Git checkout](../QUICKSTART.md#prepare-for-native-work)
   and the same private state and absolute native home. In the configuration
   directory retain any original `execution.toml`. Configure the native
   profile shown above with the exact previous name, provider, model and
   effort. Retain every required external authority and obtain its fresh
   observation for the new revision. Match the prior effective worker
   limit in the private native `[agents]` table, including a limit formerly
   applied by the launcher. Leave defaults absent if previously unspecified.
   Retain all prior configuration and trust entries. Before restart, review
   the changed `PreToolUse` and `PostToolUse` matchers in `.codex/hooks.json`
   and their handler in `.codex/hooks/lifecycle.py`. Prior approvals may no
   longer apply. Only the operator can approve the reviewed definitions for
   this checkout through the native client. Graph writes no trust or approval
   settings. Verify the same account, [hook delivery](../PLATFORMS.md)
   and authority independently.
4. **Declare a new work area only if needed.** If the approved native
   policy already grants access to a separate working directory, leave
   those grants unchanged. For an existing `workspace-write` policy, an
   authorized operator can instead prepare one new empty, owner-only
   directory (0700) outside both runtimes, home controls, profile, native
   home, backups and scratch. Use its canonical absolute path without
   symlinks. Verify persistence independently. The check uses Linux
   `findmnt` and accepts local ext4, Btrfs, XFS, ZFS or F2FS storage. In
   the native configuration append that one path to
   `sandbox_workspace_write.writable_roots`, retaining every previous grant
   in order. Keep sandbox type, approval policy, network settings and
   credentials unchanged. Graph creates no directory or grant for you.
   Supply the same path to the coordinator through approved local guidance
   for both task checkouts and their common Git stores.
5. **Verify any name-only returns.** A prior native tool may have returned
   worker names without IDs. First verify every scope from the original
   admission against its actual claims, source and remote results. Check
   native receiver records independently. Preserve any uncertain ownership
   with the prior reader. Where all returns lack worker IDs, use
   `--previous-journal` with the original private
   `.graph/subagent-events.jsonl` under the old watcher launch root.
   The reader checks the exact session, matching host exit, recorded
   dispositions and complete journal. Each distinct worker start must
   have its own subsequent stop. Conflicting references, partial history
   or unmatched lifetimes block adoption. The prior ambiguous attribution
   remains unknown. Do not reconstruct missing records, rerun an admission
   to get a clean history or move this journal into the new runtime.
6. **Adopt once from the host.** Use the selected environment and launcher,
   substituting the actual previous profile name and the absolute path to
   the preserved private native configuration. Keep the watcher stopped.
   This example includes both optional checks. Omit the work-root option
   if there is no new grant and the journal option if there are no ambiguous
   name-only returns. Stop on any failure.

```sh
graph inference list --json
graph inference adopt "$PROFILE" --previous-config "$SAVED_NATIVE_CONFIG" \
  --work-root "$TASK_DIRECTORY" \
  --previous-journal "$OLD_ROOT/.graph/subagent-events.jsonl" --json
graph inference status --json
graph status --details
```

Keep details private. The adoption command takes the watcher lock, verifies
the old request, active route, native home and configuration digests, exact
host lifetimes and prior session, and checks current native readiness.
It verifies the context window with the provider even when the previous
subscription recorded no window. It publishes the pin and recovery state
together in `run-disposition.json`. No repository is bound by this command.
The `prior_installation` entry retains the earlier selection and source
evidence through the first new run. The original records remain necessary.

If interrupted, read the private state again before retrying. An unchanged
v1 file allows another verified attempt. If v2 is already present, verify
the selected settings and retained evidence and continue from that state.
A second adoption refuses to replace it. Stop on any conflicting, unreadable
or incomplete evidence. Before the first v2 write, a drained operator can
return to the original unchanged installation and matching settings. After
the write, use only a compatible reader with the **latest complete state**.
Never restore a stale backup over subsequent effects or force a downgrade.

Check each [repository binding](../QUICKSTART.md#verify-an-enrollment-or-upgrade-an-older-profile)
independently. Source reconsideration proceeds in batches of up to 32 parents.
An incomplete repository index stays pending while other verified indexes
can progress. A wake only requests inspection. All original claims, holds
and dependencies still require current evidence before action. Check the
first real host admission, trusted hooks, actual worker capacity, preserved
exclusions and independent issue results before relying on the upgrade.

## Admission and recovery

Start the watcher normally. Each admission records the provider, model, effort,
window, authority and hashed native identity. The revision includes the native
configuration bytes and launcher path, size and modification time. It does not
identify a credential or attest the binary. Graph rechecks the selection after
launch prerequisites and before replacing the log. It sets only strict config,
provider, model and effort in addition to the ordinary arguments. Workers must
inherit that selection. The native host enforces access and approval policy.

On an outage, check `graph inference status`, `graph inference list`,
`graph queue --dispatch-only` and the private `graph status --details`.
Restore the same provider, configuration and fresh observations. Removing
configuration cannot undo a pin. An intentional change needs a drained explicit
selection and matching observations. A failed check before process creation
allows a later admission. A started or uncertain launch still requires normal
[recovery](../QUICKSTART.md). Restored availability never proves worker exit
or permits replay of uncertain effects.

Inside a currently admitted Linux coordinator on the selected native route,
`graph queue --dispatch-only` is a read-only check. It matches the inherited
admission and native session to the private log, pending record, held locks,
watcher receipt, checkout, payload, guidance, pin and execution settings.
It checks any required authority observation and rereads stop and hold state.
The host already verified process identity, access and capacity before launch.
This view needs neither host PID visibility nor another client login probe.
Only this view recognizes empty, read-only Linux sandbox mounts at the
runtime root named `.agents` or `.aws`. Host, archive and package checks
still reject both. Missing or conflicting evidence
holds the coordinator. A `pending` result identifies existing custody only.
It never authorizes a new launch, a protected operation or an individual claim.
Other callers must still use host diagnostics. Drain existing work on stop.

A selected native route needs a clean Git checkout before a new admission.
An exact client Git-context refusal with exit 1, verified process absence
and unchanged journal checkpoint produces a `native_pre_session_refusal`
hold. Preserve the pending record, private log and journal. An ambiguous
or missing session remains unverified. In either case the operator must
compare the actual admission, process receipts, tools, claims, GitHub and
source effects, verify the correct checkout and reconcile the retained
session with a compatible reader before resuming. No automatic replay,
trust bypass or checkpoint reset is available.

# Graph Community v0.2.0 quickstart
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

For a first look, verify the package and run the local greeting below.
No sign-in, enrollment, service or model call is needed. For a real PR,
continue to [native setup](#prepare-for-native-work).
**Upgrading an existing profile?** Start with
[preserving work](#preserve-work-across-upgrades) before running a new watcher.

## Prerequisites

Python 3.11+ and Git are required. No pip packages or bundled executables are
needed. Linux `bin/graph` additionally uses Bash, GNU readlink, systemd user
services and `/usr/bin/python3` (which must be 3.11+). Foreground Python does not
need systemd. Mac needs an arm64 native session and the user's GUI launchd domain.
Windows needs native Windows 11 x64 Python, `git.exe`, `gh.exe`, `codex.exe` on
absolute PATH entries; batch shims and WSL are not native Windows qualification.

Actual work additionally needs an authenticated GitHub CLI and a native Codex
client/account with worker delegation and trusted lifecycle hooks. Setup and
sign-in are interactive user actions. Verify the exact client version, trusted
hook loading and native event delivery before unattended work. Nothing below
signs in, authorizes a tool or grants access.

On Linux/macOS, put the native Codex executable on PATH. Recognized npm
installations resolve directly to their native payload so Node cannot discard
the inherited watcher lock. Unknown script wrappers or missing/nonexecutable
native payloads are rejected; Graph does not fall back to an unqualified wrapper.

## Acquire source and make a fresh runtime copy

Check the [public releases](https://github.com/Vezryn-LLC/graph-community/releases)
for **v0.2.0**. Confirm the publisher, tag, full commit and asset digests from
a source you trust before executing downloaded code. An archive and checksum
list obtained together can both be replaced. Neither a matching hash nor a
version string authenticates the publisher.

Download the three named release assets to a **new empty directory**.
Use `graph-community-v0.2.0.tar`, `MANIFEST.json` and `SHA256SUMS`.
GitHub's generated source archives have a different layout. If the release
or any asset is missing, stop. For offline candidate testing, use the
[local build procedure](RELEASE-NOTES-v0.2.0.md#verify-the-assets-or-build-an-offline-candidate)
from a reviewed checkout. For older releases follow their own tagged guides.

From that directory on Linux or macOS, run each step separately. Stop on any
error or difference. Compute both SHA-256 hashes and compare them with the
downloaded list. The manifest in the tar must match the separate file byte
for byte. Use `sha256sum` if `shasum -a 256` is unavailable on Linux.

```sh
shasum -a 256 graph-community-v0.2.0.tar MANIFEST.json > measured
diff measured SHA256SUMS
mkdir preview
(umask 022 && tar -xf graph-community-v0.2.0.tar -C preview)
cmp MANIFEST.json preview/MANIFEST.json
cd preview
```

On native Windows PowerShell, compare the two displayed hashes to the entries
for the same names in `SHA256SUMS` before extracting. Require exactly those
two entries. Stop on any mismatch or error.

```powershell
Get-FileHash -Algorithm SHA256 graph-community-v0.2.0.tar, MANIFEST.json
Get-Content SHA256SUMS
New-Item -ItemType Directory preview -ErrorAction Stop
tar.exe -xf graph-community-v0.2.0.tar -C preview
if ($LASTEXITCODE -ne 0) { throw 'Extraction failed' }
if ((Get-FileHash MANIFEST.json).Hash -ne (Get-FileHash preview/MANIFEST.json).Hash) { throw 'Manifest mismatch' }
Set-Location preview
```

## Local check, without accounts or services

In `preview` (or a clean reviewed source checkout) run the following.
Use a standard Python interpreter with assertions enabled. On Windows
PowerShell set `$Python = (Get-Command python.exe).Source` and substitute
`& $Python` for `python3`.

```sh
python3 -B ci/check.py
python3 -B graph_update.py version
python3 -B watcher.py doctor
python3 -B examples/first-issue/greet.py Ada
```

Expect `"local_check": "PASS"`, source version `0.2.0`, manifest verification
`verified` and `Hello, Ada!`. Compare the printed manifest digest to the
downloaded one. For an extracted tar, the installed identity is the manifest
digest and **Native Git context** is **missing**. This is the stopping point
for an archive-only trial. The [first-issue exercise](examples/first-issue/README.md)
shows how to test and change the greeting in a separate copy.
For a real issue, continue to [prepare for native work](#prepare-for-native-work).

The package check validates allowlisted files, hashes and POSIX modes,
compiles and imports Python, runs tests and checks local process and lock
behavior in temporary state. Git history is checked only in a checkout.
Windows lacks equivalent POSIX mode evidence. See [platform limits](PLATFORMS.md).

`watcher.py doctor` is a read-only, accounts-free local preflight (`--json` for
structured facts). It discovers tools without running them, checks native Codex
launcher resolution, safely counts configured repositories without listing them,
and reports effective guidance availability and existing platform limits. Unsafe,
unreadable or invalid config is reported as unknown; absent config is left absent.
It creates no state and makes no network, authentication, service or worker call.
It reports diagnostics and exits normally even when prerequisites are missing;
neither its exit status nor tool presence proves authentication, trusted hooks,
permissions or native-host qualification. `watch --once` below is real dispatch.

The platform entrypoints forward the same read-only diagnostics and preserve the
watcher's stdout and exit status. Use these commands from the verified checkout:

| Platform | Local facts | Effective library provenance | Current GitHub candidates |
| --- | --- | --- | --- |
| Linux | `bin/graph doctor --json` | `bin/graph library --explain` | `bin/graph queue --json` |
| macOS | `python3 -B graph_macos.py doctor --json` | `python3 -B graph_macos.py library --explain` | `python3 -B graph_macos.py queue --json` |
| Windows PowerShell | `& $Python -B .\graph_windows.py doctor --json` | `& $Python -B .\graph_windows.py library --explain` | `& $Python -B .\graph_windows.py queue --json` |

Omit `--json` or `--explain` for the existing human-readable output. These
commands need no service installation or service-manager probe. Only `queue`
reads GitHub; it requires the account access described below. The macOS and
Windows runners retain their experimental native-platform qualification limits;
platform-isolated routing tests do not establish native service qualification.

## Look at current candidates without dispatch

After enrolling repositories, use `python3 -B watcher.py queue` (or `queue --json`)
to read their current open `status:ready` metadata through your authenticated
GitHub CLI, using the platform entrypoints above or the watcher directly. This command makes no
state changes and launches no coordinator, worker, model call or service. It
checks the enrolled name and both repository IDs through `gh api` before reading
issue numbers, update timestamps and labels. Ordinary queue reads omit issue
bodies and comments.

`READY_LABEL_CANDIDATE` is not Graph-validated eligibility: ownership,
dependencies, blocked comments and recovery/source gates may exclude it. Conflicting
lifecycle labels remain visible. Each repository reports its read timestamp and
source age; a failed read or the 1000-issue cap makes the snapshot incomplete and
returns exit code 1. An empty successful read means no ready-label candidates in
that repository; a failed read does not mean an empty queue. JSON schema version 1
includes `generated_at`, `complete`, configuration status and per-repository
status, observation time, age and candidates. This source adds an `identity`
field per repository. Only `verified` allows discovery. A failed identity check
leaves the candidate count unknown, returns 1, and includes a diagnostic for the
affected repository. Other verified repositories remain visible.
Raw errors, local paths and credentials
are withheld. Invalid or duplicate enrollment is reported without reading GitHub.

In v0.2.0, `python3 -B watcher.py queue --explain` (add `--json` for structured
output) optionally reads bounded issue bodies/comments, native dependencies and
closing PRs. Each candidate has
an observed time, `candidate`, `blocked` or `unknown`, finite reason codes and
only enrolled-repository issue/PR links. Conflicting lifecycle labels and verified
open dependencies/closing PRs are observed blockers. A historical claim, closed
dependency without verified acceptance, incomplete comments, denied/rate-limited
reads, changed metadata or unavailable API fields leave uncertainty explicit.
`candidate` means no blocker was observed within these bounds, never eligibility.

Explanation reads stop at 20 candidates and 20 related issue/PR reads across the
whole command, with no pagination (20 comments/dependencies/closing PRs and 100
labels per candidate). Unread candidates are `unknown`; incomplete explanations
return exit code 1. Failed repositories remain visible with unknown candidate
counts. This is a
read-only snapshot, not an authoritative live claim, launch guarantee, permission
grant or product correctness check. The coordinator independently verifies custody,
dependencies, worker source and authority; reverse links and runtime gates are
outside this bounded diagnostic. Use `repo check` for repository access preflight.

`queue` looks at current GitHub metadata; `status` describes prior local runs;
`watch --once` can dispatch real work. Accounts-free verification remains
`ci/check.py` with fake GitHub responses.

For local terminal/script monitors, use `python3 -B watcher.py status --json`
(or `bin/graph status --json`). Schema version 1 reports diagnostic availability
and freshness, the last known coordinator exit code, and explicit unknowns. It
reads only the local run-disposition receipt, without GitHub or runtime probes.
Scoped observations are fresh for 300 seconds from `last_checked`; stale,
future-dated or malformed values cannot supply current counts. `scoped_blocked_count`
counts only fresh blocked diagnostic records, never the repository backlog.
Queue candidate/blocked totals remain `null` because these receipts are not a
complete queue snapshot. Last-run receipts lack completion timestamps, so their
freshness stays unknown; exit code 0 does not prove delivery. Source identity is
unavailable here (use `graph version --json`), and worker liveness, native hooks
and remote delivery stay unknown. Missing/invalid receipts produce JSON with
missing/unavailable diagnostics, without raw errors or private paths. Plain
`status` and `status --details` keep their existing output; format flags are
mutually exclusive.

## Inspect local activity

Run these read-only commands from the same profile as the watcher. No login,
network connection or extra service is needed. Keep the output private because
it can include repository names, issue numbers and local times.

```sh
bin/graph report
python3 -B watcher.py report --issue example/project#1 --json
```

Use `report` after a run to trace an admission. Compare with `status --issue`
for the latest cached hold, then inspect the claim, current PR and evidence
before acting. For example, a coordinator can exit successfully after publishing
a staged PR. Later, a merge can be visible while acceptance remains unknown.
The report never promotes either event to a verified outcome or releases work.

The JSON contract has `schema_version: 1`. A missing or unused local history
can return an empty list. An unreadable recovery record returns
`status: unavailable` and exit 1. Existing v1/v2 state needs no reporting
migration. The first new admission adds the observation fields to v2.
Older runs are never reconstructed. There is no background refresh.

- `attempts` lists up to 32 recent admissions in recording order, plus any
  pending one. Older observations rotate sooner if recovery needs space.
  Times are Unix seconds. `admitted_at` records the durable launch decision,
  `observed_at` the reconciliation time. A pending or older record can have
  unknown times. Neither measures worker duration or billable usage.
- `outcome` distinguishes `pending`, `not_started` (proven pre-launch
  failure), `interrupted` (exit unknown) and `exited`. `exit_status` belongs
  to the coordinator. `workers` contains journal observations for tool
  `attempts` and `returns` and separate lifecycle `starts` and `stops`.
  Missing evidence is null. Counts describe the whole admission even with
  an issue filter. A return does not identify a worker.
- `issues` contains the first 32 admitted references with the observed
  `disposition`, declared `delivery`, `closure` reason and `merged_prs`
  count from complete closing links. A staged reference may have no closing
  link. `omitted` counts overflow per admission. `omitted_scopes` totals
  overflow before filtering. Missing matches do not establish inactivity.
- `acceptance: recorded` identifies an explicit claim-linked coordinator
  decision under [the lifecycle convention](policies/ISSUE_LIFECYCLE.md).
  Partial evidence stays `unknown`. This cannot attribute the result to a
  particular worker. `product_correctness` remains `not_judged`.

## Prepare for native work

The watcher starts Codex in the **runtime root**. A native client can reject
an archive directory before it creates a session, even after a successful
account check. Use a separate, full Git checkout of the confirmed public tag.
Do not initialize a new history in the archive or bypass client trust checks.

After publication, start in the asset directory (one level above
`preview`). Check the revisions and empty status output against the release
before running any code. On Windows use the PowerShell hash comparison above
with `runtime` in place of `preview` for the `cmp` step. On Linux and
macOS, the subshell sets permissions for this public checkout only. A
restrictive umask can otherwise cause a mode mismatch. In PowerShell run
the `git clone` command alone without the parentheses and umask prefix.

```sh
(umask 022 && git clone --config core.autocrlf=false --branch v0.2.0 --single-branch https://github.com/Vezryn-LLC/graph-community.git runtime)
git -C runtime rev-parse 'refs/tags/v0.2.0^{commit}'
git -C runtime rev-parse HEAD
git -C runtime status --porcelain
cmp MANIFEST.json runtime/MANIFEST.json
cd runtime
python3 -B ci/check.py
python3 -B graph_update.py version --json
```

Stop if either revision differs from the independently confirmed full
release commit, the status lists changes, the manifest differs or the
package check fails. Matching manifests and passing checks in both directories
establish the same payload. Require `native_git_context: clean`,
`source.manifest_state: verified` and `installed` equal to that commit.
Check project trust and review `.codex/hooks.json` and the hook code using
the intended native client. Verify actual lifecycle delivery on the host.
A clean checkout alone cannot establish hook trust or worker capacity.

### Separate runtime, work and private state

For a new Linux trial, for example, choose a durable private directory
outside the runtime. These commands create fresh siblings of `runtime`.
Use a new profile only for new work. Keep the variables set for all controls.

```sh
mkdir -m 700 ../work ../profile
export VEZRYN_GRAPH_CONFIG="$(cd ../profile && pwd)/repos.toml"
export VEZRYN_GRAPH_STATE="$(cd ../profile && pwd)/state"
export VEZRYN_GRAPH_LIBRARY="$(cd ../profile && pwd)/library"
(cd ../work && pwd)
```

Give the coordinator the printed absolute work path in your approved local
instructions. Use that directory for issue clones, branches and worktrees,
including their common Git stores. Confirm both coordinator and worker
sandboxes already permit those writes. Creating a directory does not grant
access. If the authorized work area is inaccessible, resolve the host setup
before dispatch. Keep the runtime byte-for-byte unchanged, including its file
modes. Even an extra directory, cache, journal or editor file can invalidate it.

Protect the [profile and native home](PLATFORMS.md). Keep configuration,
enrollment, override files, tool credentials, journals, logs and recovery
records private and outside the runtime and issue repos. Share only redacted
evidence. Use `status --issue` and [report](#inspect-local-activity) from the
same profile for local observations. Use GitHub to check the actual issue and PR.

## Optional native inference selection

To pin a user-owned provider, including a self-hosted service, follow
[native inference profiles](docs/INFERENCE.md) before starting the watcher.
Use `python3 -B watcher.py inference list` for offline inspection. With explicit
`readiness = "native"`, selection, `graph inference status`, host checks
and watcher admissions use the installed client to check subscription access
and renew its catalog without a separate monitor. These checks may contact
the provider. Monitored profiles use local observations. Installations without
a selection or inference configuration keep the native defaults.

## One real issue, only after native-host/account authorization

For a concrete task, commit the unchanged [greeting fixture](examples/first-issue/README.md)
to a disposable private repository you control. Use its [issue text](examples/first-issue/ISSUE.md)
for the requested change. The PR should preserve the default greeting, support
`--uppercase` and pass both tests with `python3 -B -m unittest -v test_greet`.
Use the [pinned runtime and separate work area](#prepare-for-native-work).
Keep production data out of the trial. Reuse an appropriate qualification
repository if one exists. Read
[AGENTS.md](AGENTS.md) and the [default library](docs/LIBRARY.md) first.
Replace `example/project` with your repository and create only missing
lifecycle labels. These commands write to GitHub.

```sh
gh label create 'status:ready' --repo example/project --color 238636 --description 'Eligible for Graph selection'
gh label create 'status:in-progress' --repo example/project --color 0969DA --description 'Claimed by a worker'
gh label create 'status:awaiting-merge' --repo example/project --color 8250DF --description 'Implementation awaits PR disposition'
gh label create 'status:blocked' --repo example/project --color D93F0B --description 'Unmet dependency or authority gate'
```

Before dispatch, explicitly check repository access and all four lifecycle labels:

```sh
python3 -B watcher.py repo check example/project
python3 -B watcher.py repo check example/project --json
python3 -B watcher.py repo check --json  # enrolled repositories only
```

This is an authenticated network read through `gh`, separate from accounts-free
`doctor`. An explicit target need not be enrolled and the check never enrolls it.
Metadata, label and repository-condition reads report separately: an available
metadata read is never the same as issue-work suitability, and missing labels
differ from unknown labels after access denial, rate limiting, unavailable reads
or the 1000-label read cap. An archived, disabled or issues-disabled repository
reports that condition and a practical next step even when all four labels are
present. GitHub can hide inaccessible repositories behind 404; that result cannot
distinguish absence from denied access. Exit status is 1 for read failures,
missing labels or a repository that cannot host ordinary issue work, 0 for
configured readable targets (or no enrolled targets).
Only permission booleans actually returned by GitHub are shown; omitted rights
remain unknown. Read success does not grant write/merge authority or establish
issue eligibility. Check `gh auth status` and repository access privately after
read failures, and deliberately use the manual label commands above for missing
labels. The check never changes labels, enrollment, services or models.

Mark the greeting issue `status:ready` only after checking for competing
owners, earlier PRs and unresolved dependencies. Use a private test repository
with no other eligible issues.

Linux foreground trial (substitute the authorized owner/repository):

```sh
python3 -B watcher.py repo add example/project
python3 -B watcher.py repo list
python3 -B watcher.py queue --json
python3 -B watcher.py library
```

Confirm that only the intended repository is enrolled, the queue reports
`verified` identity and the greeting issue is the only candidate. Check the
effective instructions and approved paths. Enrollment persists locally.

**Live dispatch** can launch a coordinator, delegate work and write to GitHub.
Run once only when ready.

```sh
python3 -B watcher.py watch --once
```

Inspect the claim, PR diff, test results and final GitHub issue state. Use
[local activity](#inspect-local-activity) to investigate missing results.
A process exit alone cannot prove delivery. Preserve the original attempt
and check for surviving owners before retrying.

Concurrent `repo add`, `repo bind` and `repo revoke` edits fail with a retry message instead of
overwriting another edit. Retry the failed command after the other editor finishes;
only a successful command confirms the change. A private config-side `.lock` file
is retained for coordination; `repo list` remains read-only. Revocation changes
discovery and does not terminate a surviving worker.

### Verify an enrollment or upgrade an older profile

Graph Community v0.2.0 verifies repository identities. Older profiles may contain
names alone. Stop and drain older watchers before changing versions.
Back up the private profile, including recovery records and configuration. Avoid
concurrent edits from older clients. Use the same profile for every command.

* **New** — `repo add` contacts GitHub and saves the canonical name, owner,
  node ID, numeric ID, UTC binding time and origin in a private TOML table.
  `repo list` prints the configured names, including held ones, without a network
  read. `repo check` inspects access and labels. Use `queue` for live identity.
* **Unbound** — legacy names can coexist with bound entries in the
  `repositories` array. Review the current owner and repository independently.
  A legacy name has no evidence of its previous occupant. Once confirmed, run
  `python3 -B watcher.py repo bind example/project`, then check `queue --json`
  for `verified`. Listing or adding a legacy name never binds it implicitly.
* **Renamed** — if GitHub redirects the old name and both IDs still match,
  verify the move and its authorization, drain the watcher, reconcile outstanding
  assignments, then run `repo bind` with the **old** name. The command refuses
  to move a binding with unresolved custody. Preserve the original records.
* **Rebound** — a different ID requires ownership investigation. Neither
  `add` nor `bind` replaces the original. Only after resolving outstanding work
  and confirming new authority, use `repo revoke example/project` and deliberately
  enroll the new repository. Never use revocation to hide a pending handoff.
* **Unavailable** — restore authenticated read access or retry after the outage.
  No changes to the binding are necessary. The watcher rechecks identities before
  launch and the coordinator must verify again before a claim.

Names-only readers reject files containing tables. Do not strip IDs or restore
a stale profile over newer work. Keep the newer profile intact and use an isolated
backup only for offline diagnosis until work and recovery records are reconciled.
This enrollment transition does not migrate runtime records.

Native Mac/Windows runner commands, recovery gates and path defaults are in
PLATFORMS.md. Record real trusted SessionStart/SubagentStart/SubagentStop delivery,
actual worker edits/validation/PR, stop/drain and safe restart without a duplicate
claim. A simulated event or local Git commit cannot substitute for these facts.

## Optional Linux service and removal

Use only after the foreground/host checks on a disposable installation:

```sh
bin/graph install       # writes unit/link; does not start or enable
bin/graph start
bin/graph status
bin/graph status --details
bin/graph stop          # drain; never kill workers to speed up removal
# Wait for verified idle and reconcile surviving workers, then:
bin/graph uninstall
```

The unit is `graph-community.service` and CLI link is `~/.local/bin/graph`.
Linux install records the resolved absolute `VEZRYN_GRAPH_CONFIG`,
`VEZRYN_GRAPH_STATE` and `VEZRYN_GRAPH_LIBRARY` paths, including their defaults,
and binds an explicitly selected `CODEX_HOME`.
Use the same profile when enrolling repositories and installing, starting,
stopping or uninstalling the service. Retain the [original profile variables](#separate-runtime-work-and-private-state)
for later control.

Mismatched controls fail before writing the other profile's state. To change
profiles, request drain with the installed profile, wait for verified idle, then
install again with the new selection. Old PATH-only units have no verified
profile: controls refuse them rather than guessing. Identify the original
watcher's state path and request its stop marker before reinstalling while idle;
do not substitute the newly selected shell's state path. An owned unit changed on
disk also needs its loaded manager identity reconciled before control.

Foreign/modified installation entries or active/unknown services are refused.
Uninstall removes only owned unit/link, preserving source, enrollment, config,
journals, claims and worktrees. Failed manager reload rolls back owned files;
a failed rollback reload leaves manager state explicitly unverified. Fix manager
access and retry. Do not remove source until all workers and dependent users exit.
Unsupported control characters, undecodable paths, trailing source whitespace or
trailing backslash are rejected. See PLATFORMS.md for native Mac/Windows removal.

## Native macOS arm64 control

After the local check and trusted-client qualification, from the pinned checkout:

```sh
python3 -B graph_macos.py repo add example/project
python3 -B graph_macos.py install
python3 -B graph_macos.py start
python3 -B graph_macos.py status --json
python3 -B graph_macos.py stop
# Wait for verified idle and reconciled ownership:
python3 -B graph_macos.py uninstall
```

Use the same Python, source path and explicit profile environment throughout.
Install captures the environment for the user LaunchAgent; inspect it before
starting. Do not switch profiles beneath an installed runner.

## Native Windows 11 x64 control (qualification only)

The separate native Windows VM trial is bounded evidence, not release approval.
This candidate includes its accepted fixes and native `commandWindows` hook
override. After the local check, and only after trusted native hooks, accounts
and ownership checks have passed in the intended test environment:

```powershell
& $Python -B .\graph_windows.py repo add example/project
& $Python -B .\graph_windows.py install
& $Python -B .\graph_windows.py start
& $Python -B .\graph_windows.py status --json
& $Python -B .\graph_windows.py stop
# Wait for verified idle and reconciled ownership:
& $Python -B .\graph_windows.py uninstall
```

Start manually after login/reboot; no automatic startup is installed. A local
smoke or successful install does not establish trusted hooks or online delivery.

## Preserve work across upgrades

For v0.2.0, read the [inference transition guide](docs/INFERENCE.md)
before changing a prior native selection or starting the new watcher. Preserve
the previous config, approved execution settings, native home and provider
identity. Check [repository bindings](#verify-an-enrollment-or-upgrade-an-older-profile)
separately. Keep each user profile in
its own private state directory, outside the source. Request a graceful stop
and establish worker and host inactivity before changing versions. Preserve
the entire profile, configuration, journals, sources and worktrees. Resolve
any source-local `.graph/subagent-events.jsonl` with its original owner first.
It blocks startup. Identify the exact profile and reconcile its outstanding
claims and checkpoints with the original installation. Preserve this history
in private custody, including its file identity if a checkpoint depends on it.
Never combine journals, overwrite existing evidence or bypass an unresolved
checkpoint by changing profiles.

Before restarting, review the changed worker launch matchers and handler in
the native client for this checkout. Follow the [profile instructions](docs/INFERENCE.md)
and [verify all five hooks](PLATFORMS.md) before unattended use.

The watcher reads v1 and v2 `run-disposition.json` from the same location.
Its next durable save upgrades v1 in place, including pending checks and
extensions. An unreadable file, unsupported version or unverified admission
holds dispatch. Keep the original bytes and verify the native session,
journal, process lifetime, claim, child work, unpublished changes and remote
results. Use a separate progress comment. Leave the claim intact.

- `python3 -B watcher.py status --issue example/project#1` shows only local
  diagnostics for that issue. It does not contact GitHub.
- `python3 -B watcher.py queue --dispatch-only` checks the local stop marker and
  global state. For an explicitly selected native profile, host readiness
  checks can contact the service. Consult the [inference guide](docs/INFERENCE.md)
  for checks inside an admitted coordinator. Draining stops new assignments.
  Pending identifies an existing admission, including the current
  coordinator. Resolve held or unknown state before proceeding.
  Absence of a global hold says nothing about individual
  claims. Full `queue --json` shows ready labels and cached recovery exclusions.
- For rollback keep the **latest** complete state and use a version that
  understands it. Restoring an older snapshot could replay newer work. Earlier
  v1-only readers reject v2. Only for an unused, stopped profile with no
  outstanding history can `python3 -B watcher.py rollback-empty` restore the
  empty v1 layout under lock. A refusal leaves v2 intact. Never edit the
  version field, erase receipts or force a downgrade. Check enrollment and
  other configuration compatibility separately.

## Identify local source

Run `bin/graph version` (or `python3 -B graph_update.py version`) for a readable
source report; add `--json` for schema version 1. The macOS and Windows wrappers
forward the same command. `check-update` reports the same local identity and
continues to report that no reviewed update origin is available.

The report supplies `release_version` from the checked package contract only
when the manifest and payload agree. Otherwise the version is unknown
(`null`). `publisher_verification` remains `not performed`. The
`native_git_context` field reports `clean` for a clean, payload-verified
checkout, `missing` for an archive and `unverified` for other Git results.
Compare the release commit and manifest separately before native work.

The report includes the local Git revision and dirty state when available. An
archive has no Git revision or dirty-state evidence, even inside another checkout.
The manifest SHA256 identifies the manifest bytes. `verified` means the source
payload matches the existing archive checker's file, hash, mode and content rules;
`invalid`, `missing` and `unavailable` do not establish a matching payload.
This is local consistency evidence, not publisher authentication. A manifest and
payload can both be changed. Git dirtiness and manifest verification are separate.
A failed Git read produces unknown values rather than claiming a clean checkout.

For a manually reviewed installation keep the runtime payload exact too.
Use a separate directory for worktrees, overrides, editor files and state.
Run the normal watcher from that installation. From a second terminal with
the same profile and native home, inspect `graph version --json`.

- `installed` identifies the clean Git revision or the history-free archive's
  verified manifest hash. `running` comes from the watcher's private launch
  receipt. `runtime_identity: verified` requires the same profile, live PID
  and birth identity, matching installed source, runtime bytes and effective
  guidance digest. Linux also verifies the script from process arguments.
- `service` can show `running`, `draining` or `unknown`. A verified process
  can still be draining. A missing or older launch receipt, changed native
  home or uncertain process can leave identity `unknown`. A changed runtime
  or effective override can yield `mismatch`. Preserve in-flight custody.
  Inspect `graph library --explain`, the selected environment and installation.
  Drain, reconcile and restart from the approved copy with the same state.
- The watcher holds new admission without a verified running identity. A
  newly verified source or effective guidance change queues bounded review
  of blocked parents. Verify each dependency and operational result before
  clearing any gate. Restarting unchanged source creates no new permission.

Version inspection uses local files, Git and process evidence only. It cannot
prove the publisher, publication status, service health or platform qualification.
`eligible` stays false. Automatic installation and updates remain unavailable.
For manual replacement or rollback follow the preservation steps above.

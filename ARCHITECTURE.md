# Shared engine and platform contract
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

```text
explicit enrollment + user-owned generic Markdown
                 |
gh metadata <-- one shared watcher
                 | durable pending source scope + OS ownership lock
                 v
            native codex exec
                 | normal native delegation and GitHub tools
                 v
      isolated workers --> verify --> PR / disposition
                 |
       native lifecycle hook --> private local journal
                 |
       restart --> source/claim/ownership reconciliation
```

There is one coordinator launcher and recovery engine. Linux control uses its
existing user-service CLI; macOS uses an experimental LaunchAgent; Windows uses
an experimental native manual detached runner. Platform adapters own paths,
private state, exclusive/inherited ownership, process identity and control.
No graphical client, private attribution writer or usage collector is required.

The watcher records pending scope before launch. Linux/Mac pass an OS lock to the
coordinator; Windows passes a duplicate exclusive file-object handle through an
explicit inherited handle list. A surviving coordinator retains exclusion.
Partial/lost/unknown journals, unverified native session identity, PID reuse and
ambiguous startup intent remain conservative holds. Stops request graceful drain.
Source cleanup preserves uncertain, active or resumable work. Neither an exit
code, stop event, receipt nor closed issue alone proves product success.

`python3 watcher.py capabilities` returns schema version 1, platform,
per-capability `{available, diagnostic}` objects, PATH prerequisite booleans,
receipt schema version 1, legacy JSONL journal format and qualification status.
Availability means implemented adapter, not authentication, permission, trusted
hooks or host support. Consumers reject unknown schema versions and require
operation-specific evidence. Windows reports manual startup without automatic
startup integration. Native hooks remain unverified; source_update is false on
**all** platforms in this candidate.

Version 2 of the private run record stores the admission and wake evidence
before launch, then the host PID and birth identity before sending the prompt.
Only a proven pre-launch failure permits retry. Reconciliation commits wake
receipts with the run result before publishing the read cache. An interrupted
cache write can finish without repeating the admission. New source identities
retain deferred scopes until their own reconciliation. Source activation tests
use synthetic evidence and confer no trust in a deployed revision.

Native tool attempts and returns use a call digest. A name-only return cannot
identify a worker. Separate start and stop observations, exact claims and
process lifetime checks narrow uncertainty. Failed reads and unknown exits
stay out of fresh work. Reads rotate in groups of 32 scopes per queue.
Retirement discovery advances by 20 issues per repository per scan. Comment
or link truncation requires inspection. Even a closed draft or merged staged
change leaves acceptance and worktree disposition with the original owner.

The existing receipt version-1 fields and exact live-claim matching remain intact.
Native Windows private reads use owner/DACL and file identity checks; POSIX mode
bits are not Windows ACL proof. No optional writer or invented native identifier
is used to narrow ownership. The fallback can hold until actual matching lifecycle
evidence or normal source reconciliation establishes safety.

State, journals, receipts, enrollment, overrides and streamed logs are private
operational data. Keep them in the private profile outside the runtime.
Use a separate, authorized work area for worker source. The SHA256 manifest
covers payload bytes and modes. It excludes old Git objects, remotes, refs,
identities and transcripts. A local match alone cannot authenticate a release
or establish rights to redistribute it.

The private watcher receipt binds launch-time source, effective guidance,
runtime bytes and process lifetime to a local profile. A clean Git revision or
archive manifest can identify a manually reviewed installation. Native
execution requires a [pinned Git checkout](QUICKSTART.md#prepare-for-native-work)
with trusted project hooks. Changed identity queues bounded dependency
reconciliation. It never clears a gate,
trusts an update origin or authenticates a release. The watcher rechecks
identity before launching the coordinator. Unknown runtime evidence holds
new admissions while existing custody remains intact.

The local [report](QUICKSTART.md#inspect-local-activity) reads bounded
observations written with the existing recovery state. It has no separate
event collector or network writer. Worker counters describe run-level hook
events. Issue decisions remain distinct from launches, closes and merges.

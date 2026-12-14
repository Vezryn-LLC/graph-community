# Claims, delivery and recovery
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

Before assigning read `claims`, then `acceptance` for the requested delivery
mode. Use one Pacific timestamped claim, one owner and separate progress
comments. Keep public and unknown-visibility custody details private.
Keep the lifecycle marker first and identify the author role beneath it.
Always inspect uncertain writes before retrying.

Use `blocked-work` for dependencies, `parent-delivery` for increments,
`activation-recovery` for installation gates, `consumed-interfaces` for
changed contracts and `task-source-closeout` for handoffs. Never equate a
claim, service restart or merge with acceptance. Verify the original
outcome and actual ownership before changing state.

<!-- graph-on-demand -->

## Claims

Before dispatch, verify eligibility and actual clean repository/HEAD/branch/path.
Use a distinct worktree and branch per independent assignment; never overwrite
user or worker source. Add `status:in-progress`, remove ready and stale blocked
reason labels, and write one timestamped comment beginning
`Graph claimed — YYYY-MM-DD HH:MM:SS PST/PDT (offset)`. Obtain the actual Pacific
time and offset; never claim that a worker started before native start evidence.
Finish actual source allocation before launch. An unallocated `worker pending`
claim is incomplete: finalize that same claim before dispatch, without a duplicate.
Pass the original issue URL and complete requirements/comments or native access,
plus literal selected guidance to the worker.

### Readable future claims

Lead with the assignment summary, truthful stage, repository, actual strategy
(playbook and selected/inherited native model/effort) and useful guidance. Keep
literal `Worker:`, `Branch:` and `Worktree:` prefixes on separate, unbolded lines,
with blank lines between them. Preserve actual values under the visibility rules
below. Put useful execution/source-retention details in a GitHub `<details>`
section with a clear `<summary>`; collapsed content is still public.

Check live repository visibility first. For public or unknown visibility, use a
shareable worker alias/branch and exactly
`Worktree: withheld (private local custody)`. Never publish local paths, common
Git directories, host details, opaque native identifiers, private source/history,
credentials or operational logs in public claims, progress, PRs or handoffs.
Do not disclose these values inside expandable details either.

Retain exact repository, canonical worktree/common Git directory, branch, actual
HEAD, native owner and any public alias, dependent users and retention/resumption
disposition in an existing operator-owned restricted local evidence location
(directory mode 0700 and file mode 0600 on POSIX, equivalent access controls on
other hosts). Link it privately to the single claim URL and immutable body/digest.
Pass exact source values in the native worker assignment. Update the same private
record through interruption, resumption and retirement. Missing/conflicting
custody means preserve and investigate; never invent a path or weaken ownership.
For verified private repositories, the claim may retain exact observed source
values, coordinator/worker ownership, HEAD and dependent users. A public example:

```markdown
Graph claimed — 2026-11-11 03:00:00 PST (-0800)

Origin: Graph coordinator

**Assignment:** Deliver the original bounded issue.

**Stage:** Assigned · worker launch pending

**Strategy:** document-and-verify · inherited configured native model/effort

**Guidance:** outcome-driven-engineering, source-custody

Repository: owner/public-repository

Worker: issue-123-worker (assigned, launch pending)

Branch: work/issue-123

Worktree: withheld (private local custody)

Source: linked worktree, disposable after verified integration and exit

Delivery: staged, candidate branch with an outstanding acceptance test

<details>
<summary>Execution details</summary>

Exact source custody is retained privately. Source remains preserved until
verified delivery and post-exit retirement checks. Record actual scope and
resumption constraints here without private operational details.

</details>
```

Apply this layout to future claims only. Preserve historical/bound claim bodies
and digests. After allocation is finalized, use separate progress notes for an
actual native start, implementation progress or pending-to-started transition.
On resumption, verify the existing owner and exact preserved source; retain the
same claim and completed progress rather than issuing a competing claim.

### Existing parser and attribution limits

The bundled watcher recognizes the `Graph claimed —` prefix and fingerprints the
claim body/URL. Its ownership diagnostic recognizes a slash-form worker such as
`Worker: /native/worker`; a public alias or pending owner remains `uncertain_claim`.
A stage label, a native-looking name or a comment does not prove native startup,
liveness or ownership. The watcher does not parse or verify worktree paths, and
Community bundles no exact-worktree attribution/metrics reader. A withheld path,
including when a real path contains whitespace, must not be replaced with a fake
or shortened value to satisfy another reader. If an optional external integration
cannot verify the public-safe representation, leave attribution unknown and
record one bounded private diagnostic. Do not retry by exposing private custody,
import a private integration or invent a receipt. Native reconciliation remains
responsible for verified ownership; this limit adds no new dispatch permission.

## Acceptance

Choose a delivery mode before allocation. Record `Source:` and `Delivery:`
in the claim and handoff with the actual mode first, approved base and
remaining gate. Read the matching `DELEGATION` topic. Inspect live head
and base repositories, refs and revisions, draft state, closing links,
review, required checks, changed scope and requested endpoint on every
return. Reuse valid evidence and repeat invalidated checks. Preserve
conflicting claims or markers for investigation.

- `at-merge` permits a closing keyword only for full delivery on the
  default branch. Verify the resulting tree and closure. Use a reference
  on a non-default target and close manually after actual acceptance.
- `draft-only` ends with a verified draft. Never promote, merge or
  auto-close. Name the owner of any further decision and retain source.
- `staged` keeps the issue open until the specified acceptance evidence
  exists. Record the remaining gate and owner even after integration.
- `evidence-only` requires actual reproducible findings. Close only if
  those findings deliver the requested outcome.
- `contribution` returns work to the primary owner without a new claim.

While waiting for merge, remove in-progress and apply
`status:awaiting-merge` with the PR link. A closed or abandoned PR needs
explicit requalification or a blocker. Clear lifecycle and reason labels
on accepted completion and link the outcome. Publication, deployment and
protected operations require their own authority.

When documenting verified completion on an issue with an existing claim,
put the following fields in the same acceptance comment. Link the latest
immutable claim and give the checked outcome, revision and permitted proof.
Keep sensitive evidence private. Never post an acceptance marker for a
draft, pending stage or unverified result.

```text
Graph acceptance verified
Origin: Graph coordinator
Claim: full URL of the current claim comment
Evidence: verified outcome and safe evidence reference
```

The local report can recognize this statement after completed closure.
An incomplete read or absent record leaves acceptance unknown. These
reporting fields carry no permission to close or retire source.

## Blocked work

For a real unmet gate remove ready, in-progress and awaiting-merge.
Apply `status:blocked`. Use `blocked:dependency` for a current dependency
or `blocked:needs-user` for a necessary user action when those labels
exist. Clear any stale reason. Give one actionable comment.

```text
Graph blocker — Pacific timestamp
Origin: Graph coordinator
Owner: responsible role
Current blocker: original remaining condition and evidence
Next action: concrete action by that owner
Clears when: exact verification
Auto-resume: meaningful event to recheck
Blocked by https://github.com/owner/repository/issues/123
```

Include only current links. Verify the live parent, every prerequisite,
any hold, active owner and acceptance. Explain each retired edge, preserve
history and update the current dependency declaration and native links.
Once all next-step gates clear, comment with evidence, remove blocked
and both reason labels, then resume the verified original assignment or
restore `status:ready` for normal selection. Read back the resulting state.
Do not repeat an unchanged blocker.

## Parent delivery

Use one parent delivery note with timestamped decisions, child and PR
links, integration revisions, corrections, acceptance evidence, remaining
risk and next action. Preserve the original objective. Planning alone
needs no implementation claim. Track real active dependencies using the
body declaration and native links. Keep blocked parents out of dispatch.
Verify each child as actually ready, owned or blocked with a next step.
After closure reassess every current dependency, test the integrated path
and continue through the next authorized increment. If selection is
interrupted, recover the live plan and writes before creating anything.

## Activation recovery

Reconsider the existing blocker when evidence changes, including held
work. Verify installed and actually running revisions, effective guidance,
local changes, service/process identity and the required cross-repository
result. A remote change, restart or source-only check cannot demonstrate
operational success. Respect drains and holds. If runtime proof is absent,
state the verified source limit and who can supply the next observation.
Preserve the original claim, pending workers and checkpoint. Record
new evidence separately. Never change deployments to manufacture proof.

## Consumed interfaces

Identify actual consumers and the exact supported versions from source.
For changed contracts run the producer against the consumer's request or
parser. Record both revisions, command, observed result and coverage
limits. Distinguish simulated from live evidence. Avoid claiming
compatibility from unrelated enrollment. On mismatch coordinate a staged
migration that preserves working clients until verified replacement.

## Task source closeout

Verify a single `Graph retirement pending` handoff from the worker on
the original issue. Match the claim, actual source, dependent users and
delivery terms. Inspect outstanding obligations fairly, revisiting late
merges and interruptions without starving other owners. Unknown facts or
contradictory markers preserve the affected source.

After confirmed native and process exit follow the effective
`worktree-retirement` playbook. Verify acceptance, every commit and local
change, authorization and disuse immediately before removal. Preserve
shared repositories, unmerged work and retained evidence. Use restricted
custody for public issues. Update the same handoff to
`Graph retirement complete` only after verifying actual disposition.
Otherwise retain pending with one reason, owner and next event.

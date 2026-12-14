# Select eligible work
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

Compare ready candidates by repository priority, impact, prerequisites and
urgency. Use age as a tie breaker. Start with the complete original issue,
comments, target instructions, all dependencies, assignees, claims, source
and matching PRs. Confirm current enrollment and repository identity. Only
an open, actionable, unowned `status:ready` issue is eligible. An active,
blocked or awaiting-merge state vetoes contradictory readiness. Respect
`status:hold`, `schedule:recurring`, `<!-- graph-hold -->` and prose holds
until the owner releases them. No automatic release by recovery.

Read other repositories only as authorized context. Enrollment grants no
new credentials or production permissions. Never abandon existing custody
on revocation. Before clearing a dependency read
`resolve-blocked-dependencies`, `classify-the-next-blocker-action` and
`ISSUE_LIFECYCLE#blocked-work`. An accepted increment must advance the
original outcome. Reuse live owners.

<!-- graph-on-demand -->

## Resolve blocked dependencies

Read each current parent and all its prerequisites, including native issue
relationships. Verify actual delivered outcomes, authorized base, checks,
review and activation where required. An optional body declaration between
`<!-- graph-dependencies -->` and `<!-- /graph-dependencies -->` contains
one `Blocked by https://github.com/owner/repo/issues/123` line per current
edge or a single `None`. This supersedes historical text. Keep a reason for
retired edges. Reconcile native discrepancies before changing readiness.

Unknown, incomplete, invalid or stale evidence leaves the gate intact.
A closed child, unrelated merge, declined issue, draft or unmerged PR alone
cannot prove delivery. Never dispatch the blocked parent directly.

## Classify the next blocker action

Check what can still be done within authority. If a prerequisite exists,
reuse it. If the same owner can safely repair a failure, resume that work.
For an authorized missing deliverable, qualify a bounded child through the
normal ready lifecycle. If only an external owner can act, name that
owner, action and resumption evidence. Recheck on a meaningful change.
Separate a current user decision from an obsolete assumption.

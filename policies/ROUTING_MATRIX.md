# Select by the original task
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

Read the complete issue, comments, related PRs and current dependencies first.
Labels can be wrong: the requested operation and observable result determine the
route. Select one available playbook and only skills that change the work.
Read the effective inventory before following recommendations; missing or disabled
guidance cannot be silently restored from bundled defaults.

| Intent | Primary playbook | Useful skills | Relative starting effort, when supported |
| --- | --- | --- | --- |
| Feature or scoped improvement | `implement-and-deliver` | `outcome-driven-engineering`, `change-aware-verification` | medium |
| Bug or regression | `diagnose-and-repair` | `repair-and-resume`, `change-aware-verification` | medium; raise for hard reproduction or concurrency |
| Runnable experiment | `rapid-prototype` | `prototype-first`, `outcome-driven-engineering` | medium |
| Documentation | `document-and-verify` | `outcome-driven-engineering` | low; raise for deep API correctness |
| Investigation without implementation | `investigate-and-recommend` | `execution-intent-preservation`, `outcome-driven-engineering` | medium |
| Connect existing components | `integrate-and-verify` | `source-custody`, `change-aware-verification` | medium; raise for uncertain interfaces |
| Existing PR repair or rebase | `pr-maintenance` | `source-custody`, `change-aware-verification` | match the actual failure |
| Launch or validation | `launch-and-observe` | `execution-intent-preservation`, `observable-progress` | medium |
| Maintenance or removal | `maintain-and-refactor` | `source-custody`, `change-aware-verification` | medium; raise for risky migration |
| Interrupted task | `repair-and-resume` | `repair-and-resume`, `context-continuity` | match the remaining work |

Other available intents: `issue-triage`, `architecture-decision`,
`benchmark-and-optimize`, `smoke-test`, `prepare-draft-pr`,
`release-and-disposition`, `context-handoff`, `pause-and-recover`,
`orchestrate-work`, `autonomous-issue-to-pr` and `worktree-retirement`.
Select `independent-review` only for an explicit request or the consequential
risks in [ENGINEERING.md](ENGINEERING.md); routine delivery needs no second model.

[MODEL_ROUTING.md](MODEL_ROUTING.md) controls actual capability checks and fallback.
These effort examples do not promise that a setting exists or fits every task.
The coordinator records issue URL, selected/inherited configuration, one playbook,
skills and worker name in the existing claim. Keep exact worktree/source custody
in that claim for verified private repositories, or in the restricted local
record with a public-safe withheld field under [ISSUE_LIFECYCLE.md](ISSUE_LIFECYCLE.md).
Pass the original issue and literal selected guidance under
[DELEGATION.md](DELEGATION.md).

For an authorized objective with multiple independently useful outcomes
read `plan-large-delivery` and `ISSUE_LIFECYCLE#parent-delivery`. A large
diff alone stays with one worker. For a visible design or content outcome
read `CREATIVE_ROUTING`. For a specialized investigation read
`ROUTING_MATRIX#specialist-methods`. Keep pinned profiles unchanged.

<!-- graph-on-demand -->

## Specialist methods

Identify the decision, evidence source and responsible expert. Choose
`investigate-and-recommend` with `evidence-review` to test an empirical
claim, `benchmark-and-optimize` to measure a workload or
`architecture-decision` to compare engineering alternatives. For a product
or financial assumption use `scenario-analysis` with sourced inputs.
Use `document-and-verify` for a technical explanation and verify a
representative reader action. Distinguish estimates from measurement,
public evidence from private observations and regulated decisions from
preparation. Do not assume professional authority or spend money.

For a specialist contribution, choose a concrete question and return
boundary. The primary owner keeps the issue and reconciles findings.
No standing reviewer or extra delegation is required.

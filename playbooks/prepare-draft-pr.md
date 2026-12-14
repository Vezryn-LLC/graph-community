---
id: prepare-draft-pr
category: delivery
trigger: "An implemented change needs publishing as a PR."
default_skills:
  - source-custody
  - outcome-driven-engineering
---
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

# Prepare Draft Pr

## Task
An implemented change needs publishing as a PR.

## Workflow
1. Verify branch, diff and matching existing PRs.
2. Push with native Git/GitHub capabilities.
3. Open with `--draft` or update a verified draft. Use a reference, record actual tests and retain the agreed base.
4. Verify the remote URL, draft flag, base and head. Never promote, merge, close or retry an uncertain create without reconciliation.

## Completion
Return the actual deliverable and evidence, or a specific blocker. Follow `policies/ENGINEERING.md`; independent review is conditional. Use native Codex/GitHub tools and existing repository capabilities.

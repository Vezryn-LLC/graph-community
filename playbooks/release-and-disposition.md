---
id: release-and-disposition
category: delivery
trigger: "A completed PR or build needs merge or release disposition."
default_skills:
  - source-custody
  - change-aware-verification
---
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

# Release And Disposition

## Task
A completed PR or build needs merge or release disposition.

## Workflow
1. Check required repository checks and actual scope.
2. Verify the delivery terms and actual remote base, head, checks and review. Never promote a draft or close an outstanding gate. Merge or close only with authority and confirmed acceptance at the appropriate step.
3. Respect real production/destructive action boundaries.
4. Confirm resulting remote or deployed state.

## Completion
Return the actual deliverable and evidence, or a specific blocker. Follow `policies/ENGINEERING.md`; independent review is conditional. Use native Codex/GitHub tools and existing repository capabilities.

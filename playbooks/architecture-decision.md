---
id: architecture-decision
category: planning
trigger: "A concrete engineering tradeoff needs a decision."
default_skills:
  - outcome-driven-engineering
  - source-custody
---
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

# Architecture Decision

## Task
A concrete engineering tradeoff needs a decision.

## Workflow
1. Identify the decision owner, concrete constraints, expected lifetime
   and cost of a wrong decision. Inspect the system as it operates today.
2. Include retaining the existing system as an option. Compare feasible
   choices on the same workload and time horizon, including migration,
   maintenance, failure recovery and cost of reversal. Label measured
   facts separately from estimates.
3. State what evidence would reverse the recommendation. For a consequential
   uncertainty, set a threshold before a small reversible comparison.
   For example, measure both designs on the same peak input and include
   recovery time in the decision if restart delay is the constraint.
4. Recommend the least disruptive choice that meets the requirement,
   name the cost accepted and identify when to revisit it. Implement
   only within the original authority.

## Completion
Return the actual deliverable and evidence, or a specific blocker. Follow `policies/ENGINEERING.md`; independent review is conditional. Use native Codex/GitHub tools and existing repository capabilities.

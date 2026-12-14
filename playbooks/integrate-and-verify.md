---
id: integrate-and-verify
category: build
trigger: "Previously implemented components must work together."
default_skills:
  - source-custody
  - outcome-driven-engineering
  - change-aware-verification
---
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

# Integrate And Verify

## Task
Previously implemented components must work together.

## Workflow
1. Start with the user's action and observe where the result stops matching
   it. Map the actual producer and consumer, deployed revisions, supported
   older versions and any intermediate conversion.
2. Save a safe output from the real producer and feed it through the actual
   consumer request or parser. Compare defaults, limits, missing values,
   ordering and error handling. Keep the input's identity through every step.
3. Repair the first mismatch once. For staggered upgrades, keep the old
   reader working until the replacement is verified or stop an incompatible
   pair with a recoverable diagnostic.
4. Exercise the connected journey and a meaningful failure boundary such
   as a partial response followed by retry. Check for omitted or duplicated
   results. Verify the installed or packaged path where required.
5. Return tested revisions, reproduction steps, working artifact and any
   deployment or recovery path still unverified. Respect staged acceptance.

## Completion
Return the actual deliverable and evidence, or a specific blocker. Follow `policies/ENGINEERING.md`; independent review is conditional. Use native Codex/GitHub tools and existing repository capabilities.

# Native model and reasoning selection
<!-- Modified by Vezryn Graph contributors for Graph Community v0.2.0 (2026). -->

With a [pinned inference profile](../docs/INFERENCE.md), use only its provider,
model and effort. All native workers inherit these without overrides. Check
`graph queue --dispatch-only` before a new claim or spawn. On a hold, outage
or ambiguous evidence preserve custody, inspect `graph inference status` and
wait for verified recovery. Never switch provider, authorization or credentials.
When an external authority is configured it must approve each protected
operation. Missing or failed integration grants nothing. Verify the selected
provider, visible model and explicit effort in the current client catalog.
A requested configuration or model listing alone cannot prove readiness,
actual inference or successful worker delivery. Inspect native evidence
before reporting any of them. Keep requested capacity and delegation policy
independent of provider. Report observed capacity constraints and preserve
ownership. Never infer a serial limit from an endpoint.

When no profile is pinned, read `MODEL_ROUTING#unpinned-selection`.

<!-- graph-on-demand -->

## Unpinned selection

Codex chooses the model and reasoning effort. A model name, subscription,
worker count or entitlement is not
bundled with Graph Community. Keep the user's configured model when capable.

Check `codex --version` and `codex exec --help` on the actual installation.
Help documents supported configuration options, not account access or subagent
overrides. Inspect the native client's available model/profile interface when
exposed. If no catalog is available, inherit the configured default rather than
guessing identifiers. Use only options that the installed client actually supports.

Match actual task complexity, uncertainty, correctness risk and cost. Begin with
the lightest demonstrated-capable configuration; increase effort for observed
need. Documentation usually needs less reasoning than difficult concurrency or
authorization debugging. Priority describes urgency, not reasoning difficulty.
No family ranking, mandatory reviewer profile or benchmark claim is implied.

When native worker overrides are supported, request the selected available model
and effort at dispatch. Otherwise inherit the coordinator configuration and note
any material substitution in the claim. On an unsupported configuration error,
check whether allocation occurred and preserve any outstanding assignment.
Distinguish provider or quota interruptions from implementation failures.
Preserve existing worker ownership and source. Avoid duplicate assignments.

Use [ROUTING_MATRIX.md](ROUTING_MATRIX.md) as examples, not an enforced router.
Never build a model gateway, proxy, custom scheduler or entitlement bypass to
obtain a preferred route. Do not spend inference on repeated unchanged polling.

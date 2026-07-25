# Screenshots

Captured with headless Chromium against the running stack (self-hosted SigNoz
v0.134.0 deployed by Foundry + the TraceDelta overlay). Not fabricated.

## Live self-hosted SigNoz — real telemetry from the demo

| File | Shows |
|------|-------|
| `signoz_services.png` | SigNoz **Services** (APM): `checkout-service` (P99 1238 ms, error rate **100%**) and `payment-service` (P99 1205 ms, **100%**) — live data from the checkout/payment demo. |
| `signoz_traces.png` | SigNoz **Traces Explorer**: real `payment-service` `stripe.charge` spans (~400 ms) and `POST /charge` with response status **502** — the injected incident. |

## TraceDelta web workspace

The TraceDelta UI renders its capsule store (fixture-backed in this build; the
live-SigNoz path was validated through the REST adapter / MCP server, see
`../live_flow_output.txt`). These show the product surfaces:

| File | Shows |
|------|-------|
| `tracedelta_capsule.png` | Capsule detail: situation, **typed claims** (observed fact / comparison / correlation), evidence chips with redaction badge, `verify claim`, savings sidebar (25.5× compression, 9 duplicate queries avoided). |
| `tracedelta_delta.png` | **Delta view** `Δ v1→v2`: 4 claims changed, "no new error signature" — retries 122→250/min, timeout 18.1→19.5%, etc. |
| `tracedelta_evidence_drawer.png` | Evidence drawer: query fingerprint, source bytes, redactions applied, SigNoz deep link. |
| `tracedelta_home_savings.png` | Home + **Savings & trust** panel. |

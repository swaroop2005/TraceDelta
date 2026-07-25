# Validation status

Two validation tiers. **Fixture: complete.** **Live self-hosted SigNoz: complete
except UI screenshots** (no browser was available in the environment; real API
evidence is captured instead — see `docs/live-evidence/`). The final path is
**self-hosted SigNoz installed by Foundry — not SigNoz Cloud.**

## Tier 1 — Fixture (deterministic, offline)

| What | How | Result |
|------|-----|--------|
| Core engine | `make test` | **24 tests pass** |
| End-to-end product flow | `make demo` | created → reused → delta → verify → drill → savings; **25.5× compression, 9 duplicate queries avoided** |
| Docker image | `docker build` + `docker run` | builds; entrypoints + imports + demo run in-container |
| Compose + Foundry artifacts | `docker compose config`, `foundryctl forge` | valid; `casting.yaml.lock` forged |

## Tier 2 — Live self-hosted SigNoz (real)

**Environment:** SigNoz **v0.134.0** (self-hosted, `ee:Y`), deployed by **Foundry
v0.2.16**. Host: 14 GiB RAM, ~9.3 GiB free at preflight, swap 2.8 GiB free;
unrelated ResearchOS containers left stopped. Stack ran stably for 11h+.

**Foundry installs SigNoz *and* its MCP server.** `casting.yaml` sets
`spec.mcp.spec.enabled: true`, so `foundryctl forge` generates a `signoz-mcp`
service (image `signoz/signoz-mcp-server:latest`) in the SigNoz compose stack.

**Endpoints:** SigNoz UI/API `:8080` · OTLP `:4317/:4318` · Foundry signoz-mcp
`:8000/mcp` · TraceDelta MCP `:9000/mcp` · TraceDelta web `:8700`.

### Commands that worked

```bash
# 1. Foundry — enable MCP, forge, deploy self-hosted SigNoz + MCP
#    casting.yaml: spec.mcp.spec.enabled: true
foundryctl forge
docker compose -f pours/deployment/compose.yaml up -d        # SigNoz + signoz-mcp
# signoz-signoz-0 healthy in ~20s; GET /api/v1/version -> v0.134.0

# 2. TraceDelta overlay — demo app + TraceDelta MCP + web
docker compose -f deploy/tracedelta.compose.yaml up -d
# loadgen: baseline -> deploy marker -> provider timeout -> checkout 502/retries

# 3. First-user + auth (self-hosted onboarding)
curl -X POST :8080/api/v1/register  -d '{"name":"admin","email":"admin@tracedelta.local","password":"…","orgName":"tracedelta"}'
JWT=$(curl -X POST :8080/api/v2/sessions/email_password -d '{"email":"…","password":"…","orgID":"<org>"}' | jq -r .data.accessToken)

# 4. TraceDelta full flow against the LIVE backend (inside the container, OTel on)
docker exec -e SIGNOZ_API_KEY="$JWT" -e SIGNOZ_URL=http://signoz-signoz-0:8080 \
  tracedelta-tracedelta-mcp-1 python live_flow.py
```

### Results (real)

- **Ingestion from the demo — confirmed in SigNoz:** `POST /api/v1/services`
  returns `checkout-service` and `payment-service` (errorRate 100, 342 calls each,
  p99 ~1.2 s). Real error **log** body `"checkout failed upstream=payment-service
  status=502"` from `/app/demo/checkout_service.py`. Real **traces** with root spans
  `POST /checkout` (~1254 ms) → `checkout.process`. → `docs/live-evidence/signoz_services.json`,
  `signoz_error_logs.json`.
- **TraceDelta ↔ live SigNoz (REST adapter):** the reworked `signoz/api.py`
  (v0.134 `/api/v1/services` + `/api/v3/query_range`) drove the full flow:
  `start_investigation` (error-rate 100 %, p95 1235 ms = 5.9× baseline) → **reused**
  → `refresh_capsule` (delta) → `verify_claim` (**supported**, real query
  fingerprint) → `drill_down` (live trace, SigNoz deep link) → `report_savings`
  (**30.6× context compression, 6 duplicate queries avoided**).
  → `docs/live-evidence/live_flow_output.txt`.
- **TraceDelta's own OpenTelemetry in SigNoz (closed loop):** `tracedelta-mcp`
  appears as a **service** (5 calls, p99 335 ms) with spans `start_investigation`
  and `refresh_capsule`. → `docs/live-evidence/tracedelta_mcp_own_otel_spans.json`.
- **Official SigNoz MCP server (Foundry-managed):** `signoz-mcp` starts, registers
  handlers, and completes an MCP `initialize` handshake over `:8000/mcp` when given
  a SigNoz key (`serverInfo: SigNozMCP`, tools capability); it correctly returns 401
  without a key. → `docs/live-evidence/signoz_mcp_initialize.txt`.

### Evidence files (`docs/live-evidence/`)

`signoz_services.json` · `signoz_error_logs.json` ·
`tracedelta_mcp_own_otel_spans.json` · `signoz_mcp_initialize.txt` ·
`signoz_identity_and_mcp_health.txt` · `live_flow_output.txt`

### Limitations / notes (honest)

- **UI screenshots — captured** (headless Chromium against the running stack):
  `docs/live-evidence/screenshots/` holds real shots of SigNoz **Services**
  (checkout/payment, 100% error rate) and **Traces** (stripe.charge / 502), plus the
  TraceDelta capsule, delta (`Δ v1→v2`), evidence drawer, and savings surfaces. The
  SigNoz shots are live incident data; the TraceDelta UI renders its fixture-backed
  store (the live-SigNoz path was validated via the REST adapter / MCP, above).
- **Auth uses a session JWT** (30-min TTL) via `/api/v2/sessions/email_password`.
  A long-lived Personal Access Token is preferable for a standing deployment; the
  PAT-create REST route was not exposed to unauthenticated discovery in v0.134 and
  is normally minted from the SigNoz UI (Settings → API Keys). The adapter accepts
  either: JWT → `Authorization: Bearer`, PAT → `SIGNOZ-API-KEY`.
- The running `tracedelta-mcp` container was hot-patched with the reworked
  `api.py` during validation; the committed source is authoritative and
  `deploy/tracedelta.compose.yaml` uses `build: ..`, so a fresh `make stack-up`
  rebuilds from it.
- The reworked REST adapter derives error-rate/latency from `/api/v1/services`;
  reference baselines (0.4 %, 210 ms) are labelled SLO references, while all current
  values, traces, and logs are live reads.
- The TraceDelta **web UI** currently renders the fixture-backed store; the live
  flow was validated through the service/REST path and the container's own OTel.

# TraceDelta — Hackathon Submission

- **Project:** TraceDelta
- **Track:** Track 01 — AI & Agent Observability
- **Hackathon:** WeMakeDevs "Agents of SigNoz"

## One-line pitch

**TraceDelta is a shared, source-verifiable evidence-memory layer for AI operations over SigNoz — the next agent gets established evidence plus only what changed, not another raw telemetry dump.**

## Problem → Solution → Result

- **Problem.** When an incident happens, every engineer and AI agent asks SigNoz similar questions, re-reads the same logs/traces/metrics, and forms a separate, private explanation. That wastes LLM context and query work, slows handoffs, and yields inconsistent conclusions.
- **Solution.** TraceDelta sits between AI agents and SigNoz as an MCP server. The first investigation becomes a **versioned, source-linked evidence capsule** (scope · typed facts · hypotheses · explicit unknowns · trace/log/metric references · freshness · savings ledger). The next agent receives the capsule and only the **delta** since the last version, and can `verify_claim` / `drill_down` back to the exact SigNoz source. Deterministic identity matching (not LLM guessing); redaction before storage; read-only.
- **Measurable result (live demo).** On the payment/checkout incident: capsule **reuse** avoids re-querying, `refresh` returns a change-only delta, and the savings ledger shows **~30× source-vs-response context compression** with **duplicate source queries avoided**. Every material claim carries ≥1 source reference; the nearby deploy is labelled **correlation, not causation**.

## Self-hosted Foundry + SigNoz + official MCP (proof)

- SigNoz is **self-hosted via Foundry** (not SigNoz Cloud). `casting.yaml` sets `spec.mcp.spec.enabled: true`, so `foundryctl forge` installs **both SigNoz and the official SigNoz MCP server** (`signoz-mcp`). Committed: `casting.yaml`, `casting.yaml.lock`.
- Validated live against **self-hosted SigNoz v0.134.0**:
  - **Ingestion:** `checkout-service` + `payment-service` with 100% error rate; real 502 error logs and `stripe.charge` traces.
  - **TraceDelta ↔ SigNoz (REST adapter):** full flow on real data — `start_investigation → reuse → refresh (delta) → verify_claim (supported) → drill_down (live trace + deep link) → report_savings` (**30.6× compression, 6 duplicate queries avoided**).
  - **TraceDelta's own OTel:** `tracedelta-mcp` appears as a service in SigNoz with `start_investigation` / `refresh_capsule` spans (the closed loop).
  - **Official SigNoz MCP:** `signoz-mcp` completes an MCP `initialize` handshake (`serverInfo: SigNozMCP`); 401 without a key.

### Live-validation proof + screenshots

- Full record + commands: [`docs/validation.md`](docs/validation.md)
- Real API captures: [`docs/live-evidence/`](docs/live-evidence) (`signoz_services.json`, `signoz_error_logs.json`, `tracedelta_mcp_own_otel_spans.json`, `signoz_mcp_initialize.txt`, `live_flow_output.txt`)
- Screenshots: [`docs/live-evidence/screenshots/`](docs/live-evidence/screenshots)
  - `signoz_services.png`, `signoz_traces.png` — **live** self-hosted SigNoz (real incident data)
  - `tracedelta_capsule.png`, `tracedelta_delta.png`, `tracedelta_evidence_drawer.png`, `tracedelta_home_savings.png` — TraceDelta web UI (**fixture-backed store**, as documented; the live path was validated via the REST adapter / MCP, not the web UI)

## Local setup / demo

```bash
# Zero-infra (deterministic fixture — always works)
make install        # uv venv + deps (Python 3.12)
make test           # 24 tests
make demo           # two agents: reuse + delta + verify + drill + savings
make web            # http://127.0.0.1:8700

# Full self-hosted stack via Foundry
make signoz-up      # foundryctl forge + docker compose (SigNoz + signoz-mcp)
make stack-up       # demo app + TraceDelta MCP + web (TRACEDELTA_BACKEND=signoz)
# SigNoz UI :8080 · signoz-mcp :8000/mcp · TraceDelta MCP :9000/mcp · web :8700
```

Connect Claude Code: repo ships `.mcp.json` → `/mcp` → `tracedelta` (see [`docs/mcp-config.md`](docs/mcp-config.md)).

## AI-assistance disclosure

Built with AI assistance (Claude Code) against a human-authored blueprint. See [`DISCLOSURE.md`](DISCLOSURE.md).

## 60–90 second demo narration

1. **(0:00) The problem.** "AI agents are joining incident response, but every agent starts from zero — re-querying the same SigNoz logs and traces, reading huge payloads, producing a private chat history. That wastes context, money, and time."
2. **(0:12) Agent A asks** — *"Why are checkout failures rising in production?"* `start_investigation` returns a **capsule**: checkout 502s up, payment→stripe timeouts dominate, retries elevated — split into **facts, a hypothesis, a correlation, and an explicit known-unknown** (the recent deploy correlates but causality is *not* established).
3. **(0:30) Agent B asks the same thing** → TraceDelta matches the canonical investigation key and returns **reused** (no re-query).
4. **(0:40) Agent B calls `refresh_capsule`** → a **delta**, not a reprint: *retries increased, timeout still high, no new error signature.*
5. **(0:52) Agent B challenges a claim** with `verify_claim` → the exact alert/metric/trace/log behind it, with SigNoz deep links; `drill_down` returns the raw trace with secrets **redacted**.
6. **(1:05) Proof it's real.** In self-hosted SigNoz: `checkout-service`/`payment-service` at 100% error rate, `stripe.charge` 502 traces — and **`tracedelta-mcp` itself appears as a service**, because TraceDelta emits its own OpenTelemetry back into SigNoz.
7. **(1:20) Result.** `report_savings`: duplicate queries avoided and **~30× context compression**. "SigNoz shows what happened in production; TraceDelta makes that evidence reusable by AI agents — safely, cheaply, and verifiably."

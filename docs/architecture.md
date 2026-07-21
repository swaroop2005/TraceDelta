# TraceDelta — Architecture

TraceDelta is an MCP server + evidence store that sits **between AI agents and
SigNoz**. It turns a resolved investigation into a versioned, source-linked
evidence capsule, hands the capsule (and later, only a delta) to the next agent,
and measures the duplicate query/context work avoided.

```mermaid
flowchart TB
  subgraph clients["AI clients / humans"]
    CC["Claude Code"]
    CX["Codex / Cursor"]
    WEB["TraceDelta web workspace"]
  end

  subgraph td["TraceDelta MCP server"]
    direction TB
    RES["Investigation resolver<br/>(deterministic canonical key)"]
    COMP["Evidence compiler<br/>refs → typed claims"]
    DELTA["Delta engine<br/>change-only diff"]
    POL["Policy + redaction<br/>(secrets stripped pre-store)"]
    LEDGER["Savings ledger<br/>bytes / reuse / avoided queries"]
    STORE[("SQLite<br/>capsules · claims · evidence · deltas")]
  end

  subgraph signoz["SigNoz (OpenTelemetry-native)"]
    SMCP["SigNoz MCP server"]
    SAPI["SigNoz REST APIs"]
    SDATA[("traces · logs · metrics · alerts")]
  end

  CC & CX -->|MCP tools| td
  WEB -->|JSON API| td
  RES --> COMP --> STORE
  COMP --> POL
  DELTA --> STORE
  LEDGER --> STORE
  td -->|"official MCP (preferred) / REST adapter (fallback)"| SMCP
  td --> SAPI
  SMCP --> SDATA
  SAPI --> SDATA
  td -.->|"emits its own OTel: reuse, latency, savings"| SDATA
```

## Object model (blueprint §28)

```
Investigation 1 ── N Capsule versions
Capsule       1 ── N Claims
Claim         N ── N Evidence references
Capsule       1 ── N Deltas
Capsule       1 ── 1 Effective policy
```

Claims are **typed** and never flattened: `observed_fact`, `comparison`,
`correlation`, `hypothesis`, `action_candidate`, `known_unknown`. The demo's
deployment marker is deliberately a *correlation* plus a *known unknown* — never a
causal claim.

## Investigation identity

A canonical, human-inspectable key — not an LLM guess:

```
backend | org | environment | service-set | time-window | symptom-kind | symptom-signature | intent
```

- **exact** key match → capsule may be reused (no re-query).
- same key minus the time window, with an overlapping window → **related** candidate,
  surfaced to the user, never silently merged.

## Request flow

1. `start_investigation` → resolver canonicalizes scope.
2. Miss → evidence compiler queries SigNoz cheapest-signal-first (alerts → error/
   latency aggregates → error signatures → representative traces → bounded logs →
   deploy context), redacts, builds typed claims + evidence refs, stores capsule v1.
3. Hit → capsule **reused**; ledger records duplicate queries avoided.
4. `refresh_capsule` → re-query bounded, compile new version, **delta** vs previous.
5. `verify_claim` / `drill_down` → route back to exact source evidence (redacted).
6. `report_savings` → source-bytes-vs-response-bytes, reuse, avoided queries.

## SigNoz integration & the closed loop

TraceDelta prefers the official **SigNoz MCP server**; where that upstream
integration blocks, it uses documented **SigNoz REST APIs behind a clean adapter**
(blueprint §15) — same `SigNozClient` interface either way. A deterministic
`FixtureSigNoz` implements the same interface so the demo and tests run with no
backend. TraceDelta also emits its **own OpenTelemetry** (reuse counters, latency,
savings) back into SigNoz, so SigNoz dashboards can show whether AI operations are
getting cheaper.

## Deployment (Foundry)

`casting.yaml` + `casting.yaml.lock` (forged by `foundryctl forge`) describe the
SigNoz docker-compose deployment. `deploy/tracedelta.compose.yaml` overlays the
demo app, the SigNoz MCP server, and the TraceDelta MCP + web workspace onto the
Foundry-forged `signoz-network`.

## Trust properties

- Read-only MVP — no writes to production systems.
- Every material claim carries ≥1 source reference.
- Secrets/token-like values redacted **before** storage and display; trace/span
  ids are preserved as references.
- Missing evidence / unreachable backend is stated honestly — never a fabricated
  root cause.
- Facts, correlations, hypotheses, and unknowns are visually distinct.

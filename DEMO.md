# TraceDelta — 60-second demo script

**One line:** *Two agents investigate the same checkout incident; the second gets
shared evidence + a change-only delta, uses far less context, and can still verify
against the exact SigNoz source.*

## Zero-infra path (deterministic fixture — always works)

```bash
make install          # uv venv + deps (py3.12)
make demo             # the two-agent flow, printed end-to-end
make web              # http://127.0.0.1:8700  — inspect capsules visually
```

## Spoken walkthrough (~60s)

1. **(0:00) The problem.** "Multiple agents investigate the same incident and each
   re-pulls the same logs and traces. That wastes context, queries, and money."

2. **(0:08) Agent A asks** — *"Why are checkout failures rising in production?"*
   `start_investigation` returns a **capsule v1**: checkout 502s up, payment→stripe
   timeouts dominate, retries elevated — split into **facts, a hypothesis, a
   correlation, and an explicit known-unknown** (the recent deploy correlates but
   causality is *not* established).

3. **(0:22) Agent B asks the same thing.** TraceDelta matches the canonical
   investigation key and returns **status: reused** — no re-query.

4. **(0:30) Agent B calls `refresh_capsule`** → a **delta**, not a reprint:
   *retries increased 122→250/min, timeout still ~19%, no new error signature.*

5. **(0:42) Agent B challenges a claim** with `verify_claim` → the exact alert,
   metric, trace, and (redacted) log behind it, with SigNoz deep links.

6. **(0:50) `drill_down`** on the representative trace shows the raw span tree —
   with `user=…` and `Bearer …` **redacted before display**, trace id preserved.

7. **(0:56) `report_savings`** — duplicate queries avoided, source-bytes-vs-
   response-bytes **context compression (~20×+)**, labelled token estimate.

## Full-stack path (real SigNoz via Foundry)

```bash
make signoz-up        # foundryctl forge + docker compose (SigNoz stack)
make stack-up         # demo app + SigNoz MCP + TraceDelta MCP + web
# SigNoz UI:        http://localhost:8080
# TraceDelta web:   http://localhost:8700
# TraceDelta MCP:   http://localhost:9000/mcp   (TRACEDELTA_BACKEND=signoz)
```

The `loadgen` service runs baseline traffic, emits a deploy marker, then flips the
payment provider into timeout mode — producing real traces/logs/metrics and the
controlled incident in SigNoz.

## Connect Claude Code

The repo ships `.mcp.json`. Open Claude Code here, run `/mcp`, pick `tracedelta`,
and ask the two questions above. See `docs/mcp-config.md`.

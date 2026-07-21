# Connecting an MCP client to TraceDelta

TraceDelta exposes eight purpose-built tools. A raw-log dump is never the easiest
call — the default response is a compact, source-linked capsule.

| Tool | Purpose |
|---|---|
| `start_investigation` | Begin or **reuse** a bounded investigation; returns a capsule |
| `find_related_capsules` | Candidate capsules for a scope (never auto-merged) |
| `get_capsule` | Situation, typed claims, evidence, freshness, consumers |
| `refresh_capsule` | Change-only **delta** since the latest version |
| `verify_claim` | Supporting + contradicting source evidence for one claim |
| `drill_down` | Bounded raw evidence (redacted, field-limited) — the cost path |
| `compare_capsules` | Structured diff of two versions |
| `report_savings` | Reuse, duplicate queries avoided, context compression |

## Claude Code — stdio (local, zero infra)

A ready-to-use `.mcp.json` ships in the repo root:

```json
{
  "mcpServers": {
    "tracedelta": {
      "command": "uv",
      "args": ["run", "tracedelta-mcp"],
      "env": { "TRANSPORT_MODE": "stdio", "TRACEDELTA_DB": "tracedelta.db", "TRACEDELTA_BACKEND": "fixture" }
    }
  }
}
```

Open Claude Code in the repo and run `/mcp` — `tracedelta` appears with its tools.

## Claude Code — HTTP (shared / containerized)

```bash
make mcp-http           # serves http://127.0.0.1:9000/mcp
claude mcp add --transport http tracedelta http://127.0.0.1:9000/mcp
```

## Codex / other MCP clients

Point the client at the same stdio command (`uv run tracedelta-mcp`) or the HTTP
endpoint `http://<host>:9000/mcp`.

## Backend selection

- `TRACEDELTA_BACKEND=fixture` (default for local/demo) — deterministic payment
  incident, no SigNoz required.
- `TRACEDELTA_BACKEND=signoz` — live SigNoz via the REST adapter; set `SIGNOZ_URL`
  and `SIGNOZ_API_KEY`.

## Example agent session

```
start_investigation(
  question="Why are checkout failures rising in production?",
  services=["checkout-service","payment-service"],
  symptom_signature="HTTP_502:checkout")
# → capsule v1 with facts / hypotheses / known-unknowns + evidence refs

# a second agent, same scope:
start_investigation(... same args ...)          # → status "reused" (no re-query)
refresh_capsule(capsule_id="cap_…")             # → delta: retries increased, no new signature
verify_claim(capsule_id="cap_…", claim_id="cl_…")   # → source traces/logs/metrics
report_savings()                                # → duplicate queries avoided, compression ratio
```

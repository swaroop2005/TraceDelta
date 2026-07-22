# Validation status

This records exactly what was and was not validated, so the submission stays
honest about the difference between the deterministic fixture path and a live
SigNoz deployment.

## Validated (real, reproducible)

| # | What | How | Result |
|---|------|-----|--------|
| 1 | Core engine | `make test` | **24 tests pass** — matching, versioning, delta, redaction, claim↔evidence links |
| 2 | End-to-end product flow (fixture) | `make demo` | created → **reused** → **delta** → verify → drill → savings; **25.5× context compression, 9 duplicate queries avoided** |
| 3 | Docker image | `docker build -t tracedelta:local .` | builds clean |
| 4 | Image is functional | `docker run --rm tracedelta:local …` | `tracedelta-mcp` / `tracedelta-web` entrypoints present; all modules import (incl. `signoz.api`); demo runs in-container with identical numbers |
| 5 | Overlay compose correctness | `docker compose -f deploy/tracedelta.compose.yaml config` | valid; OTLP→`signoz-ingester:4318`, `SIGNOZ_URL`→`signoz-signoz-0:8080`, external `signoz-network`, `TRACEDELTA_BACKEND=signoz`, service names correct |
| 6 | Foundry deployment artifacts | `foundryctl forge` (v0.2.16) | real `casting.yaml.lock` generated; SigNoz compose services confirmed (clickhouse, postgres metastore, otel-collector ingester, signoz app, keeper, migrator) |
| 7 | Forged SigNoz compose parses | `docker compose -f pours/deployment/compose.yaml config` | valid |

## NOT validated (blocked — see below)

- **Live SigNoz stack was not booted.**
- `tracedelta/signoz/api.py` (the real REST adapter) was **not exercised against a
  live SigNoz instance** — it is best-effort and version-sensitive.
- The **official SigNoz MCP server was not pulled or run** — TraceDelta's own MCP
  interface is validated; the SigNoz-MCP ↔ TraceDelta link is not.
- No real traces/logs/metrics were confirmed flowing into a live SigNoz, and
  TraceDelta's own OTel export into SigNoz was not confirmed end-to-end.
- No live SigNoz screenshots were captured (no browser available in this
  environment; fabricated screenshots were deliberately avoided).

## Why the live stack was not booted (resource safety)

The run was bounded by a hard memory-safety limit and by other workloads that must
not be disturbed.

Observed at validation time:

```
RAM:    total 14Gi | free 1.4Gi | available 4.9Gi (incl. reclaimable cache)
Swap:   total 4.0Gi | used 4.0Gi | free 26Mi          <-- swap essentially exhausted
Disk:   55G free                                        (not the constraint)
Other:  6 long-running containers (researchos-*, up 3 days) sharing this host
Ports:  8000 already in use (remapped signoz-mcp -> 8009 in the overlay)
```

The Foundry-forged SigNoz stack is ClickHouse-backed; realistic steady-state
footprint is ~2–2.5 GiB (ClickHouse dominant), plus the TraceDelta/demo containers.
With ~1.4 GiB truly free and **no swap headroom**, booting ClickHouse would invite
the kernel OOM killer, whose likely target is one of the large-RSS processes —
including the unrelated 3-day `researchos-*` workloads. That violates the stated
safety boundary ("do not stop unrelated containers or processes"), so the stack was
**not started**. Nothing was left running to clean up (only an image was built).

## To run the live stack (on a suitably resourced machine)

Requirements: **≥ 8 GiB free RAM with swap headroom**, Docker + Compose, free host
port 8000 (or use the remapped `8009`).

```bash
make signoz-up      # foundryctl forge + docker compose up (SigNoz stack)
# wait for health: docker compose -f pours/deployment/compose.yaml ps
make stack-up       # demo app + SigNoz MCP + TraceDelta MCP + web (TRACEDELTA_BACKEND=signoz)

# then, to complete live validation:
# - SigNoz UI (http://localhost:8080): confirm checkout-service & payment-service,
#   distributed traces, stripe timeout spans, retries, and the deploy marker;
# - drive the incident:  the loadgen service does this automatically;
# - exercise TraceDelta against live data via MCP:
#     start_investigation → refresh_capsule → verify_claim → drill_down;
# - confirm TraceDelta's own OTel (service.name=tracedelta-mcp) appears in SigNoz;
# - capture screenshots: SigNoz traces, capsule UI, delta/version view, savings view.
```

The deterministic `FixtureSigNoz` backend (default) reproduces the same incident
shape and is the guaranteed demo path when a live SigNoz is not available — this is
the blueprint-sanctioned adapter fallback (§15), not a substitute for live data.

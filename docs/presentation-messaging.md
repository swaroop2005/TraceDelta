# TraceDelta — presentation messaging bank

Use these lines in the pitch deck, demo narration, README, submission, and video.
They are intentionally grouped by purpose. Do not present an estimate as an achieved customer result, and do not claim live-SigNoz validation until it has been completed.

## Core one-liners

> **TraceDelta is the shared evidence-memory layer for AI operations.**

> **Stop paying every AI agent to rediscover your incident.**

> **SigNoz shows what happened in production. TraceDelta makes that evidence reusable by AI agents, safely and cheaply.**

> **Every production investigation should compound rather than restart.**

> **The next agent should receive established evidence and only what changed—not another raw telemetry dump.**

> **TraceDelta turns an investigation into a source-verifiable evidence capsule.**

> **We are not building another AI summary of logs. We are building a reusable, evidence-linked, freshness-aware investigation artifact.**

## Problem framing

> Today, every engineer and AI agent investigating the same incident independently rereads the same logs, traces, and metrics.

> The result is duplicated LLM context, repeated telemetry queries, inconsistent conclusions, and slow incident handoffs.

> Production telemetry is becoming agent context—but it was designed for humans opening dashboards, not many agents running repeated tool loops.

> The missing layer is not another dashboard. It is shared, trustworthy memory between a telemetry query and the next operational decision.

> A chat transcript is not institutional memory. It is private, stale, and difficult to verify.

## Product explanation

> TraceDelta sits between AI agents and SigNoz.

> The first investigation creates a versioned evidence capsule: scope, verified facts, hypotheses, unknowns, source references, freshness, and next safe actions.

> When the next agent joins, TraceDelta returns the capsule plus a delta—only the material evidence that changed since the previous version.

> Every material fact routes back to a trace, span, log, metric query, dashboard, or alert in SigNoz.

> The capsule never replaces telemetry. It is a route back to telemetry.

> We cache facts with provenance and freshness—not merely text responses.

## Trust and responsible-AI lines

> Evidence before narrative.

> A smaller but honestly bounded capsule is more useful than a polished, unverifiable root-cause story.

> TraceDelta separates observed facts, correlations, hypotheses, and known unknowns.

> Correlation is not causation—and the product makes that visible.

> If SigNoz is unavailable, TraceDelta shows the last known state as stale. It does not invent an update.

> Every claim is inspectable. Every conclusion is challengeable.

> Raw production evidence is never the default response; scoped drill-down is always available when verification matters.

> TraceDelta is read-only by design in the MVP. It helps operators reason safely before anyone changes production.

## SigNoz and hackathon framing

> We are not only observing an application with SigNoz. We are observing the agents that investigate that application with SigNoz.

> SigNoz provides the production evidence—traces, logs, metrics, services, dashboards, and alerts. TraceDelta compiles that evidence into reusable context for agents.

> TraceDelta closes the loop: SigNoz supplies the evidence, TraceDelta creates and reuses capsules, and TraceDelta emits its own OpenTelemetry signals back into SigNoz.

> This is agent-native observability: seeing both the production system and the cost, behavior, and evidence use of the agents operating on it.

> The project uses Foundry to deploy SigNoz and its MCP capability, then runs TraceDelta as a companion MCP service.

> Track fit: an SRE-copilot workflow built on SigNoz MCP, with end-to-end observability of the investigating agents themselves.

## Payment-incident demo story

> A payment provider begins timing out. Checkout starts returning 502s. Retries rise. A deployment happened shortly before the spike.

> A normal AI assistant might say, “the deployment caused the outage.” TraceDelta refuses to overclaim.

> It says: checkout failures rose; payment timeout spans dominate the failed traces; retries increased; the deployment preceded the spike; causality is still unproven.

> Then it gives the safest next verification step: compare request behavior before and after the deployment.

> The second agent does not restart the investigation. It receives the verified capsule and only the latest delta: retries increased, timeouts remain high, and no new failure signature has appeared.

> It can still drill into the exact trace and verify every claim.

## Money and business framing

> AI operations should be measured in avoided work, not model cleverness.

> Token savings matter, but the larger business outcome is fewer duplicated investigations, faster incident handoffs, and auditable AI decisions.

> TraceDelta makes the cost of operational context visible: source bytes examined, response size returned, reuse, and duplicate queries avoided.

> We label savings as estimates unless they are backed by customer-specific provider billing data.

> The long-term business is not a cache. It is the operational memory system for companies running humans and AI agents together.

## Slide-by-slide copy

### Slide 1 — Hook

**Stop paying every AI agent to rediscover your incident.**

Subheading: TraceDelta is a shared, source-verifiable evidence-memory layer for AI operations over SigNoz.

### Slide 2 — Problem

When an incident happens, every engineer and agent asks SigNoz similar questions, receives overlapping raw telemetry, and builds a separate explanation.

**Cost:** duplicated LLM context, repeated query work, slow handoffs, inconsistent conclusions.

### Slide 3 — Solution

The first investigation becomes a versioned evidence capsule. The next agent gets the capsule plus only the material delta.

### Slide 4 — How it works

```text
AI client → TraceDelta MCP → SigNoz MCP / APIs → production telemetry
                  ↓
  capsule store: facts • sources • freshness • deltas • policy
```

### Slide 5 — Demo

Checkout failures rise because payment-provider timeouts dominate failed traces. TraceDelta proves the observed facts, names the uncertainty, and avoids falsely blaming the deployment.

### Slide 6 — Why SigNoz

SigNoz provides the unified evidence: traces, metrics, logs, dashboards, alerts, services, and OpenTelemetry-native instrumentation. TraceDelta sends its own agent-operation telemetry back into SigNoz.

### Slide 7 — Impact

Shared evidence means less repeated context, less duplicate telemetry work, faster handoff, and safer AI-assisted operations.

### Slide 8 — Vision

**Every production investigation should compound rather than restart.**

## 60-second verbal pitch

“AI agents are becoming part of incident response, but every agent still starts from zero. It queries the same SigNoz logs, traces, and metrics, reads huge raw payloads, and produces a private chat history. That wastes context, money, and time.

TraceDelta is a shared evidence-memory layer on top of SigNoz. The first agent investigating an incident creates a source-linked evidence capsule: what changed, which services are affected, the exact traces and logs supporting each fact, what remains unknown, and when it was last verified.

When another agent joins, it does not reread the incident. It receives that capsule and only the delta since the last version. In our payment demo, TraceDelta sees checkout 502s, payment timeouts, and rising retries—but it does not falsely blame a nearby deployment. It labels that as correlation and recommends the next verification step.

SigNoz gives TraceDelta the production evidence; TraceDelta makes that evidence reusable and emits its own agent-operation telemetry back into SigNoz. That is agent-native observability: seeing the system and the agents investigating it.”

## Now validated — claims you CAN make

Live validation against self-hosted SigNoz v0.134.0 is complete (see
`docs/validation.md`, `docs/live-evidence/`):

- “TraceDelta was validated against a live, self-hosted SigNoz deployment installed by Foundry — not SigNoz Cloud.”
- “TraceDelta’s investigation flow ran on real SigNoz data through its REST adapter (create → reuse → delta → verify → drill → savings).”
- “The official SigNoz MCP server, installed by Foundry, was live-validated (MCP initialize handshake).”
- “TraceDelta emits its own OpenTelemetry back into SigNoz (its spans appear as a service in the same instance).”

## Claims to keep honest (do NOT overstate)

- Do NOT say “Customers save exactly X% or $Y.” Token/monetary figures are labelled **estimates**; the direct proxies are duplicate queries avoided and source-vs-response byte compression (~20–30× in the demo).
- Do NOT say “TraceDelta finds root cause automatically” — it grounds facts and makes uncertainty explicit; it labels deploy correlation as *not* causation.
- Do NOT say “TraceDelta prevents all data leaks” — it redacts secret-like values before storage/display and is read-only.
- The **TraceDelta web-UI screenshots are fixture-backed** (honestly documented); the live-SigNoz path was validated via the REST adapter / MCP, not via the web UI. Do not present the capsule UI shots as live-capsule screenshots.

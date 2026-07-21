#!/usr/bin/env python3
"""End-to-end TraceDelta demo — two agents investigate one incident.

Proves the MVP promise: the second agent receives shared evidence and a change-
only delta, consumes far less context, and can still reach the exact source.
Runs against the deterministic fixture backend, so it needs no live SigNoz, and
writes to the same SQLite the web UI reads (TRACEDELTA_DB, default tracedelta.db).

    uv run python scripts/demo.py
"""

from __future__ import annotations

import json
import os
import textwrap

from tracedelta.db import Store
from tracedelta.identity import Scope
from tracedelta.models import ClaimType
from tracedelta.service import TraceDeltaService
from tracedelta.signoz.fixture import FixtureSigNoz

INCIDENT_START = 1_784_710_800  # 2026-07-22T09:00:00Z


def rule(t):
    print("\n" + "=" * 78 + f"\n  {t}\n" + "=" * 78)


def main():
    db = os.getenv("TRACEDELTA_DB", "tracedelta.db")
    svc = TraceDeltaService(store=Store(db), backend=FixtureSigNoz())

    scope = Scope.build(
        environment="production",
        services=["checkout-service", "payment-service"],
        symptom_kind="error-rate",
        symptom_signature="HTTP_502:checkout",
        start=INCIDENT_START,
        end=INCIDENT_START + 1800,
        question="Why are checkout failures rising in production?",
    )

    rule("1. Agent A: start_investigation")
    a = svc.start_investigation(scope, consumer="agent-A(claude-code)",
                                as_of=INCIDENT_START + 15 * 60)
    cap = a["capsule"]
    print(f"status={a['status']}  capsule={cap['capsule_id']}  v{cap['version']}")
    print(f"situation: {cap['situation']}")
    for t in [ClaimType.OBSERVED_FACT, ClaimType.COMPARISON, ClaimType.CORRELATION,
              ClaimType.HYPOTHESIS, ClaimType.KNOWN_UNKNOWN, ClaimType.ACTION_CANDIDATE]:
        for c in cap["claims"].get(t.value, []):
            print(f"  [{t.value:16}] {textwrap.shorten(c['statement'], 100)}")

    rule("2. Agent B: same question -> capsule REUSED (no re-query)")
    b = svc.start_investigation(scope, consumer="agent-B(codex)")
    print(f"status={b['status']}  reason={b['reason']}")
    print(f"hint: {b['hint']}")

    rule("3. Agent B: refresh_capsule -> change-only DELTA")
    d = svc.refresh_capsule(capsule_id=cap["capsule_id"], consumer="agent-B(codex)")
    print(f"Δ v{d['from_version']}→v{d['to_version']}: {d['summary']}")
    for c in d["changes"]:
        print(f"  <{c['op']}> {textwrap.shorten(c['statement'], 90)}")
        if c["detail"]:
            print(f"         ↳ {c['detail']}")
    print(f"  ({d['unchanged_count']} claims unchanged)")

    rule("4. Agent B: verify_claim against SigNoz source")
    v1 = svc.store.get_capsule(cap["capsule_id"])
    fact = next(c for c in v1.claims if c.claim_type == ClaimType.OBSERVED_FACT.value)
    v = svc.verify_claim(cap["capsule_id"], fact.id, consumer="agent-B(codex)")
    print(f"claim: {fact.statement}")
    print(f"verdict: {v['verdict']}")
    for e in v["supporting_evidence"]:
        print(f"  ✔ {e['kind']} {e['ref_id']}  fp={e['query_fingerprint']}")
        print(f"     {textwrap.shorten(e['excerpt'], 110)}")

    rule("5. Agent B: drill_down -> bounded RAW evidence (redacted)")
    evs = svc.store.evidence_for_capsule(cap["capsule_id"])
    trace_ev = next((e for e in evs if e.kind == "trace" and len(e.ref_id) == 32),
                    next(e for e in evs if e.kind == "trace"))
    dd = svc.drill_down(cap["capsule_id"], trace_ev.id, consumer="agent-B(codex)")
    print(f"redactions applied: {dd['redactions_applied']}   source bytes: {dd['estimated_source_bytes']:,}")
    print(textwrap.indent(dd["body"], "  "))

    rule("6. report_savings")
    s = svc.report_savings()["savings"]
    print(json.dumps(s, indent=2))

    print("\nOpen the web workspace to inspect visually:  uv run tracedelta-web  (http://127.0.0.1:8700)\n")


if __name__ == "__main__":
    main()

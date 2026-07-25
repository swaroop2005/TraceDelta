#!/usr/bin/env python3
"""Live end-to-end flow against a real self-hosted SigNoz (REST adapter).

Run inside the tracedelta-mcp container (which has OTEL_EXPORTER_OTLP_ENDPOINT set),
so TraceDelta's own OpenTelemetry is exported to the self-hosted SigNoz collector.
SIGNOZ_URL / SIGNOZ_API_KEY select the live backend.
"""
from __future__ import annotations

import os
import time

from tracedelta import otel
from tracedelta.db import Store
from tracedelta.identity import Scope
from tracedelta.models import ClaimType
from tracedelta.service import TraceDeltaService
from tracedelta.signoz.api import SigNozAPI


def main():
    otel.init_telemetry("tracedelta-mcp")  # export our own spans/metrics to SigNoz
    api = SigNozAPI(os.environ["SIGNOZ_URL"], os.environ.get("SIGNOZ_API_KEY", ""))
    svc = TraceDeltaService(store=Store(os.getenv("TRACEDELTA_DB", "/data/live.db")), backend=api)

    now = int(time.time())
    scope = Scope.build(
        environment="production", services=["checkout-service", "payment-service"],
        symptom_kind="error-rate", symptom_signature="HTTP_502:checkout",
        start=now - 1800, end=now, question="Why are checkout failures rising in production?")

    print("== start_investigation (live) ==")
    a = svc.start_investigation(scope, consumer="agent-A", as_of=now)
    print("status:", a["status"])
    cap = a["capsule"]; cid = cap["capsule_id"]
    for t, arr in cap["claims"].items():
        for c in arr:
            print(f"  [{t}] {c['statement'][:95]}")

    print("== reuse ==")
    print(svc.start_investigation(scope, consumer="agent-B")["status"])

    print("== refresh (delta) ==")
    d = svc.refresh_capsule(capsule_id=cid, consumer="agent-B", as_of=now + 30)
    print(d["status"], "-", d.get("summary"))

    print("== verify_claim ==")
    v1 = svc.store.get_capsule(cid)
    fact = next(c for c in v1.claims if c.claim_type == ClaimType.OBSERVED_FACT.value)
    v = svc.verify_claim(cid, fact.id, consumer="agent-B")
    print("verdict:", v["verdict"])
    for e in v["supporting_evidence"][:3]:
        print(f"   {e['kind']} {e['ref_id'][:40]} fp={e['query_fingerprint']}")

    print("== drill_down (live trace) ==")
    tev = next((e for e in svc.store.evidence_for_capsule(cid) if e.kind == "trace"
                and not e.ref_id.startswith("sig:")), None)
    if tev:
        dd = svc.drill_down(cid, tev.id, consumer="agent-B")
        print("bytes:", dd.get("estimated_source_bytes"), "link:", dd.get("deep_link"))
        print("  " + (dd.get("body", "")[:200].replace("\n", "\n  ")))

    print("== report_savings ==")
    print(svc.report_savings()["savings"])

    # flush OTel exporters before exit
    from opentelemetry import metrics, trace
    try:
        trace.get_tracer_provider().force_flush(); trace.get_tracer_provider().shutdown()
    except Exception:
        pass
    try:
        metrics.get_meter_provider().force_flush(); metrics.get_meter_provider().shutdown()
    except Exception:
        pass
    print("OTEL flushed.")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Generate docs/sample_capsule.json from a fresh investigation."""

from __future__ import annotations

import json
import os
from pathlib import Path

from tracedelta.db import Store
from tracedelta.identity import Scope
from tracedelta.service import TraceDeltaService
from tracedelta.signoz.fixture import FixtureSigNoz

INCIDENT_START = 1_784_710_800  # 2026-07-22T09:00:00Z


def main():
    svc = TraceDeltaService(store=Store(os.getenv("TRACEDELTA_DB", ":memory:")),
                            backend=FixtureSigNoz())
    scope = Scope.build(
        environment="production",
        services=["checkout-service", "payment-service"],
        symptom_kind="error-rate", symptom_signature="HTTP_502:checkout",
        start=INCIDENT_START, end=INCIDENT_START + 1800,
        question="Why are checkout failures rising in production?",
    )
    r = svc.start_investigation(scope, consumer="agent-A", as_of=INCIDENT_START + 15 * 60)
    out = Path(__file__).parent.parent / "docs" / "sample_capsule.json"
    out.write_text(json.dumps(r["capsule"], indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()

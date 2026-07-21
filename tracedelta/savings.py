"""Savings ledger (blueprint §14.6) — measure value in avoided work.

The ledger records retrieved bytes, response size, tool calls, cache hits,
capsule reuse, and an OPTIONAL model-token estimate. Token counts are clearly
labelled estimates; actual provider invoices remain the source of truth. The
honest headline metric is the direct proxy: source bytes examined vs response
bytes returned, and duplicate source queries avoided on reuse.
"""

from __future__ import annotations

from dataclasses import dataclass

# Rough bytes-per-token for English/JSON telemetry. Labelled as an estimate.
BYTES_PER_TOKEN = 4


def est_tokens(num_bytes: int) -> int:
    return num_bytes // BYTES_PER_TOKEN


@dataclass
class SavingsReport:
    events: int
    investigations: int
    capsule_reuses: int
    refreshes: int
    drilldowns: int
    source_bytes_examined: int
    response_bytes_returned: int
    duplicate_queries_avoided: int
    est_tokens_saved: int  # labelled estimate

    @property
    def compression_ratio(self) -> float:
        if self.response_bytes_returned == 0:
            return 0.0
        return round(self.source_bytes_examined / self.response_bytes_returned, 1)

    def to_dict(self) -> dict:
        return {
            "events": self.events,
            "investigations": self.investigations,
            "capsule_reuses": self.capsule_reuses,
            "refreshes": self.refreshes,
            "drilldowns": self.drilldowns,
            "source_bytes_examined": self.source_bytes_examined,
            "response_bytes_returned": self.response_bytes_returned,
            "context_compression_ratio": self.compression_ratio,
            "duplicate_queries_avoided": self.duplicate_queries_avoided,
            "est_tokens_saved": self.est_tokens_saved,
            "_note": "token counts are ESTIMATES; provider invoices are the billing source of truth",
        }


def aggregate(store, since: int = 0) -> SavingsReport:
    rows = store.savings_rows(since)
    invs = set()
    reuses = refreshes = drilldowns = 0
    src = resp = dupq = toks = 0
    for r in rows:
        invs.add(r["investigation_id"])
        ev = r["event"]
        if ev == "reuse":
            reuses += 1
        elif ev == "refresh":
            refreshes += 1
        elif ev == "drilldown":
            drilldowns += 1
        src += r["source_bytes"]
        resp += r["response_bytes"]
        dupq += r["duplicate_queries_avoided"]
        toks += r["est_tokens_saved"]
    return SavingsReport(
        events=len(rows),
        investigations=len(invs),
        capsule_reuses=reuses,
        refreshes=refreshes,
        drilldowns=drilldowns,
        source_bytes_examined=src,
        response_bytes_returned=resp,
        duplicate_queries_avoided=dupq,
        est_tokens_saved=toks,
    )

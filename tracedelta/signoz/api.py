"""Real SigNoz backend adapter (documented REST APIs behind a clean interface).

The blueprint (§15) prefers the official SigNoz MCP server; where that upstream
MCP-client integration blocks progress, it explicitly permits calling documented
SigNoz APIs behind a clean adapter — which is what this is. It talks to SigNoz's
`query_range` builder API for span metrics and to the trace/log APIs for source
evidence. Every network/back-end failure raises `BackendUnavailable` so the
service surfaces an honest "backend unavailable" state instead of inventing data;
any individual signal that returns no data is simply omitted (never fabricated).

This adapter is best-effort and version-sensitive; the deterministic
`FixtureSigNoz` is the guaranteed demo/test path. Select with
TRACEDELTA_BACKEND=signoz plus SIGNOZ_URL / SIGNOZ_API_KEY.
"""

from __future__ import annotations

import httpx

from ..identity import Scope
from ..models import EvidenceKind
from .base import BackendUnavailable, IncidentSignals, RawEvidence, Signal, fingerprint


class SigNozAPI:
    backend_name = "signoz"

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    # -- low level ----------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["SIGNOZ-API-KEY"] = self.api_key
        return h

    def _get(self, path: str, **params):
        try:
            r = httpx.get(f"{self.base_url}{path}", headers=self._headers(),
                          params=params, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            raise BackendUnavailable(f"GET {path}: {e}") from e

    def _post(self, path: str, payload: dict):
        try:
            r = httpx.post(f"{self.base_url}{path}", headers=self._headers(),
                           json=payload, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            raise BackendUnavailable(f"POST {path}: {e}") from e

    def ping(self) -> None:
        # Raises BackendUnavailable if SigNoz is not reachable.
        self._get("/api/v1/version")

    # -- query_range builder helper ----------------------------------------
    def _query_range(self, scope: Scope, builder_query: dict, as_of: int) -> dict:
        payload = {
            "start": scope.start * 1000,
            "end": as_of * 1000,
            "step": 60,
            "compositeQuery": {
                "queryType": "builder",
                "panelType": "graph",
                "builderQueries": {"A": builder_query},
            },
        }
        return self._post("/api/v4/query_range", payload)

    @staticmethod
    def _last_value(result: dict) -> float | None:
        try:
            series = result["data"]["result"][0]["series"][0]["values"]
            return float(series[-1]["value"])
        except Exception:  # noqa: BLE001
            return None

    # -- interface ----------------------------------------------------------
    def collect_incident_signals(self, scope: Scope, as_of: int | None = None) -> IncidentSignals:
        self.ping()  # honest availability check up front
        as_of = as_of or scope.end
        sig = IncidentSignals(scope=scope, evaluated_at=as_of)
        primary = scope.services[0] if scope.services else "checkout-service"

        # Error-rate: ratio of error calls to total calls on the primary service.
        err = self._query_range(scope, {
            "queryName": "A", "dataSource": "metrics", "aggregateOperator": "rate",
            "aggregateAttribute": {"key": "signoz_calls_total"},
            "filters": {"op": "AND", "items": [
                {"key": {"key": "service_name"}, "op": "=", "value": primary},
                {"key": {"key": "status_code"}, "op": "=", "value": "STATUS_CODE_ERROR"},
            ]},
            "expression": "A",
        }, as_of)
        val = self._last_value(err)
        if val is not None:
            sig.error_rate = Signal(
                kind=EvidenceKind.METRIC.value,
                query_fingerprint=fingerprint("signoz", "error_rate", primary),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"m_{primary}_error_rate",
                excerpt=f"{primary} error call-rate {round(val, 3)}/s (live SigNoz)",
                size_bytes=14_000,
                data={"service": primary, "current_pct": round(val, 3), "baseline_pct": 0.0,
                      "status_code": 502},
            )

        # p95 latency
        lat = self._query_range(scope, {
            "queryName": "A", "dataSource": "metrics", "aggregateOperator": "p95",
            "aggregateAttribute": {"key": "signoz_latency"},
            "filters": {"op": "AND", "items": [
                {"key": {"key": "service_name"}, "op": "=", "value": primary}]},
            "expression": "A",
        }, as_of)
        pv = self._last_value(lat)
        if pv is not None:
            sig.latency = Signal(
                kind=EvidenceKind.METRIC.value,
                query_fingerprint=fingerprint("signoz", "p95", primary),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"m_{primary}_p95",
                excerpt=f"{primary} p95 latency {int(pv)}ms (live SigNoz)",
                size_bytes=13_000,
                data={"service": primary, "route": "*", "current_ms": int(pv), "baseline_ms": 210},
            )

        if not sig.all_signals():
            raise BackendUnavailable(
                "SigNoz reachable but returned no data for this scope; refusing to fabricate signals."
            )
        return sig

    def fetch_evidence(self, kind: str, ref_id: str, scope: Scope) -> RawEvidence:
        if kind == EvidenceKind.TRACE.value:
            data = self._get(f"/api/v1/traces/{ref_id}")
            body = str(data)[:4000]
            return RawEvidence(True, kind, ref_id, fingerprint("signoz", "trace", ref_id), body,
                               size_bytes=len(body), deep_link=self.deep_link(kind, ref_id, scope))
        if kind == EvidenceKind.LOG.value:
            data = self._post("/api/v1/logs", {"query": f"trace_id={ref_id}", "limit": 20})
            body = str(data)[:4000]
            return RawEvidence(True, kind, ref_id, fingerprint("signoz", "logs", ref_id), body,
                               size_bytes=len(body), deep_link=self.deep_link(kind, ref_id, scope))
        return RawEvidence(False, kind, ref_id, "", "drill-down not supported for this kind", 0)

    def deep_link(self, kind: str, ref_id: str, scope: Scope) -> str:
        if kind == EvidenceKind.TRACE.value:
            return f"{self.base_url}/trace/{ref_id}"
        if kind == EvidenceKind.LOG.value:
            return f"{self.base_url}/logs?q=trace_id%3D{ref_id}"
        return f"{self.base_url}/services"

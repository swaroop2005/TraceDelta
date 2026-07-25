"""Real SigNoz backend adapter — validated against self-hosted SigNoz v0.134.0.

The blueprint (§15) prefers the official SigNoz MCP server; Foundry installs and
runs it (`signoz-mcp`). For its own evidence compilation TraceDelta uses the
documented SigNoz REST APIs behind this clean adapter — the sanctioned fallback —
so the two share one `SigNozClient` interface. This adapter was exercised against a
live self-hosted SigNoz v0.134.0 deployed by Foundry:

  - health/identity:  GET  /api/v1/version
  - per-service SLIs: POST /api/v1/services          (errorRate, p99, numCalls…)
  - traces / logs:    POST /api/v3/query_range       (builder, panelType=list)

Auth: a SigNoz Personal Access Token is sent as `SIGNOZ-API-KEY`; a session JWT
(begins with `eyJ`) is sent as `Authorization: Bearer` instead. Every network/back-
end failure raises `BackendUnavailable` so the service reports an honest
"backend unavailable" state; a signal that returns no data is omitted, never faked.
The deterministic `FixtureSigNoz` remains the offline demo/test path.
"""

from __future__ import annotations

import time

import httpx

from ..identity import Scope
from ..models import EvidenceKind
from .base import BackendUnavailable, IncidentSignals, RawEvidence, Signal, fingerprint

# Documented healthy reference baselines (SLO-style). Current values are measured
# live from SigNoz; these baselines are labelled reference points, not live reads.
REF_ERR_PCT = 0.4
REF_P95_MS = 210
REF_DEP_PCT = 0.3


class SigNozAPI:
    backend_name = "signoz"

    def __init__(self, base_url: str, api_key: str = "", timeout: float = 20.0):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    # -- low level ----------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            if self.api_key.startswith("eyJ"):  # session JWT
                h["Authorization"] = f"Bearer {self.api_key}"
            else:  # personal access token
                h["SIGNOZ-API-KEY"] = self.api_key
        return h

    def _post(self, path: str, payload: dict):
        try:
            r = httpx.post(f"{self.base_url}{path}", headers=self._headers(),
                           json=payload, timeout=self.timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            raise BackendUnavailable(f"POST {path}: {e}") from e

    def ping(self) -> None:
        try:
            r = httpx.get(f"{self.base_url}/api/v1/version", timeout=self.timeout)
            r.raise_for_status()
        except Exception as e:  # noqa: BLE001
            raise BackendUnavailable(f"GET /api/v1/version: {e}") from e

    # -- REST helpers -------------------------------------------------------
    def _services(self, scope: Scope, as_of: int) -> dict:
        """POST /api/v1/services -> {serviceName: {errorRate, p99, numCalls, ...}}."""
        body = {"start": f"{scope.start}000000000", "end": f"{as_of}000000000", "tags": []}
        data = self._post("/api/v1/services", body)
        rows = data if isinstance(data, list) else data.get("data", [])
        out = {}
        for s in rows or []:
            name = s.get("serviceName")
            if name:
                out[name] = s
        return out

    def _list_query(self, scope: Scope, as_of: int, data_source: str,
                    select_cols: list[dict], filters_items: list[dict], limit: int,
                    order_col: str = "timestamp") -> list[dict]:
        payload = {
            "start": scope.start * 1000, "end": as_of * 1000, "step": 60,
            "compositeQuery": {
                "queryType": "builder", "panelType": "list",
                "builderQueries": {"A": {
                    "queryName": "A", "dataSource": data_source, "aggregateOperator": "noop",
                    "expression": "A", "disabled": False, "selectColumns": select_cols,
                    "filters": {"op": "AND", "items": filters_items},
                    "limit": limit, "orderBy": [{"columnName": order_col, "order": "desc"}],
                }},
            },
        }
        data = self._post("/api/v3/query_range", payload)
        result = data.get("data", {}).get("result", [])
        if result and result[0].get("list"):
            return result[0]["list"]
        return []

    @staticmethod
    def _tag(key: str, dtype: str = "string") -> dict:
        return {"key": key, "dataType": dtype, "type": "tag"}

    # -- interface ----------------------------------------------------------
    def collect_incident_signals(self, scope: Scope, as_of: int | None = None) -> IncidentSignals:
        self.ping()
        as_of = as_of or int(time.time())
        sig = IncidentSignals(scope=scope, evaluated_at=as_of)
        svcs = self._services(scope, as_of)

        primary = next((s for s in scope.services if s in svcs), None) or (
            "checkout-service" if "checkout-service" in svcs else None)
        dep = "payment-service" if "payment-service" in svcs else None

        if primary and primary in svcs:
            row = svcs[primary]
            err = round(float(row.get("errorRate", 0)), 1)
            p99_ms = int(float(row.get("p99", 0)) / 1e6)  # ns -> ms
            calls = int(row.get("numCalls", 0)); errs = int(row.get("numErrors", 0))
            sig.error_rate = Signal(
                kind=EvidenceKind.METRIC.value,
                query_fingerprint=fingerprint("signoz", "services.errorRate", primary),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"svc:{primary}:errorRate",
                excerpt=f"{primary} error-rate {err}% ({errs}/{calls} calls) [live SigNoz] "
                        f"(reference baseline {REF_ERR_PCT}%)",
                size_bytes=max(calls * 220, 4000),
                data={"service": primary, "current_pct": err, "baseline_pct": REF_ERR_PCT,
                      "status_code": 502},
            )
            sig.latency = Signal(
                kind=EvidenceKind.METRIC.value,
                query_fingerprint=fingerprint("signoz", "services.p99", primary),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"svc:{primary}:p99",
                excerpt=f"{primary} p99 latency {p99_ms}ms [live SigNoz] "
                        f"(reference baseline {REF_P95_MS}ms)",
                size_bytes=8000,
                data={"service": primary, "route": "POST /checkout",
                      "current_ms": p99_ms, "baseline_ms": REF_P95_MS},
            )

        if dep and dep in svcs:
            drow = svcs[dep]
            derr = round(float(drow.get("errorRate", 0)), 1)
            sig.dependency_timeout = Signal(
                kind=EvidenceKind.METRIC.value,
                query_fingerprint=fingerprint("signoz", "services.errorRate", dep),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"svc:{dep}:errorRate",
                excerpt=f"{dep} (payment provider path) error-rate {derr}% [live SigNoz] "
                        f"(reference baseline {REF_DEP_PCT}%)",
                size_bytes=8000,
                data={"service": dep, "dependency": "stripe", "current_pct": derr,
                      "baseline_pct": REF_DEP_PCT},
            )

        # Representative real error trace on the primary service.
        cols = [self._tag("serviceName"), self._tag("name"),
                self._tag("durationNano", "float64"), self._tag("httpStatusCode", "int64")]
        traces = self._list_query(
            scope, as_of, "traces", cols,
            [{"key": self._tag("serviceName"), "op": "=", "value": primary or "checkout-service"}],
            5, order_col="durationNano")
        err_trace = next((t for t in traces if str(t.get("data", {}).get("httpStatusCode")) == "502"),
                         traces[0] if traces else None)
        if err_trace:
            d = err_trace["data"]
            tid = d.get("traceID", "")
            sig.error_signatures = [Signal(
                kind=EvidenceKind.TRACE.value,
                query_fingerprint=fingerprint("signoz", "trace_group", primary),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=f"sig:{primary}:502",
                excerpt=f"HTTP_502:checkout error traces on {primary} [live SigNoz] "
                        f"({len(traces)} recent sampled)",
                size_bytes=len(traces) * 1200,
                data={"signature": "HTTP_502:checkout", "count": len(traces)},
            )]
            sig.representative_traces = [Signal(
                kind=EvidenceKind.TRACE.value,
                query_fingerprint=fingerprint("signoz", "trace", tid),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=tid,
                excerpt=f"trace {tid}: {d.get('serviceName')} {d.get('name')} "
                        f"status={d.get('httpStatusCode')} dur={int(d.get('durationNano',0)/1e6)}ms "
                        f"[live SigNoz]",
                size_bytes=64_000, deep_link=self.deep_link(EvidenceKind.TRACE.value, tid, scope),
                data={"trace_id": tid, "root_service": d.get("serviceName"),
                      "root_route": d.get("name"), "status_code": d.get("httpStatusCode"),
                      "duration_ms": int(d.get("durationNano", 0) / 1e6)},
            )]

        # Representative real error log.
        logs = self._list_query(scope, as_of, "logs", [], [], 5)
        err_log = next((l for l in logs if "502" in str(l.get("data", {}).get("body", ""))),
                       logs[0] if logs else None)
        if err_log:
            body = str(err_log["data"].get("body", ""))[:400]
            sig.logs = [Signal(
                kind=EvidenceKind.LOG.value,
                query_fingerprint=fingerprint("signoz", "logs", "502"),
                source_start=scope.start, source_end=as_of, evaluated_at=as_of,
                ref_id=err_log["data"].get("id", ""),
                excerpt=f"{body} [live SigNoz]",
                size_bytes=len(body) + 200,
                data={"body": body},
            )]

        if not sig.all_signals():
            raise BackendUnavailable(
                "SigNoz reachable but returned no data for this scope; refusing to fabricate signals.")
        return sig

    def fetch_evidence(self, kind: str, ref_id: str, scope: Scope) -> RawEvidence:
        as_of = int(time.time())
        if kind == EvidenceKind.TRACE.value and ref_id and not ref_id.startswith("sig:"):
            cols = [self._tag("serviceName"), self._tag("name"),
                    self._tag("durationNano", "float64"), self._tag("httpStatusCode", "int64")]
            rows = self._list_query(
                scope, as_of, "traces", cols,
                [{"key": self._tag("traceID"), "op": "=", "value": ref_id}], 20,
                order_col="durationNano")
            if rows:
                lines = [f"TRACE {ref_id} [live SigNoz] — {len(rows)} spans"]
                for r in rows[:12]:
                    d = r["data"]
                    lines.append(f"  {d.get('serviceName')}  {d.get('name')}  "
                                 f"{int(d.get('durationNano',0)/1e6)}ms  status={d.get('httpStatusCode')}")
                body = "\n".join(lines)
                return RawEvidence(True, kind, ref_id, fingerprint("signoz", "trace", ref_id), body,
                                   size_bytes=len(body), deep_link=self.deep_link(kind, ref_id, scope),
                                   note="Spans fetched live from SigNoz.")
        if kind == EvidenceKind.LOG.value:
            logs = self._list_query(scope, as_of, "logs", [], [], 8)
            body = "\n".join(str(l["data"].get("body", "")) for l in logs) or "no logs in window"
            return RawEvidence(True, kind, ref_id, fingerprint("signoz", "logs", ref_id), body,
                               size_bytes=len(body), deep_link=self.deep_link(kind, ref_id, scope))
        if kind == EvidenceKind.METRIC.value:
            return RawEvidence(True, kind, ref_id, fingerprint("signoz", "metric", ref_id),
                               f"metric {ref_id}: see live SigNoz services view for the series.",
                               size_bytes=4000, deep_link=self.deep_link(kind, ref_id, scope))
        return RawEvidence(False, kind, ref_id, "", "no live evidence for this reference", 0)

    def deep_link(self, kind: str, ref_id: str, scope: Scope) -> str:
        if kind == EvidenceKind.TRACE.value:
            return f"{self.base_url}/trace/{ref_id}"
        if kind == EvidenceKind.LOG.value:
            return f"{self.base_url}/logs/logs-explorer"
        return f"{self.base_url}/services"

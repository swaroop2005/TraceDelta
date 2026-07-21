"""Deterministic fixture backend — the payment/checkout incident.

Reproduces the blueprint demo without a running SigNoz: checkout 502s rise,
payment-provider timeout spans dominate failed checkouts, retries climb, and a
deployment marker exists shortly before the failure (correlation only — the
compiler must NOT claim causality).

Signal intensity is a deterministic function of `as_of - scope.start` (minutes
into the incident), so a refresh at a later `as_of` returns evolved numbers
(retries up, timeout still high, no new error signature) and the delta engine
has something real to diff. No wall-clock, no randomness — tests are stable.
"""

from __future__ import annotations

from ..identity import Scope
from ..models import EvidenceKind
from .base import IncidentSignals, RawEvidence, Signal, fingerprint

# A fixed, correlated-but-not-causal deployment shortly before the failures.
DEPLOY_VERSION = "checkout-service@v2.4.1"
DEPLOY_LEAD_SECONDS = 360  # deploy landed 6 min before the window start
REP_TRACE_ID = "4f1a9c2b7e0d5a6f3b8c1d2e4a5b6c7d"
REP_SPAN_ID = "a1b2c3d4e5f60718"


def _minutes_in(scope: Scope, as_of: int) -> int:
    return max(0, (as_of - scope.start) // 60)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class FixtureSigNoz:
    backend_name = "signoz"  # presents as signoz-shaped evidence; source is a fixture

    def collect_incident_signals(self, scope: Scope, as_of: int | None = None) -> IncidentSignals:
        as_of = as_of if as_of is not None else scope.end
        m = _minutes_in(scope, as_of)
        s0, s1 = scope.start, scope.end

        sig = IncidentSignals(scope=scope, evaluated_at=as_of)

        # 1. Active alerts / service health (cheapest, highest-information first)
        sig.alerts = [
            Signal(
                kind=EvidenceKind.ALERT.value,
                query_fingerprint=fingerprint("alerts", scope.environment, "checkout-service"),
                source_start=s0, source_end=s1, evaluated_at=as_of,
                ref_id="alert_checkout_5xx",
                excerpt="FIRING: checkout-service 5xx ratio > 5% (threshold 1%) for 8m",
                size_bytes=2_400,
                data={"state": "firing", "rule": "checkout-service 5xx ratio", "for_minutes": 8},
            )
        ]

        # 2. Error-rate aggregate by service
        err_now = round(_clamp(0.4 + m * 0.58, 0.4, 9.6), 1)
        sig.error_rate = Signal(
            kind=EvidenceKind.METRIC.value,
            query_fingerprint=fingerprint("error_rate", "checkout-service", "HTTP_502"),
            source_start=s0, source_end=s1, evaluated_at=as_of,
            ref_id="m_checkout_error_rate",
            excerpt=f"checkout-service 502 error-rate {err_now}% (baseline 0.4%)",
            size_bytes=14_800,
            data={"service": "checkout-service", "current_pct": err_now, "baseline_pct": 0.4,
                  "status_code": 502},
        )

        # 3. Latency p95
        p95 = int(_clamp(210 + m * 260, 210, 4400))
        sig.latency = Signal(
            kind=EvidenceKind.METRIC.value,
            query_fingerprint=fingerprint("latency_p95", "checkout-service", "/checkout"),
            source_start=s0, source_end=s1, evaluated_at=as_of,
            ref_id="m_checkout_p95",
            excerpt=f"checkout-service POST /checkout p95 {p95}ms (baseline 210ms)",
            size_bytes=13_200,
            data={"service": "checkout-service", "route": "POST /checkout",
                  "current_ms": p95, "baseline_ms": 210},
        )

        # 4. Dependency timeout pattern (the dominant failure shape)
        to_now = round(_clamp(2 + m * 1.07, 2.0, 19.5), 1)
        sig.dependency_timeout = Signal(
            kind=EvidenceKind.METRIC.value,
            query_fingerprint=fingerprint("dep_timeout", "payment-service", "stripe"),
            source_start=s0, source_end=s1, evaluated_at=as_of,
            ref_id="m_payment_stripe_timeout",
            excerpt=f"payment-service→stripe timeout spans {to_now}% of charge attempts (baseline 0.3%)",
            size_bytes=16_500,
            data={"service": "payment-service", "dependency": "stripe",
                  "current_pct": to_now, "baseline_pct": 0.3},
        )

        # 5. Retries (climbs materially over the incident — drives the delta)
        retries = int(_clamp(8 + m * 7.6, 8, 250))
        sig.retries = Signal(
            kind=EvidenceKind.METRIC.value,
            query_fingerprint=fingerprint("retries", "payment-service", "charge"),
            source_start=s0, source_end=s1, evaluated_at=as_of,
            ref_id="m_payment_retries",
            excerpt=f"payment-service charge retries {retries}/min (baseline 8/min)",
            size_bytes=9_100,
            data={"service": "payment-service", "current_per_min": retries, "baseline_per_min": 8},
        )

        # 6. Error signature groups — the SAME single signature throughout (no new
        #    signature on refresh; that absence is itself a delta result).
        sig_count = int(_clamp(40 + m * 26, 40, 1200))
        sig.error_signatures = [
            Signal(
                kind=EvidenceKind.TRACE.value,
                query_fingerprint=fingerprint("error_sig", "checkout-service", "502"),
                source_start=s0, source_end=s1, evaluated_at=as_of,
                ref_id="sig_502_stripe_timeout",
                excerpt=(f"HTTP_502:checkout ← payment-service ← stripe.charge timeout "
                         f"({sig_count} traces)"),
                size_bytes=48_000,
                data={"signature": "HTTP_502:checkout/stripe.charge:timeout", "count": sig_count},
            )
        ]

        # 7. One representative trace (bounded; full trace via drill_down)
        sig.representative_traces = [
            Signal(
                kind=EvidenceKind.TRACE.value,
                query_fingerprint=fingerprint("trace", REP_TRACE_ID),
                source_start=s0, source_end=s1, evaluated_at=as_of,
                ref_id=REP_TRACE_ID,
                excerpt=(f"trace {REP_TRACE_ID}: POST /checkout 502 → payment-service POST /charge "
                         f"→ stripe.charge DEADLINE_EXCEEDED after 3 retries (root {p95}ms)"),
                size_bytes=64_000,
                data={"trace_id": REP_TRACE_ID, "root_service": "checkout-service",
                      "root_route": "POST /checkout", "status_code": 502, "duration_ms": p95,
                      "retries": 3, "error_span": "stripe.charge"},
            )
        ]

        # 8. Bounded log excerpt (contains secret-like values to exercise redaction)
        sig.logs = [
            Signal(
                kind=EvidenceKind.LOG.value,
                query_fingerprint=fingerprint("logs", REP_TRACE_ID),
                source_start=s0, source_end=s1, evaluated_at=as_of,
                ref_id=REP_TRACE_ID,
                excerpt=(
                    "ERROR payment-service charge failed trace=%s user=jane.doe@acme.com "
                    "auth=Bearer sk-live_9fJ2kLmNQ7rTz1aB4cD upstream=stripe err=DEADLINE_EXCEEDED "
                    "attempt=3" % REP_TRACE_ID
                ),
                size_bytes=7_800,
                data={"trace_id": REP_TRACE_ID, "level": "ERROR", "service": "payment-service"},
            )
        ]

        # 9. Deployment marker — correlation only, causality NOT established
        sig.deploy = Signal(
            kind=EvidenceKind.DEPLOY.value,
            query_fingerprint=fingerprint("deploy", DEPLOY_VERSION),
            source_start=s0 - DEPLOY_LEAD_SECONDS, source_end=s0, evaluated_at=as_of,
            ref_id=DEPLOY_VERSION,
            excerpt=f"deploy {DEPLOY_VERSION} at T-{DEPLOY_LEAD_SECONDS // 60}m before window start",
            size_bytes=1_600,
            data={"version": DEPLOY_VERSION, "deployed_at": s0 - DEPLOY_LEAD_SECONDS,
                  "service": "checkout-service"},
        )
        return sig

    def fetch_evidence(self, kind: str, ref_id: str, scope: Scope) -> RawEvidence:
        """Bounded raw payload for drill_down / verify_claim."""
        if kind == EvidenceKind.TRACE.value and ref_id == REP_TRACE_ID:
            body = (
                f"TRACE {REP_TRACE_ID}\n"
                f"  span checkout-service POST /checkout  502  4110ms  [root]\n"
                f"    span payment-service POST /charge   error  4080ms\n"
                f"      span stripe.charge (external)      DEADLINE_EXCEEDED  4000ms  attempt=1\n"
                f"      span stripe.charge (external)      DEADLINE_EXCEEDED  4000ms  attempt=2\n"
                f"      span stripe.charge (external)      DEADLINE_EXCEEDED  4000ms  attempt=3\n"
                f"  attributes: user=jane.doe@acme.com auth=Bearer sk-live_9fJ2kLmNQ7rTz1aB4cD"
            )
            return RawEvidence(True, kind, ref_id, fingerprint("trace", ref_id), body,
                               size_bytes=64_000, deep_link=self.deep_link(kind, ref_id, scope),
                               supporting=True, note="Timeout at external stripe.charge, 3 retries.")
        if kind == EvidenceKind.TRACE.value:
            # An error-signature group (not a single trace) — return a bounded summary.
            body = (
                f"ERROR-SIGNATURE GROUP {ref_id}\n"
                f"  pattern: HTTP_502:checkout ← payment-service ← stripe.charge timeout\n"
                f"  representative trace: {REP_TRACE_ID}\n"
                f"  all traces in group share the external stripe.charge DEADLINE_EXCEEDED terminal span."
            )
            return RawEvidence(True, kind, ref_id, fingerprint("error_sig", ref_id), body,
                               size_bytes=48_000, deep_link=self.deep_link(kind, REP_TRACE_ID, scope),
                               supporting=True, note="Single dominant signature; no secondary pattern.")
        if kind == EvidenceKind.LOG.value:
            body = (
                f"2026-07-22T09:14:22Z ERROR payment-service charge failed trace={ref_id} "
                f"user=jane.doe@acme.com auth=Bearer sk-live_9fJ2kLmNQ7rTz1aB4cD "
                f"upstream=stripe err=DEADLINE_EXCEEDED attempt=3"
            )
            return RawEvidence(True, kind, ref_id, fingerprint("logs", ref_id), body,
                               size_bytes=7_800, deep_link=self.deep_link(kind, ref_id, scope),
                               supporting=True)
        if kind == EvidenceKind.METRIC.value:
            body = f"metric series {ref_id}: current well above trailing 30m baseline (see excerpt)."
            return RawEvidence(True, kind, ref_id, fingerprint("metric", ref_id), body,
                               size_bytes=14_000, deep_link=self.deep_link(kind, ref_id, scope))
        if kind == EvidenceKind.DEPLOY.value:
            body = (f"deploy {ref_id}: correlated in time with failure onset. No causal link "
                    f"established — error onset began before deploy fully rolled out on 1/3 pods.")
            return RawEvidence(True, kind, ref_id, fingerprint("deploy", ref_id), body,
                               size_bytes=1_600, supporting=False,
                               note="Counter-evidence: onset predates full rollout.")
        return RawEvidence(False, kind, ref_id, "", "no evidence found for reference", 0)

    def deep_link(self, kind: str, ref_id: str, scope: Scope) -> str:
        base = "http://localhost:3301"
        if kind == EvidenceKind.TRACE.value:
            return f"{base}/trace/{ref_id}"
        if kind == EvidenceKind.LOG.value:
            return f"{base}/logs?trace={ref_id}"
        return f"{base}/services/{'/'.join(scope.services) if scope.services else ''}"

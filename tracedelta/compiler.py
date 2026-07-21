"""Evidence compiler — turns source signals into a capsule.

Rules (blueprint §29.3, §28.2):
- Claims are created only AFTER their evidence references exist.
- Statements are typed (observed fact / comparison / correlation / hypothesis /
  action candidate / known unknown) and never flattened into one confident
  paragraph.
- The deployment marker becomes a *correlation* plus a *known unknown*, never a
  causal claim.
- Excerpts are redacted before they are attached to evidence (before storage).
"""

from __future__ import annotations

from .models import Capsule, CapsuleStatus, Claim, ClaimType, EvidenceKind, EvidenceRef, now
from .redaction import redact
from .signoz.base import IncidentSignals, Signal


def _evidence_from_signal(s: Signal, redaction_enabled: bool) -> EvidenceRef:
    if redaction_enabled:
        r = redact(s.excerpt)
        excerpt, applied = r.text, r.applied
    else:
        excerpt, applied = s.excerpt, []
    return EvidenceRef(
        kind=s.kind,
        source_backend="signoz",
        query_fingerprint=s.query_fingerprint,
        source_start=s.source_start,
        source_end=s.source_end,
        evaluated_at=s.evaluated_at,
        ref_id=s.ref_id,
        excerpt=excerpt,
        redactions_applied=applied,
        size_bytes=s.size_bytes,
        deep_link=s.deep_link,
    )


def compile_capsule(
    signals: IncidentSignals,
    investigation_id: str,
    version: int,
    policy_id: str,
    redaction_enabled: bool = True,
) -> tuple[Capsule, list[EvidenceRef]]:
    ev: dict[str, EvidenceRef] = {}

    def add(sig: Signal | None) -> str | None:
        if sig is None:
            return None
        e = _evidence_from_signal(sig, redaction_enabled)
        ev[e.id] = e
        return e.id

    alert_id = add(signals.alerts[0]) if signals.alerts else None
    err_id = add(signals.error_rate)
    lat_id = add(signals.latency)
    to_id = add(signals.dependency_timeout)
    retry_id = add(signals.retries)
    sigg_id = add(signals.error_signatures[0]) if signals.error_signatures else None
    trace_id = add(signals.representative_traces[0]) if signals.representative_traces else None
    log_id = add(signals.logs[0]) if signals.logs else None
    deploy_id = add(signals.deploy)

    claims: list[Claim] = []

    # Observed fact: checkout error rate
    if signals.error_rate:
        d = signals.error_rate.data
        claims.append(Claim(
            claim_type=ClaimType.OBSERVED_FACT.value,
            statement=(f"checkout-service 502 error-rate is {d['current_pct']}% "
                       f"(baseline {d['baseline_pct']}%)."),
            confidence=0.95,
            evidence_ids=[i for i in (err_id, alert_id) if i],
        ))

    # Comparison: latency p95 multiple of baseline
    if signals.latency:
        d = signals.latency.data
        mult = round(d["current_ms"] / max(d["baseline_ms"], 1), 1)
        claims.append(Claim(
            claim_type=ClaimType.COMPARISON.value,
            statement=(f"POST /checkout p95 latency is {d['current_ms']}ms, "
                       f"{mult}× the {d['baseline_ms']}ms baseline."),
            baseline=f"{d['baseline_ms']}ms (preceding 30m)",
            confidence=0.9,
            evidence_ids=[i for i in (lat_id,) if i],
        ))

    # Observed fact: dependency timeout dominates failed checkouts
    if signals.dependency_timeout:
        d = signals.dependency_timeout.data
        claims.append(Claim(
            claim_type=ClaimType.OBSERVED_FACT.value,
            statement=(f"payment-service→{d['dependency']} timeout spans are {d['current_pct']}% "
                       f"of charge attempts (baseline {d['baseline_pct']}%); they dominate the "
                       f"failed-checkout traces."),
            confidence=0.92,
            evidence_ids=[i for i in (to_id, sigg_id, trace_id, log_id) if i],
        ))

    # Comparison: retries elevated
    if signals.retries:
        d = signals.retries.data
        mult = round(d["current_per_min"] / max(d["baseline_per_min"], 1), 1)
        claims.append(Claim(
            claim_type=ClaimType.COMPARISON.value,
            statement=(f"payment-service charge retries are {d['current_per_min']}/min, "
                       f"{mult}× the {d['baseline_per_min']}/min baseline."),
            baseline=f"{d['baseline_per_min']}/min",
            confidence=0.9,
            evidence_ids=[i for i in (retry_id,) if i],
        ))

    # Hypothesis: slow dependency may explain failures (requires verification)
    if signals.dependency_timeout:
        claims.append(Claim(
            claim_type=ClaimType.HYPOTHESIS.value,
            statement=("The slow/timing-out external payment dependency may explain the rise in "
                       "checkout 502s. This is a plausible explanation, not a confirmed root cause."),
            confidence=0.55,
            evidence_ids=[i for i in (to_id, trace_id) if i],
        ))

    # Correlation (NOT causation): deploy marker
    if signals.deploy:
        d = signals.deploy.data
        claims.append(Claim(
            claim_type=ClaimType.CORRELATION.value,
            statement=(f"Deployment {d['version']} landed shortly before failure onset. Two signals "
                       f"changed together; this correlation does NOT establish causation."),
            confidence=0.5,
            evidence_ids=[i for i in (deploy_id,) if i],
        ))
        # Known unknown: causality unresolved
        claims.append(Claim(
            claim_type=ClaimType.KNOWN_UNKNOWN.value,
            statement=("Whether the deployment caused the incident is NOT established: error onset "
                       "may predate full rollout, and the dominant failure is an external dependency "
                       "timeout independent of the deploy."),
            confidence=0.0,
            evidence_ids=[i for i in (deploy_id,) if i],
        ))
        # Action candidate: the safe next verification step
        claims.append(Claim(
            claim_type=ClaimType.ACTION_CANDIDATE.value,
            statement=("Safe next step (read-only): compare the exact 502 onset timestamp against "
                       "the deploy rollout-completion time per pod, and confirm stripe.charge "
                       "timeout rate on the pre-deploy version. Do not roll back on correlation alone."),
            confidence=0.7,
            evidence_ids=[i for i in (deploy_id, to_id) if i],
        ))

    situation = (
        "checkout-service 502s are elevated; failed checkouts are dominated by "
        "payment-service→stripe timeout spans with rising retries. A recent deploy correlates "
        "in time but causality is unverified."
    )

    cap = Capsule(
        investigation_id=investigation_id,
        version=version,
        situation=situation,
        status=CapsuleStatus.OPEN.value,
        policy_id=policy_id,
        evidence_as_of=signals.evaluated_at,
        delta_cursor=signals.evaluated_at,
        claims=claims,
        created_at=now(),
    )
    return cap, list(ev.values())

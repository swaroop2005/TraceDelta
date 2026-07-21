"""TraceDelta service layer — pure orchestration over store + backend.

This is the product logic the MCP server and web API both call. It is deliberately
free of any MCP/HTTP concern so it can be unit-tested directly. It enforces the
product rules: deterministic matching, never silently merge, redaction before
storage, every material claim carries evidence, honest stale/unavailable states,
and a savings ledger measured in avoided work.
"""

from __future__ import annotations

import json

from . import otel
from .compiler import compile_capsule
from .db import Store
from .delta import compute_delta, delta_summary
from .identity import (
    Scope,
    canonical_key,
    identity_hash,
    scope_to_json,
)
from .models import (
    Capsule,
    CapsuleStatus,
    ClaimType,
    Investigation,
    Policy,
    now,
)
from .resolver import resolve
from .savings import aggregate, est_tokens
from .signoz.base import BackendUnavailable, SigNozClient
from .signoz.fixture import FixtureSigNoz

STALE_SECONDS = 600  # a capsule older than this is presented as STALE (a state, not a failure)
REFRESH_ADVANCE_SECONDS = 1200  # deterministic clock advance per refresh (fixture backend)

CLAIM_ORDER = [
    ClaimType.OBSERVED_FACT,
    ClaimType.COMPARISON,
    ClaimType.CORRELATION,
    ClaimType.HYPOTHESIS,
    ClaimType.KNOWN_UNKNOWN,
    ClaimType.ACTION_CANDIDATE,
]


def _jsonlen(obj) -> int:
    return len(json.dumps(obj, default=str))


class TraceDeltaService:
    def __init__(self, store: Store | None = None, backend: SigNozClient | None = None,
                 default_policy: Policy | None = None):
        self.store = store or Store()
        self.backend = backend or FixtureSigNoz()
        self.policy = default_policy or Policy()
        if self.store.get_policy(self.policy.id) is None:
            self.store.upsert_policy(self.policy)

    # ---- helpers ----------------------------------------------------------
    def _is_stale(self, cap: Capsule, at: int | None = None) -> bool:
        at = at or now()
        return (at - cap.evidence_as_of) > STALE_SECONDS

    def _distinct_queries(self, cap: Capsule) -> int:
        ev = self.store.evidence_for_capsule(cap.id)
        return len({e.query_fingerprint for e in ev})

    def _evidence_bytes(self, cap: Capsule) -> int:
        return sum(e.size_bytes for e in self.store.evidence_for_capsule(cap.id))

    # ---- start_investigation ---------------------------------------------
    def start_investigation(self, scope: Scope, consumer: str = "", force_new: bool = False,
                            as_of: int | None = None) -> dict:
        with otel.span("start_investigation", environment=scope.environment,
                       services=",".join(scope.services)):
            match = resolve(self.store, scope)

            if match.kind == "exact" and not force_new:
                inv = self.store.get_investigation(match.candidate_investigation_ids[0])
                cap = self.store.latest_capsule(inv.id)
                self.store.record_consumer(cap.id, inv.id, consumer, "reuse")
                self.store.audit(consumer, "reuse", cap.id, match.reason)
                view = self._capsule_view(cap, scope, reused=True)
                avoided_src = self._evidence_bytes(cap)
                dupq = self._distinct_queries(cap)
                resp_bytes = _jsonlen(view)
                self.store.record_savings(
                    investigation_id=inv.id, capsule_id=cap.id, event="reuse", consumer=consumer,
                    source_bytes=0, response_bytes=resp_bytes, tool_calls=0, cache_hit=True,
                    duplicate_queries_avoided=dupq,
                    est_tokens_saved=max(est_tokens(avoided_src) - est_tokens(resp_bytes), 0),
                )
                otel.counter("tracedelta.capsule.reuse", 1)
                return {
                    "status": "reused",
                    "reason": match.reason,
                    "canonical_key": match.key,
                    "capsule": view,
                    "hint": "Call refresh_capsule for a change-only delta since this version.",
                }

            if match.kind == "related" and not force_new:
                candidates = []
                for iid in match.candidate_investigation_ids:
                    inv = self.store.get_investigation(iid)
                    cap = self.store.latest_capsule(iid)
                    candidates.append({
                        "investigation_id": iid,
                        "capsule_id": cap.id if cap else None,
                        "version": cap.version if cap else None,
                        "canonical_key": inv.canonical_key,
                        "age_seconds": (now() - cap.evidence_as_of) if cap else None,
                    })
                return {
                    "status": "related_found",
                    "reason": match.reason,
                    "canonical_key": match.key,
                    "candidates": candidates,
                    "next": "Reuse (get_capsule), refresh_capsule, or call again with force_new=true.",
                }

            # none, or forced new -> create v1
            return self._create_investigation(scope, consumer, as_of)

    def _create_investigation(self, scope: Scope, consumer: str, as_of: int | None) -> dict:
        try:
            signals = self.backend.collect_incident_signals(scope, as_of=as_of)
        except BackendUnavailable as e:
            return {"status": "backend_unavailable",
                    "message": f"SigNoz backend unavailable: {e}. No capsule created; "
                               f"TraceDelta does not invent a root cause without evidence."}

        inv = Investigation(
            canonical_key=canonical_key(scope),
            identity_hash=identity_hash(scope),
            scope_json=scope_to_json(scope),
            latest_version=1,
        )
        self.store.create_investigation(inv)
        cap, evidence = compile_capsule(
            signals, inv.id, version=1, policy_id=self.policy.id,
            redaction_enabled=self.policy.redaction_enabled,
        )
        self.store.save_capsule(cap, evidence)
        self.store.set_latest_version(inv.id, 1)
        self.store.record_consumer(cap.id, inv.id, consumer, "create")
        self.store.audit(consumer, "create", cap.id, canonical_key(scope))

        view = self._capsule_view(cap, scope, reused=False)
        self.store.record_savings(
            investigation_id=inv.id, capsule_id=cap.id, event="create", consumer=consumer,
            source_bytes=signals.total_source_bytes(), response_bytes=_jsonlen(view),
            tool_calls=len({s.query_fingerprint for s in signals.all_signals()}),
            cache_hit=False, duplicate_queries_avoided=0, est_tokens_saved=0,
        )
        otel.counter("tracedelta.capsule.create", 1)
        return {"status": "created", "canonical_key": inv.canonical_key, "capsule": view}

    # ---- get_capsule ------------------------------------------------------
    def get_capsule(self, capsule_id: str, consumer: str = "", detail: str = "summary") -> dict:
        cap = self.store.get_capsule(capsule_id)
        if not cap:
            return {"status": "not_found", "capsule_id": capsule_id}
        inv = self.store.get_investigation(cap.investigation_id)
        from .identity import scope_from_json
        scope = scope_from_json(inv.scope_json)
        self.store.record_consumer(cap.id, cap.investigation_id, consumer, "get")
        self.store.audit(consumer, "get", cap.id, detail)
        return {"status": "ok", "capsule": self._capsule_view(cap, scope, detail=detail)}

    # ---- refresh_capsule --------------------------------------------------
    def refresh_capsule(self, capsule_id: str = "", investigation_id: str = "",
                        consumer: str = "", focus: str = "", as_of: int | None = None) -> dict:
        with otel.span("refresh_capsule"):
            if capsule_id and not investigation_id:
                base = self.store.get_capsule(capsule_id)
                if not base:
                    return {"status": "not_found", "capsule_id": capsule_id}
                investigation_id = base.investigation_id
            inv = self.store.get_investigation(investigation_id)
            if not inv:
                return {"status": "not_found", "investigation_id": investigation_id}
            latest = self.store.latest_capsule(inv.id)
            from .identity import scope_from_json
            scope = scope_from_json(inv.scope_json)

            new_as_of = as_of if as_of is not None else latest.evidence_as_of + REFRESH_ADVANCE_SECONDS
            try:
                signals = self.backend.collect_incident_signals(scope, as_of=new_as_of)
            except BackendUnavailable as e:
                return {"status": "backend_unavailable", "message": str(e)}

            new_version = latest.version + 1
            newcap, evidence = compile_capsule(
                signals, inv.id, version=new_version, policy_id=self.policy.id,
                redaction_enabled=self.policy.redaction_enabled,
            )
            self.store.save_capsule(newcap, evidence)
            self.store.set_latest_version(inv.id, new_version)

            delta = compute_delta(latest, newcap)
            self.store.save_delta(delta)
            self.store.record_consumer(newcap.id, inv.id, consumer, "refresh")
            self.store.audit(consumer, "refresh", newcap.id, focus)

            resp = {
                "status": "refreshed",
                "investigation_id": inv.id,
                "from_version": latest.version,
                "to_version": new_version,
                "summary": delta_summary(delta),
                "changes": [
                    {"op": c.op, "claim_type": c.claim_type, "statement": c.statement,
                     "detail": c.detail}
                    for c in delta.changes if c.op != "unchanged"
                ],
                "unchanged_count": sum(1 for c in delta.changes if c.op == "unchanged"),
                "capsule_id": newcap.id,
            }
            self.store.record_savings(
                investigation_id=inv.id, capsule_id=newcap.id, event="refresh", consumer=consumer,
                source_bytes=signals.total_source_bytes(), response_bytes=_jsonlen(resp),
                tool_calls=len({s.query_fingerprint for s in signals.all_signals()}),
                cache_hit=False, duplicate_queries_avoided=0,
                est_tokens_saved=max(est_tokens(signals.total_source_bytes()) - est_tokens(_jsonlen(resp)), 0),
            )
            otel.counter("tracedelta.capsule.refresh", 1)
            return resp

    # ---- verify_claim -----------------------------------------------------
    def verify_claim(self, capsule_id: str, claim_id: str, consumer: str = "") -> dict:
        cap = self.store.get_capsule(capsule_id)
        if not cap:
            return {"status": "not_found", "capsule_id": capsule_id}
        claim = next((c for c in cap.claims if c.id == claim_id), None)
        if not claim:
            return {"status": "claim_not_found", "claim_id": claim_id}
        inv = self.store.get_investigation(cap.investigation_id)
        from .identity import scope_from_json
        from .redaction import redact_text
        scope = scope_from_json(inv.scope_json)

        supporting, contradicting = [], []
        for ev_id in claim.evidence_ids:
            ev = self.store.get_evidence(ev_id)
            if not ev:
                continue
            raw = self.backend.fetch_evidence(ev.kind, ev.ref_id, scope)
            item = {
                "evidence_id": ev.id,
                "kind": ev.kind,
                "ref_id": ev.ref_id,
                "query_fingerprint": ev.query_fingerprint,
                "source_time_range": [ev.source_start, ev.source_end],
                "deep_link": ev.deep_link or raw.deep_link,
                "excerpt": redact_text(raw.body) if raw.found else ev.excerpt,
                "note": raw.note,
            }
            (supporting if raw.supporting else contradicting).append(item)

        self.store.audit(consumer, "verify_claim", claim_id, claim.claim_type)
        return {
            "status": "ok",
            "claim": {"id": claim.id, "type": claim.claim_type, "statement": claim.statement,
                      "confidence": claim.confidence},
            "supporting_evidence": supporting,
            "contradicting_evidence": contradicting,
            "verdict": ("no evidence linked" if not claim.evidence_ids else
                        "supported" if supporting and not contradicting else
                        "contested" if contradicting else "unsupported"),
        }

    # ---- drill_down -------------------------------------------------------
    def drill_down(self, capsule_id: str, evidence_id: str, fields: list[str] | None = None,
                   consumer: str = "") -> dict:
        cap = self.store.get_capsule(capsule_id)
        if not cap:
            return {"status": "not_found", "capsule_id": capsule_id}
        ev = self.store.get_evidence(evidence_id)
        if not ev:
            return {"status": "evidence_not_found", "evidence_id": evidence_id}
        inv = self.store.get_investigation(cap.investigation_id)
        from .identity import scope_from_json
        from .redaction import redact
        scope = scope_from_json(inv.scope_json)

        raw = self.backend.fetch_evidence(ev.kind, ev.ref_id, scope)
        red = redact(raw.body) if self.policy.redaction_enabled else redact(raw.body)  # always redact raw
        resp = {
            "status": "ok" if raw.found else "no_evidence",
            "evidence_id": ev.id,
            "kind": ev.kind,
            "ref_id": ev.ref_id,
            "query_fingerprint": ev.query_fingerprint,
            "deep_link": ev.deep_link or raw.deep_link,
            "redactions_applied": red.applied,
            "estimated_source_bytes": raw.size_bytes,
            "body": red.text,
            "note": raw.note,
        }
        self.store.record_consumer(cap.id, cap.investigation_id, consumer, "drilldown")
        self.store.audit(consumer, "drill_down", ev.id, ",".join(fields or []))
        self.store.record_savings(
            investigation_id=cap.investigation_id, capsule_id=cap.id, event="drilldown",
            consumer=consumer, source_bytes=raw.size_bytes, response_bytes=_jsonlen(resp),
            tool_calls=1, cache_hit=False, duplicate_queries_avoided=0, est_tokens_saved=0,
        )
        otel.counter("tracedelta.drilldown", 1)
        return resp

    # ---- compare_capsules -------------------------------------------------
    def compare_capsules(self, capsule_a: str, capsule_b: str) -> dict:
        a = self.store.get_capsule(capsule_a)
        b = self.store.get_capsule(capsule_b)
        if not a or not b:
            return {"status": "not_found"}
        delta = compute_delta(a, b)
        return {
            "status": "ok",
            "summary": delta_summary(delta),
            "from": {"capsule_id": a.id, "version": a.version},
            "to": {"capsule_id": b.id, "version": b.version},
            "changes": [
                {"op": c.op, "claim_type": c.claim_type, "statement": c.statement, "detail": c.detail}
                for c in delta.changes if c.op != "unchanged"
            ],
        }

    # ---- find_related_capsules -------------------------------------------
    def find_related_capsules(self, scope: Scope) -> dict:
        match = resolve(self.store, scope)
        out = []
        for iid in match.candidate_investigation_ids:
            inv = self.store.get_investigation(iid)
            cap = self.store.latest_capsule(iid)
            out.append({
                "investigation_id": iid,
                "capsule_id": cap.id if cap else None,
                "version": cap.version if cap else None,
                "canonical_key": inv.canonical_key,
                "age_seconds": (now() - cap.evidence_as_of) if cap else None,
                "stale": self._is_stale(cap) if cap else None,
            })
        return {"status": "ok", "match_kind": match.kind, "reason": match.reason, "candidates": out}

    # ---- report_savings ---------------------------------------------------
    def report_savings(self, since: int = 0, team: str = "") -> dict:
        rep = aggregate(self.store, since)
        return {"status": "ok", "team": team or "all", "savings": rep.to_dict()}

    # ---- view builder -----------------------------------------------------
    def _capsule_view(self, cap: Capsule, scope: Scope, reused: bool = False,
                      detail: str = "summary") -> dict:
        stale = self._is_stale(cap)
        ev_by_id = {e.id: e for e in self.store.evidence_for_capsule(cap.id)}

        grouped: dict[str, list] = {t.value: [] for t in CLAIM_ORDER}
        for c in cap.claims:
            grouped.setdefault(c.claim_type, []).append({
                "id": c.id,
                "statement": c.statement,
                "confidence": c.confidence,
                "baseline": c.baseline,
                "evidence": [
                    {
                        "id": e_id,
                        "kind": ev_by_id[e_id].kind,
                        "ref_id": ev_by_id[e_id].ref_id,
                        "excerpt": ev_by_id[e_id].excerpt,
                        "deep_link": ev_by_id[e_id].deep_link,
                        "redactions_applied": ev_by_id[e_id].redactions_applied,
                        "estimated_size_bytes": ev_by_id[e_id].size_bytes,
                        "query_fingerprint": ev_by_id[e_id].query_fingerprint,
                    }
                    for e_id in c.evidence_ids if e_id in ev_by_id
                ],
            })

        consumers = [
            {"consumer": r["consumer"], "event": r["event"], "at": r["at"]}
            for r in self.store.consumers_for(cap.id)
        ]

        return {
            "capsule_id": cap.id,
            "investigation_id": cap.investigation_id,
            "version": cap.version,
            "situation": cap.situation,
            "scope": {
                "environment": scope.environment,
                "services": list(scope.services),
                "symptom": f"{scope.symptom_kind}:{scope.symptom_signature}",
                "time_window": [scope.start, scope.end],
                "question": scope.question,
            },
            "freshness": {
                "evidence_as_of": cap.evidence_as_of,
                "age_seconds": now() - cap.evidence_as_of,
                "status": CapsuleStatus.STALE.value if stale else cap.status,
                "stale": stale,
            },
            "claims": grouped,
            "counts": {
                "facts": len(grouped.get(ClaimType.OBSERVED_FACT.value, []))
                         + len(grouped.get(ClaimType.COMPARISON.value, [])),
                "hypotheses": len(grouped.get(ClaimType.HYPOTHESIS.value, [])),
                "unknowns": len(grouped.get(ClaimType.KNOWN_UNKNOWN.value, [])),
                "correlations": len(grouped.get(ClaimType.CORRELATION.value, [])),
                "actions": len(grouped.get(ClaimType.ACTION_CANDIDATE.value, [])),
            },
            "consumers": consumers,
            "reused": reused,
            "policy": {"redaction_enabled": self.policy.redaction_enabled,
                       "raw_evidence_opt_in": self.policy.raw_evidence_opt_in},
        }

from tracedelta.models import ClaimType
from tests.conftest import make_scope


def test_every_claim_has_resolvable_evidence(service):
    created = service.start_investigation(make_scope(), consumer="a")
    cap_id = created["capsule"]["capsule_id"]
    cap = service.store.get_capsule(cap_id)
    assert cap.claims
    for claim in cap.claims:
        assert claim.evidence_ids, f"claim {claim.claim_type} has no evidence"
        for ev_id in claim.evidence_ids:
            assert service.store.get_evidence(ev_id) is not None


def test_claim_types_are_not_flattened(service):
    created = service.start_investigation(make_scope(), consumer="a")
    grouped = created["capsule"]["claims"]
    # facts, a correlation, a hypothesis, a known-unknown and an action must be distinct
    assert grouped[ClaimType.OBSERVED_FACT.value]
    assert grouped[ClaimType.CORRELATION.value]
    assert grouped[ClaimType.HYPOTHESIS.value]
    assert grouped[ClaimType.KNOWN_UNKNOWN.value]
    assert grouped[ClaimType.ACTION_CANDIDATE.value]


def test_deploy_is_correlation_not_causation(service):
    created = service.start_investigation(make_scope(), consumer="a")
    grouped = created["capsule"]["claims"]
    corr = grouped[ClaimType.CORRELATION.value][0]["statement"].lower()
    assert "correlation" in corr and "does not establish causation" in corr
    # and the causal question is explicitly a known unknown
    ku = grouped[ClaimType.KNOWN_UNKNOWN.value][0]["statement"].lower()
    assert "not established" in ku


def test_verify_claim_returns_source_context(service):
    created = service.start_investigation(make_scope(), consumer="a")
    cap = service.store.get_capsule(created["capsule"]["capsule_id"])
    fact = next(c for c in cap.claims if c.claim_type == ClaimType.OBSERVED_FACT.value)
    res = service.verify_claim(cap.id, fact.id, consumer="a")
    assert res["status"] == "ok"
    assert res["supporting_evidence"] or res["contradicting_evidence"]
    for item in res["supporting_evidence"]:
        assert item["query_fingerprint"]


def test_savings_reuse_records_avoided_queries(service):
    scope = make_scope()
    service.start_investigation(scope, consumer="a")
    service.start_investigation(scope, consumer="b")  # reuse
    rep = service.report_savings()["savings"]
    assert rep["capsule_reuses"] == 1
    assert rep["duplicate_queries_avoided"] > 0
    assert rep["est_tokens_saved"] > 0

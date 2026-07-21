from tracedelta.identity import canonical_key, identity_hash, non_time_key
from tracedelta.resolver import resolve
from tests.conftest import INCIDENT_START, make_scope


def test_canonical_key_is_deterministic_and_order_independent():
    a = make_scope(services=("checkout-service", "payment-service"))
    b = make_scope(services=("payment-service", "checkout-service"))
    assert canonical_key(a) == canonical_key(b)
    assert identity_hash(a) == identity_hash(b)


def test_question_text_not_part_of_identity():
    a = make_scope(question="Why are checkout failures rising?")
    b = make_scope(question="checkout 502s — what's going on?")
    assert identity_hash(a) == identity_hash(b)


def test_time_bucketing_joins_nearby_windows():
    # Two questions minutes apart within the same hour bucket -> same identity.
    a = make_scope(start=INCIDENT_START)
    b = make_scope(start=INCIDENT_START + 300)  # +5 min
    assert identity_hash(a) == identity_hash(b)


def test_resolver_exact_after_create(service):
    scope = make_scope()
    r1 = service.start_investigation(scope, consumer="agent-a")
    assert r1["status"] == "created"
    m = resolve(service.store, scope)
    assert m.kind == "exact"


def test_resolver_related_on_overlapping_window_same_symptom(service):
    scope = make_scope(start=INCIDENT_START)
    service.start_investigation(scope, consumer="agent-a")
    # Shift into a different hour bucket but keep the window overlapping.
    later = make_scope(start=INCIDENT_START + 1500)  # +25 min, overlaps 30m window
    m = resolve(service.store, later)
    assert m.kind in ("exact", "related")
    if m.kind == "related":
        assert non_time_key(later) == non_time_key(scope)


def test_resolver_none_for_different_service(service):
    service.start_investigation(make_scope(), consumer="a")
    m = resolve(service.store, make_scope(services=("cart-service",)))
    assert m.kind == "none"


def test_related_is_not_silently_merged(service):
    service.start_investigation(make_scope(start=INCIDENT_START), consumer="a")
    res = service.start_investigation(
        make_scope(start=INCIDENT_START, symptom_signature="HTTP_502:checkout",
                   services=("checkout-service",)),
        consumer="b",
    )
    # different service-set -> new investigation, never merged
    assert res["status"] in ("created", "related_found")

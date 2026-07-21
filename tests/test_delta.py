from tracedelta.identity import Scope
from tracedelta.signoz.fixture import FixtureSigNoz
from tracedelta.compiler import compile_capsule
from tracedelta.delta import compute_delta, delta_summary
from tests.conftest import INCIDENT_START, make_scope


def _compile(scope, as_of, version):
    sig = FixtureSigNoz().collect_incident_signals(scope, as_of=as_of)
    cap, _ev = compile_capsule(sig, "inv_x", version=version, policy_id="pol_x")
    return cap


def test_refresh_shows_retries_increased_and_no_new_signature():
    scope = make_scope()
    v1 = _compile(scope, as_of=INCIDENT_START + 15 * 60, version=1)
    v2 = _compile(scope, as_of=INCIDENT_START + 35 * 60, version=2)
    delta = compute_delta(v1, v2)

    ops = {c.op for c in delta.changes}
    assert "added" not in ops  # no new error signature / claim appeared
    changed = [c for c in delta.changes if c.op == "changed"]
    assert changed, "expected numeric claims to change between versions"
    retry_changes = [c for c in changed if "retries" in c.statement.lower()]
    assert retry_changes and "increased" in retry_changes[0].detail

    summary = delta_summary(delta)
    assert "no new error signature" in summary


def test_no_change_when_same_as_of():
    scope = make_scope()
    v1 = _compile(scope, as_of=INCIDENT_START + 20 * 60, version=1)
    v2 = _compile(scope, as_of=INCIDENT_START + 20 * 60, version=2)
    delta = compute_delta(v1, v2)
    assert not delta.has_material_change
    assert "No material change" in delta_summary(delta)


def test_compare_capsules_via_service(service):
    scope = make_scope()
    created = service.start_investigation(scope, consumer="a")
    v1_id = created["capsule"]["capsule_id"]
    refreshed = service.refresh_capsule(capsule_id=v1_id, consumer="b")
    v2_id = refreshed["capsule_id"]
    cmp = service.compare_capsules(v1_id, v2_id)
    assert cmp["status"] == "ok"
    assert any("retries" in c["statement"].lower() for c in cmp["changes"])

from tests.conftest import make_scope


def test_create_produces_v1(service):
    res = service.start_investigation(make_scope(), consumer="agent-a")
    assert res["status"] == "created"
    assert res["capsule"]["version"] == 1


def test_reuse_returns_existing_without_new_version(service):
    scope = make_scope()
    service.start_investigation(scope, consumer="agent-a")
    res = service.start_investigation(scope, consumer="agent-b")
    assert res["status"] == "reused"
    assert res["capsule"]["version"] == 1
    assert res["capsule"]["reused"] is True
    versions = service.store.list_capsule_versions(res["capsule"]["investigation_id"])
    assert len(versions) == 1


def test_refresh_creates_new_version_and_delta(service):
    scope = make_scope()
    created = service.start_investigation(scope, consumer="agent-a")
    cap_id = created["capsule"]["capsule_id"]
    inv_id = created["capsule"]["investigation_id"]

    res = service.refresh_capsule(capsule_id=cap_id, consumer="agent-b")
    assert res["status"] == "refreshed"
    assert res["from_version"] == 1
    assert res["to_version"] == 2

    versions = service.store.list_capsule_versions(inv_id)
    assert [c.version for c in versions] == [1, 2]
    assert service.store.get_investigation(inv_id).latest_version == 2


def test_consumers_are_recorded(service):
    scope = make_scope()
    created = service.start_investigation(scope, consumer="agent-a")
    service.start_investigation(scope, consumer="agent-b")
    view = service.get_capsule(created["capsule"]["capsule_id"], consumer="agent-c")["capsule"]
    who = {c["consumer"] for c in view["consumers"]}
    assert {"agent-a", "agent-b", "agent-c"} <= who

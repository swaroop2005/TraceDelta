from tracedelta.redaction import redact, redact_text
from tests.conftest import make_scope

SECRET_EMAIL = "jane.doe@acme.com"
SECRET_TOKEN = "sk-live_9fJ2kLmNQ7rTz1aB4cD"


def test_redacts_email_and_api_key():
    r = redact(f"user={SECRET_EMAIL} auth=Bearer {SECRET_TOKEN}")
    assert SECRET_EMAIL not in r.text
    assert SECRET_TOKEN not in r.text
    assert "email" in r.applied
    assert any(a in r.applied for a in ("api_key", "bearer"))


def test_redaction_is_idempotent():
    once = redact_text(f"user={SECRET_EMAIL}")
    twice = redact_text(once)
    assert once == twice


def test_kv_secret_pattern():
    r = redact('password="hunter2secret" token: abcd1234efgh')
    assert "hunter2secret" not in r.text
    assert "kv_secret" in r.applied


def test_stored_evidence_never_contains_raw_secret(service):
    created = service.start_investigation(make_scope(), consumer="a")
    cap_id = created["capsule"]["capsule_id"]
    for ev in service.store.evidence_for_capsule(cap_id):
        assert SECRET_EMAIL not in ev.excerpt
        assert SECRET_TOKEN not in ev.excerpt


def test_drilldown_body_is_redacted(service):
    created = service.start_investigation(make_scope(), consumer="a")
    cap_id = created["capsule"]["capsule_id"]
    # find the log evidence
    log_ev = next(e for e in service.store.evidence_for_capsule(cap_id) if e.kind == "log")
    res = service.drill_down(cap_id, log_ev.id, consumer="a")
    assert SECRET_EMAIL not in res["body"]
    assert SECRET_TOKEN not in res["body"]
    assert res["redactions_applied"]

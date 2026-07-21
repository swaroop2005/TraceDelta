import pytest

from tracedelta.db import Store
from tracedelta.identity import Scope
from tracedelta.service import TraceDeltaService
from tracedelta.signoz.fixture import FixtureSigNoz

# Fixed incident anchor so every test is deterministic.
INCIDENT_START = 1_784_710_800  # 2026-07-22T09:00:00Z


def make_scope(
    services=("checkout-service", "payment-service"),
    symptom_kind="error-rate",
    symptom_signature="HTTP_502:checkout",
    start=INCIDENT_START,
    duration=1800,
    environment="production",
    question="Why are checkout failures rising in production?",
) -> Scope:
    return Scope.build(
        environment=environment,
        services=services,
        symptom_kind=symptom_kind,
        symptom_signature=symptom_signature,
        start=start,
        end=start + duration,
        question=question,
    )


@pytest.fixture
def service(tmp_path):
    store = Store(str(tmp_path / "td.db"))
    return TraceDeltaService(store=store, backend=FixtureSigNoz())

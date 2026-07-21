"""Investigation identity — deterministic canonical keys.

The MVP never asks a language model whether two questions are "basically the
same". Instead it builds a canonical key from explicit, inspectable fields:

    backend | org | environment | service-set | time-window | symptom-kind |
    symptom-signature | intent

Two requests that produce the same key are the same investigation and may
reuse a capsule. Requests that share everything except the time window (with
overlapping/adjacent windows) are *related* candidates — surfaced to the user,
never silently merged.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Default time bucket. Two questions asked a few minutes apart about "the last
# 30 minutes" of the same incident should land in the same investigation, so we
# snap window edges to a coarse grid rather than comparing raw timestamps.
DEFAULT_BUCKET_SECONDS = 3600


def _parse_ts(value: str | int | float | datetime) -> int:
    """Parse a timestamp into epoch seconds (UTC)."""
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    # Accept trailing Z
    s = s.replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _norm_services(services) -> tuple[str, ...]:
    if services is None:
        return ()
    if isinstance(services, str):
        services = [services]
    cleaned = sorted({s.strip().lower() for s in services if s and s.strip()})
    return tuple(cleaned)


@dataclass(frozen=True)
class Scope:
    """A bounded operational question, before canonicalization."""

    environment: str
    services: tuple[str, ...]
    symptom_kind: str
    symptom_signature: str
    start: int  # epoch seconds
    end: int  # epoch seconds
    backend: str = "signoz"
    organization: str = "default"
    intent: str = "diagnose"
    question: str = ""  # natural-language prompt, retained but NOT part of identity

    @staticmethod
    def build(
        *,
        environment: str,
        services,
        symptom_kind: str,
        symptom_signature: str,
        start,
        end,
        backend: str = "signoz",
        organization: str = "default",
        intent: str = "diagnose",
        question: str = "",
    ) -> "Scope":
        s = _parse_ts(start)
        e = _parse_ts(end)
        if e < s:
            s, e = e, s
        return Scope(
            environment=environment.strip().lower(),
            services=_norm_services(services),
            symptom_kind=symptom_kind.strip().lower(),
            symptom_signature=symptom_signature.strip(),
            start=s,
            end=e,
            backend=backend.strip().lower(),
            organization=organization.strip().lower(),
            intent=intent.strip().lower(),
            question=question,
        )


def bucket_window(start: int, end: int, bucket_seconds: int = DEFAULT_BUCKET_SECONDS) -> tuple[int, int]:
    """Snap a window to the bucket grid: floor(start), ceil(end)."""
    b = bucket_seconds
    lo = (start // b) * b
    hi = ((end + b - 1) // b) * b
    return lo, hi


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")


def canonical_key(scope: Scope, bucket_seconds: int = DEFAULT_BUCKET_SECONDS) -> str:
    """Human-inspectable canonical identity key (pipe-delimited)."""
    lo, hi = bucket_window(scope.start, scope.end, bucket_seconds)
    service_set = ",".join(scope.services) if scope.services else "-"
    return " | ".join(
        [
            scope.backend,
            scope.organization,
            scope.environment,
            service_set,
            f"{_iso(lo)}/{_iso(hi)}",
            scope.symptom_kind,
            scope.symptom_signature,
            scope.intent,
        ]
    )


def identity_hash(scope: Scope, bucket_seconds: int = DEFAULT_BUCKET_SECONDS) -> str:
    key = canonical_key(scope, bucket_seconds)
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def non_time_key(scope: Scope) -> str:
    """Identity minus the time window — used to find related-but-not-identical."""
    service_set = ",".join(scope.services) if scope.services else "-"
    return " | ".join(
        [
            scope.backend,
            scope.organization,
            scope.environment,
            service_set,
            scope.symptom_kind,
            scope.symptom_signature,
            scope.intent,
        ]
    )


def windows_overlap(a: Scope, b: Scope, slack_seconds: int = DEFAULT_BUCKET_SECONDS) -> bool:
    """True if two windows overlap or are adjacent within `slack_seconds`."""
    return a.start - slack_seconds <= b.end and b.start - slack_seconds <= a.end


def scope_to_json(scope: Scope) -> str:
    return json.dumps(
        {
            "environment": scope.environment,
            "services": list(scope.services),
            "symptom_kind": scope.symptom_kind,
            "symptom_signature": scope.symptom_signature,
            "start": scope.start,
            "end": scope.end,
            "backend": scope.backend,
            "organization": scope.organization,
            "intent": scope.intent,
            "question": scope.question,
        }
    )


def scope_from_json(s: str) -> Scope:
    d = json.loads(s)
    return Scope(
        environment=d["environment"],
        services=tuple(d["services"]),
        symptom_kind=d["symptom_kind"],
        symptom_signature=d["symptom_signature"],
        start=d["start"],
        end=d["end"],
        backend=d.get("backend", "signoz"),
        organization=d.get("organization", "default"),
        intent=d.get("intent", "diagnose"),
        question=d.get("question", ""),
    )


@dataclass
class MatchResult:
    kind: str  # "exact" | "related" | "none"
    scope: Scope
    key: str
    reason: str = ""
    candidate_investigation_ids: list[str] = field(default_factory=list)

"""Domain object model — the six primary objects from the blueprint (§28).

Investigation 1—N Capsule versions
Capsule       1—N Claims
Claim         N—N Evidence references
Capsule       1—N Deltas
Capsule       1—1 Effective policy
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from time import time


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now() -> int:
    return int(time())


class ClaimType(str, Enum):
    """Statements are never flattened into one confident paragraph (§28.2)."""

    OBSERVED_FACT = "observed_fact"
    COMPARISON = "comparison"
    CORRELATION = "correlation"
    HYPOTHESIS = "hypothesis"
    ACTION_CANDIDATE = "action_candidate"
    KNOWN_UNKNOWN = "known_unknown"


class EvidenceKind(str, Enum):
    ALERT = "alert"
    METRIC = "metric"
    TRACE = "trace"
    SPAN = "span"
    LOG = "log"
    DASHBOARD = "dashboard"
    DEPLOY = "deploy"


class CapsuleStatus(str, Enum):
    OPEN = "open"
    STALE = "stale"
    CLOSED = "closed"


@dataclass
class EvidenceRef:
    """A pointer back to source telemetry — keeps every conclusion reversible."""

    kind: str  # EvidenceKind
    source_backend: str
    query_fingerprint: str  # deterministic hash of the source query
    source_start: int
    source_end: int
    evaluated_at: int
    ref_id: str = ""  # trace id / span id / alert id / dashboard id
    excerpt: str = ""  # REDACTED human-readable snippet
    redactions_applied: list[str] = field(default_factory=list)
    size_bytes: int = 0  # bytes examined at source for this evidence
    deep_link: str = ""  # SigNoz deep link when available
    id: str = field(default_factory=lambda: new_id("ev"))

    def to_row(self) -> dict:
        d = asdict(self)
        d["redactions_applied"] = json.dumps(self.redactions_applied)
        return d


@dataclass
class Claim:
    claim_type: str  # ClaimType
    statement: str
    confidence: float = 0.0  # 0..1
    baseline: str = ""  # for comparison claims
    evidence_ids: list[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: new_id("cl"))

    def to_row(self) -> dict:
        return {
            "id": self.id,
            "claim_type": self.claim_type,
            "statement": self.statement,
            "confidence": self.confidence,
            "baseline": self.baseline,
        }


@dataclass
class Policy:
    name: str = "default"
    allowed_environments: list[str] = field(default_factory=lambda: ["production"])
    allowed_services: list[str] = field(default_factory=list)  # [] = all
    redaction_enabled: bool = True
    retention_days: int = 30
    raw_evidence_opt_in: bool = False  # store references + redacted excerpts by default
    id: str = field(default_factory=lambda: new_id("pol"))

    def permits_service(self, service: str) -> bool:
        return not self.allowed_services or service.lower() in {s.lower() for s in self.allowed_services}

    def permits_environment(self, env: str) -> bool:
        return not self.allowed_environments or env.lower() in {
            e.lower() for e in self.allowed_environments
        }


@dataclass
class Capsule:
    investigation_id: str
    version: int
    situation: str  # one-line "what is happening right now"
    status: str = CapsuleStatus.OPEN.value
    policy_id: str = ""
    evidence_as_of: int = field(default_factory=now)  # freshness of underlying evidence
    delta_cursor: int = 0  # source checkpoint a later refresh reads from
    claims: list[Claim] = field(default_factory=list)
    created_at: int = field(default_factory=now)
    id: str = field(default_factory=lambda: new_id("cap"))

    def claims_by_type(self, t: ClaimType) -> list[Claim]:
        return [c for c in self.claims if c.claim_type == t.value]


@dataclass
class Investigation:
    canonical_key: str
    identity_hash: str
    scope_json: str  # serialized Scope for inspection
    latest_version: int = 0
    created_at: int = field(default_factory=now)
    id: str = field(default_factory=lambda: new_id("inv"))


@dataclass
class DeltaChange:
    op: str  # "added" | "changed" | "removed" | "unchanged"
    claim_type: str
    statement: str
    detail: str = ""


@dataclass
class Delta:
    capsule_id: str
    investigation_id: str
    from_version: int
    to_version: int
    changes: list[DeltaChange] = field(default_factory=list)
    computed_at: int = field(default_factory=now)
    id: str = field(default_factory=lambda: new_id("dl"))

    @property
    def has_material_change(self) -> bool:
        return any(c.op != "unchanged" for c in self.changes)

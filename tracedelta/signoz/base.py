"""SigNoz backend abstraction.

The blueprint (§15) prefers talking to the official SigNoz MCP server, and
allows falling back to documented SigNoz REST APIs behind a clean adapter if the
upstream MCP-client integration blocks progress. Both live behind this one
interface, so the rest of TraceDelta never knows which is in use. A deterministic
`FixtureSigNoz` implements the same interface so the demo and tests run with no
running backend.

Every returned signal carries a `query_fingerprint` (a stable hash of the source
query) and `size_bytes` (bytes examined at source) so the evidence compiler can
build reversible references and the savings ledger can measure avoided work.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Protocol

from ..identity import Scope


class BackendUnavailable(RuntimeError):
    """Raised when the telemetry backend cannot be reached. Surfaced honestly —
    TraceDelta never invents a root cause when evidence is missing."""


def fingerprint(*parts) -> str:
    raw = "|".join(str(p) for p in parts)
    return "q_" + hashlib.sha256(raw.encode()).hexdigest()[:16]


@dataclass
class Signal:
    """One measured source observation the compiler can turn into a claim."""

    kind: str  # EvidenceKind value
    query_fingerprint: str
    source_start: int
    source_end: int
    evaluated_at: int
    ref_id: str = ""
    excerpt: str = ""  # human-readable, pre-redaction
    size_bytes: int = 0
    deep_link: str = ""
    data: dict = field(default_factory=dict)  # structured values (rates, counts, spans)


@dataclass
class IncidentSignals:
    scope: Scope
    evaluated_at: int
    alerts: list[Signal] = field(default_factory=list)
    error_rate: Signal | None = None
    latency: Signal | None = None
    dependency_timeout: Signal | None = None
    retries: Signal | None = None
    error_signatures: list[Signal] = field(default_factory=list)
    representative_traces: list[Signal] = field(default_factory=list)
    logs: list[Signal] = field(default_factory=list)
    deploy: Signal | None = None

    def all_signals(self) -> list[Signal]:
        out: list[Signal] = list(self.alerts)
        for s in (self.error_rate, self.latency, self.dependency_timeout, self.retries, self.deploy):
            if s:
                out.append(s)
        out += self.error_signatures + self.representative_traces + self.logs
        return out

    def total_source_bytes(self) -> int:
        return sum(s.size_bytes for s in self.all_signals())


@dataclass
class RawEvidence:
    """Bounded raw payload returned by drill_down / verify_claim."""

    found: bool
    kind: str
    ref_id: str
    query_fingerprint: str
    body: str  # human-readable, will be redacted before return
    size_bytes: int
    deep_link: str = ""
    supporting: bool = True
    note: str = ""


class SigNozClient(Protocol):
    backend_name: str

    def collect_incident_signals(self, scope: Scope, as_of: int | None = None) -> IncidentSignals: ...

    def fetch_evidence(self, kind: str, ref_id: str, scope: Scope) -> RawEvidence: ...

    def deep_link(self, kind: str, ref_id: str, scope: Scope) -> str: ...

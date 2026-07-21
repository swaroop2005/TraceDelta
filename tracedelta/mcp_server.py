"""TraceDelta MCP server.

Exposes purpose-built evidence tools to MCP clients (Claude Code, Codex, Cursor).
The default response is a compact, source-linked capsule — a broad raw-log dump is
never the easiest tool call (blueprint §10.3). Transport is selected by
TRANSPORT_MODE (stdio | http); the HTTP path serves streamable-http at /mcp so a
client can `claude mcp add --transport http tracedelta http://localhost:9000/mcp`.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone

from mcp.server.fastmcp import FastMCP

from . import otel
from .db import Store
from .identity import Scope
from .service import TraceDeltaService
from .signoz.fixture import FixtureSigNoz


def _build_backend():
    kind = os.getenv("TRACEDELTA_BACKEND", "fixture").lower()
    if kind == "signoz":
        from .signoz.api import SigNozAPI  # imported lazily; needs httpx + a live instance
        return SigNozAPI(
            base_url=os.getenv("SIGNOZ_URL", "http://localhost:8080"),
            api_key=os.getenv("SIGNOZ_API_KEY", ""),
        )
    return FixtureSigNoz()


otel.init_telemetry("tracedelta-mcp")

_HOST = os.getenv("MCP_SERVER_HOST", "127.0.0.1")
_PORT = int(os.getenv("MCP_SERVER_PORT", "9000"))

mcp = FastMCP("tracedelta", host=_HOST, port=_PORT)
_DB = os.getenv("TRACEDELTA_DB", "tracedelta.db")
_service = TraceDeltaService(store=Store(_DB), backend=_build_backend())


def _parse_time(value: str | int | None) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def _scope_from_args(
    question: str,
    services: list[str],
    symptom_kind: str,
    symptom_signature: str,
    environment: str,
    start: str | int | None,
    end: str | int | None,
    window_minutes: int,
) -> Scope:
    e = _parse_time(end) or int(time.time())
    s = _parse_time(start)
    if s is None:
        s = e - window_minutes * 60
    return Scope.build(
        environment=environment, services=services, symptom_kind=symptom_kind,
        symptom_signature=symptom_signature, start=s, end=e, question=question,
    )


@mcp.tool()
def start_investigation(
    question: str,
    services: list[str],
    symptom_signature: str,
    symptom_kind: str = "error-rate",
    environment: str = "production",
    start: str = "",
    end: str = "",
    window_minutes: int = 30,
    consumer: str = "",
    force_new: bool = False,
) -> dict:
    """Begin (or reuse) a bounded production investigation.

    Returns a compact, source-linked evidence capsule. If a matching investigation
    already exists it is REUSED (no re-query) and flagged; if a related-but-not-
    identical one exists, candidates are returned for you to choose — never merged
    silently. `symptom_signature` is the error signature, e.g. "HTTP_502:checkout".
    """
    scope = _scope_from_args(question, services, symptom_kind, symptom_signature,
                             environment, start, end, window_minutes)
    return _service.start_investigation(scope, consumer=consumer, force_new=force_new)


@mcp.tool()
def find_related_capsules(
    services: list[str],
    symptom_signature: str,
    symptom_kind: str = "error-rate",
    environment: str = "production",
    start: str = "",
    end: str = "",
    window_minutes: int = 30,
) -> dict:
    """Find existing capsules matching a service/environment/symptom/time window.
    Returns candidates and the reason for the match. Never merges automatically."""
    scope = _scope_from_args("", services, symptom_kind, symptom_signature,
                             environment, start, end, window_minutes)
    return _service.find_related_capsules(scope)


@mcp.tool()
def get_capsule(capsule_id: str, detail: str = "summary", consumer: str = "") -> dict:
    """Fetch a capsule: situation, typed claims (facts / comparisons / correlations /
    hypotheses / known-unknowns / action-candidates), evidence references, freshness,
    and consumers. Respects the capsule's redaction policy."""
    return _service.get_capsule(capsule_id, consumer=consumer, detail=detail)


@mcp.tool()
def refresh_capsule(capsule_id: str = "", investigation_id: str = "", focus: str = "",
                    consumer: str = "") -> dict:
    """Return only what CHANGED since the latest capsule version (a delta), not a
    reprint. Re-queries the backend for the minimum needed and creates a new version."""
    return _service.refresh_capsule(capsule_id=capsule_id, investigation_id=investigation_id,
                                    focus=focus, consumer=consumer)


@mcp.tool()
def verify_claim(capsule_id: str, claim_id: str, consumer: str = "") -> dict:
    """Show the supporting and contradicting source evidence for one claim, with the
    exact query fingerprint, source time range, and deep link. Use to challenge an answer."""
    return _service.verify_claim(capsule_id, claim_id, consumer=consumer)


@mcp.tool()
def drill_down(capsule_id: str, evidence_id: str, fields: list[str] | None = None,
               consumer: str = "") -> dict:
    """Retrieve the bounded raw evidence behind a reference (redacted, field-limited).
    This is the explicit cost path; the response reports estimated source bytes examined."""
    return _service.drill_down(capsule_id, evidence_id, fields=fields, consumer=consumer)


@mcp.tool()
def compare_capsules(capsule_a: str, capsule_b: str) -> dict:
    """Structured difference between two capsule versions. Does not infer causality."""
    return _service.compare_capsules(capsule_a, capsule_b)


@mcp.tool()
def report_savings(since: int = 0, team: str = "") -> dict:
    """Estimated avoided work: capsule reuse, duplicate source queries avoided, source
    bytes vs response bytes (context compression), and a labelled token-savings estimate."""
    return _service.report_savings(since=since, team=team)


def main() -> None:
    transport = os.getenv("TRANSPORT_MODE", "stdio").lower()
    if transport in ("http", "streamable-http"):
        mcp.run(transport="streamable-http")
    elif transport == "sse":
        mcp.run(transport="sse")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()

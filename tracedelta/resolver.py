"""Deterministic investigation resolver (blueprint §14.2, §29.4).

Given a new scope, decide:
  - exact   : identical canonical key exists -> the capsule may be reused;
  - related : same non-time identity with an overlapping/adjacent window ->
              surface as a candidate, NEVER silently merge;
  - none    : brand-new investigation.

No semantic/LLM matching in the MVP — every join is inspectable.
"""

from __future__ import annotations

from .db import Store
from .identity import (
    MatchResult,
    Scope,
    canonical_key,
    identity_hash,
    non_time_key,
    scope_from_json,
    windows_overlap,
)


def resolve(store: Store, scope: Scope) -> MatchResult:
    key = canonical_key(scope)
    h = identity_hash(scope)

    exact = store.find_investigation_by_hash(h)
    if exact:
        return MatchResult(
            kind="exact",
            scope=scope,
            key=key,
            reason="Identical canonical investigation key already exists.",
            candidate_investigation_ids=[exact.id],
        )

    target_nt = non_time_key(scope)
    related: list[str] = []
    for inv in store.all_investigations():
        try:
            other = scope_from_json(inv.scope_json)
        except Exception:
            continue
        if non_time_key(other) == target_nt and windows_overlap(scope, other):
            related.append(inv.id)

    if related:
        return MatchResult(
            kind="related",
            scope=scope,
            key=key,
            reason=("Same service/environment/symptom with an overlapping time window. "
                    "Reuse, refresh, or start a separate investigation — not merged automatically."),
            candidate_investigation_ids=related,
        )

    return MatchResult(kind="none", scope=scope, key=key, reason="No matching investigation.")

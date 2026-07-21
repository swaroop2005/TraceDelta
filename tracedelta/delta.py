"""Delta engine (blueprint §14.4) — change-only comparison between versions.

A later investigator should receive *what changed*, not a reprint of the whole
capsule. Claims are regenerated per version, so we match them across versions by
a stable "topic key" (claim type + statement with the varying numbers removed),
then classify each as added / removed / changed / unchanged, with a direction
hint for numeric movement.
"""

from __future__ import annotations

import re

from .models import Capsule, Claim, Delta, DeltaChange

_NUM = re.compile(r"\d+(?:\.\d+)?")
_WS = re.compile(r"\s+")


def topic_key(claim: Claim) -> str:
    stripped = _NUM.sub("#", claim.statement.lower())
    return claim.claim_type + "::" + _WS.sub(" ", stripped).strip()


def _first_num(s: str) -> float | None:
    m = _NUM.search(s)
    return float(m.group()) if m else None


def _direction(old: str, new: str) -> str:
    o, n = _first_num(old), _first_num(new)
    if o is None or n is None or o == n:
        return "changed"
    return "increased" if n > o else "decreased"


def compute_delta(old: Capsule, new: Capsule) -> Delta:
    old_by = {topic_key(c): c for c in old.claims}
    new_by = {topic_key(c): c for c in new.claims}

    changes: list[DeltaChange] = []

    for k, nc in new_by.items():
        if k not in old_by:
            changes.append(DeltaChange(
                op="added", claim_type=nc.claim_type, statement=nc.statement,
                detail="new claim / new signature",
            ))
            continue
        oc = old_by[k]
        if oc.statement.strip() == nc.statement.strip():
            changes.append(DeltaChange(
                op="unchanged", claim_type=nc.claim_type, statement=nc.statement,
            ))
        else:
            direction = _direction(oc.statement, nc.statement)
            changes.append(DeltaChange(
                op="changed", claim_type=nc.claim_type, statement=nc.statement,
                detail=f"{direction}: was “{oc.statement.strip()}”",
            ))

    for k, oc in old_by.items():
        if k not in new_by:
            changes.append(DeltaChange(
                op="removed", claim_type=oc.claim_type, statement=oc.statement,
                detail="claim no longer supported by evidence",
            ))

    return Delta(
        capsule_id=new.id,
        investigation_id=new.investigation_id,
        from_version=old.version,
        to_version=new.version,
        changes=changes,
    )


def delta_summary(delta: Delta) -> str:
    changed = [c for c in delta.changes if c.op == "changed"]
    added = [c for c in delta.changes if c.op == "added"]
    removed = [c for c in delta.changes if c.op == "removed"]
    if not (changed or added or removed):
        return "No material change since the previous version; evidence refreshed."
    parts = []
    if changed:
        parts.append(f"{len(changed)} claim(s) changed")
    if added:
        parts.append(f"{len(added)} new claim(s)/signature(s)")
    else:
        parts.append("no new error signature")
    if removed:
        parts.append(f"{len(removed)} claim(s) dropped")
    return "; ".join(parts) + "."

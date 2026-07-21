"""SQLite persistence for capsules, claims, evidence, deltas, policy, ledger.

SQLite is chosen per the blueprint MVP: local-first, zero-ops, easy to inspect.
Each capsule carries version history; claims link many-to-many to evidence
references so every material claim is reversible to a source query.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager

from .models import (
    Capsule,
    Claim,
    Delta,
    EvidenceRef,
    Investigation,
    Policy,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS investigations (
    id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL,
    identity_hash TEXT NOT NULL,
    scope_json TEXT NOT NULL,
    latest_version INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_inv_hash ON investigations(identity_hash);

CREATE TABLE IF NOT EXISTS policies (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    allowed_environments TEXT NOT NULL,
    allowed_services TEXT NOT NULL,
    redaction_enabled INTEGER NOT NULL,
    retention_days INTEGER NOT NULL,
    raw_evidence_opt_in INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS capsules (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    situation TEXT NOT NULL,
    status TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    evidence_as_of INTEGER NOT NULL,
    delta_cursor INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    UNIQUE(investigation_id, version)
);
CREATE INDEX IF NOT EXISTS idx_cap_inv ON capsules(investigation_id);

CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY,
    capsule_id TEXT NOT NULL,
    claim_type TEXT NOT NULL,
    statement TEXT NOT NULL,
    confidence REAL NOT NULL,
    baseline TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_claim_cap ON claims(capsule_id);

CREATE TABLE IF NOT EXISTS evidence_refs (
    id TEXT PRIMARY KEY,
    capsule_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    source_backend TEXT NOT NULL,
    query_fingerprint TEXT NOT NULL,
    source_start INTEGER NOT NULL,
    source_end INTEGER NOT NULL,
    evaluated_at INTEGER NOT NULL,
    ref_id TEXT NOT NULL DEFAULT '',
    excerpt TEXT NOT NULL DEFAULT '',
    redactions_applied TEXT NOT NULL DEFAULT '[]',
    size_bytes INTEGER NOT NULL DEFAULT 0,
    deep_link TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_ev_cap ON evidence_refs(capsule_id);

CREATE TABLE IF NOT EXISTS claim_evidence (
    claim_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (claim_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS deltas (
    id TEXT PRIMARY KEY,
    capsule_id TEXT NOT NULL,
    investigation_id TEXT NOT NULL,
    from_version INTEGER NOT NULL,
    to_version INTEGER NOT NULL,
    changes_json TEXT NOT NULL,
    computed_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_delta_inv ON deltas(investigation_id);

CREATE TABLE IF NOT EXISTS savings_ledger (
    id TEXT PRIMARY KEY,
    investigation_id TEXT NOT NULL,
    capsule_id TEXT NOT NULL DEFAULT '',
    event TEXT NOT NULL,           -- create | reuse | refresh | drilldown | verify
    consumer TEXT NOT NULL DEFAULT '',
    source_bytes INTEGER NOT NULL DEFAULT 0,
    response_bytes INTEGER NOT NULL DEFAULT 0,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    cache_hit INTEGER NOT NULL DEFAULT 0,
    duplicate_queries_avoided INTEGER NOT NULL DEFAULT 0,
    est_tokens_saved INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ledger_inv ON savings_ledger(investigation_id);

CREATE TABLE IF NOT EXISTS consumers (
    id TEXT PRIMARY KEY,
    capsule_id TEXT NOT NULL,
    investigation_id TEXT NOT NULL,
    consumer TEXT NOT NULL,
    event TEXT NOT NULL,
    at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_consumer_cap ON consumers(capsule_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    at INTEGER NOT NULL
);
"""


class Store:
    def __init__(self, path: str = "tracedelta.db"):
        self.path = path
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self):
        self._conn.close()

    @contextmanager
    def tx(self):
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # ---- policies ---------------------------------------------------------
    def upsert_policy(self, p: Policy) -> None:
        with self.tx() as c:
            c.execute(
                """INSERT OR REPLACE INTO policies
                   (id,name,allowed_environments,allowed_services,redaction_enabled,
                    retention_days,raw_evidence_opt_in)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    p.id,
                    p.name,
                    json.dumps(p.allowed_environments),
                    json.dumps(p.allowed_services),
                    int(p.redaction_enabled),
                    p.retention_days,
                    int(p.raw_evidence_opt_in),
                ),
            )

    def get_policy(self, policy_id: str) -> Policy | None:
        r = self._conn.execute("SELECT * FROM policies WHERE id=?", (policy_id,)).fetchone()
        if not r:
            return None
        return Policy(
            id=r["id"],
            name=r["name"],
            allowed_environments=json.loads(r["allowed_environments"]),
            allowed_services=json.loads(r["allowed_services"]),
            redaction_enabled=bool(r["redaction_enabled"]),
            retention_days=r["retention_days"],
            raw_evidence_opt_in=bool(r["raw_evidence_opt_in"]),
        )

    # ---- investigations ---------------------------------------------------
    def create_investigation(self, inv: Investigation) -> None:
        with self.tx() as c:
            c.execute(
                """INSERT INTO investigations
                   (id,canonical_key,identity_hash,scope_json,latest_version,created_at)
                   VALUES (?,?,?,?,?,?)""",
                (inv.id, inv.canonical_key, inv.identity_hash, inv.scope_json,
                 inv.latest_version, inv.created_at),
            )

    def find_investigation_by_hash(self, identity_hash: str) -> Investigation | None:
        r = self._conn.execute(
            "SELECT * FROM investigations WHERE identity_hash=?", (identity_hash,)
        ).fetchone()
        return self._inv(r) if r else None

    def get_investigation(self, inv_id: str) -> Investigation | None:
        r = self._conn.execute("SELECT * FROM investigations WHERE id=?", (inv_id,)).fetchone()
        return self._inv(r) if r else None

    def all_investigations(self) -> list[Investigation]:
        rows = self._conn.execute(
            "SELECT * FROM investigations ORDER BY created_at DESC"
        ).fetchall()
        return [self._inv(r) for r in rows]

    def set_latest_version(self, inv_id: str, version: int) -> None:
        with self.tx() as c:
            c.execute(
                "UPDATE investigations SET latest_version=? WHERE id=?", (version, inv_id)
            )

    @staticmethod
    def _inv(r: sqlite3.Row) -> Investigation:
        return Investigation(
            id=r["id"],
            canonical_key=r["canonical_key"],
            identity_hash=r["identity_hash"],
            scope_json=r["scope_json"],
            latest_version=r["latest_version"],
            created_at=r["created_at"],
        )

    # ---- capsules ---------------------------------------------------------
    def save_capsule(self, cap: Capsule, evidence: list[EvidenceRef]) -> None:
        with self.tx() as c:
            c.execute(
                """INSERT INTO capsules
                   (id,investigation_id,version,situation,status,policy_id,
                    evidence_as_of,delta_cursor,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (cap.id, cap.investigation_id, cap.version, cap.situation, cap.status,
                 cap.policy_id, cap.evidence_as_of, cap.delta_cursor, cap.created_at),
            )
            for ev in evidence:
                row = ev.to_row()
                row["capsule_id"] = cap.id
                c.execute(
                    """INSERT INTO evidence_refs
                       (id,capsule_id,kind,source_backend,query_fingerprint,source_start,
                        source_end,evaluated_at,ref_id,excerpt,redactions_applied,size_bytes,deep_link)
                       VALUES (:id,:capsule_id,:kind,:source_backend,:query_fingerprint,
                       :source_start,:source_end,:evaluated_at,:ref_id,:excerpt,
                       :redactions_applied,:size_bytes,:deep_link)""",
                    row,
                )
            for cl in cap.claims:
                c.execute(
                    """INSERT INTO claims (id,capsule_id,claim_type,statement,confidence,baseline)
                       VALUES (:id,:capsule_id,:claim_type,:statement,:confidence,:baseline)""",
                    {**cl.to_row(), "capsule_id": cap.id},
                )
                for ev_id in cl.evidence_ids:
                    c.execute(
                        "INSERT OR IGNORE INTO claim_evidence (claim_id,evidence_id) VALUES (?,?)",
                        (cl.id, ev_id),
                    )

    def get_capsule(self, capsule_id: str) -> Capsule | None:
        r = self._conn.execute("SELECT * FROM capsules WHERE id=?", (capsule_id,)).fetchone()
        return self._hydrate_capsule(r) if r else None

    def get_capsule_version(self, inv_id: str, version: int) -> Capsule | None:
        r = self._conn.execute(
            "SELECT * FROM capsules WHERE investigation_id=? AND version=?", (inv_id, version)
        ).fetchone()
        return self._hydrate_capsule(r) if r else None

    def latest_capsule(self, inv_id: str) -> Capsule | None:
        r = self._conn.execute(
            "SELECT * FROM capsules WHERE investigation_id=? ORDER BY version DESC LIMIT 1",
            (inv_id,),
        ).fetchone()
        return self._hydrate_capsule(r) if r else None

    def list_capsule_versions(self, inv_id: str) -> list[Capsule]:
        rows = self._conn.execute(
            "SELECT * FROM capsules WHERE investigation_id=? ORDER BY version ASC", (inv_id,)
        ).fetchall()
        return [self._hydrate_capsule(r) for r in rows]

    def _hydrate_capsule(self, r: sqlite3.Row) -> Capsule:
        claims = self._claims_for(r["id"])
        return Capsule(
            id=r["id"],
            investigation_id=r["investigation_id"],
            version=r["version"],
            situation=r["situation"],
            status=r["status"],
            policy_id=r["policy_id"],
            evidence_as_of=r["evidence_as_of"],
            delta_cursor=r["delta_cursor"],
            created_at=r["created_at"],
            claims=claims,
        )

    def _claims_for(self, capsule_id: str) -> list[Claim]:
        rows = self._conn.execute(
            "SELECT * FROM claims WHERE capsule_id=?", (capsule_id,)
        ).fetchall()
        out: list[Claim] = []
        for r in rows:
            ev_ids = [
                x["evidence_id"]
                for x in self._conn.execute(
                    "SELECT evidence_id FROM claim_evidence WHERE claim_id=?", (r["id"],)
                ).fetchall()
            ]
            out.append(
                Claim(
                    id=r["id"],
                    claim_type=r["claim_type"],
                    statement=r["statement"],
                    confidence=r["confidence"],
                    baseline=r["baseline"],
                    evidence_ids=ev_ids,
                )
            )
        return out

    def get_evidence(self, evidence_id: str) -> EvidenceRef | None:
        r = self._conn.execute(
            "SELECT * FROM evidence_refs WHERE id=?", (evidence_id,)
        ).fetchone()
        return self._evidence(r) if r else None

    def evidence_for_capsule(self, capsule_id: str) -> list[EvidenceRef]:
        rows = self._conn.execute(
            "SELECT * FROM evidence_refs WHERE capsule_id=?", (capsule_id,)
        ).fetchall()
        return [self._evidence(r) for r in rows]

    @staticmethod
    def _evidence(r: sqlite3.Row) -> EvidenceRef:
        return EvidenceRef(
            id=r["id"],
            kind=r["kind"],
            source_backend=r["source_backend"],
            query_fingerprint=r["query_fingerprint"],
            source_start=r["source_start"],
            source_end=r["source_end"],
            evaluated_at=r["evaluated_at"],
            ref_id=r["ref_id"],
            excerpt=r["excerpt"],
            redactions_applied=json.loads(r["redactions_applied"]),
            size_bytes=r["size_bytes"],
            deep_link=r["deep_link"],
        )

    # ---- deltas -----------------------------------------------------------
    def save_delta(self, delta: Delta) -> None:
        changes = [
            {"op": c.op, "claim_type": c.claim_type, "statement": c.statement, "detail": c.detail}
            for c in delta.changes
        ]
        with self.tx() as c:
            c.execute(
                """INSERT INTO deltas
                   (id,capsule_id,investigation_id,from_version,to_version,changes_json,computed_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (delta.id, delta.capsule_id, delta.investigation_id, delta.from_version,
                 delta.to_version, json.dumps(changes), delta.computed_at),
            )

    # ---- savings + consumers + audit -------------------------------------
    def record_savings(self, **kw) -> None:
        from .models import new_id, now

        with self.tx() as c:
            c.execute(
                """INSERT INTO savings_ledger
                   (id,investigation_id,capsule_id,event,consumer,source_bytes,response_bytes,
                    tool_calls,cache_hit,duplicate_queries_avoided,est_tokens_saved,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    new_id("sv"),
                    kw.get("investigation_id", ""),
                    kw.get("capsule_id", ""),
                    kw["event"],
                    kw.get("consumer", ""),
                    kw.get("source_bytes", 0),
                    kw.get("response_bytes", 0),
                    kw.get("tool_calls", 0),
                    int(kw.get("cache_hit", False)),
                    kw.get("duplicate_queries_avoided", 0),
                    kw.get("est_tokens_saved", 0),
                    now(),
                ),
            )

    def savings_rows(self, since: int = 0) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM savings_ledger WHERE created_at>=? ORDER BY created_at ASC", (since,)
        ).fetchall()

    def record_consumer(self, capsule_id: str, investigation_id: str, consumer: str, event: str) -> None:
        from .models import new_id, now

        with self.tx() as c:
            c.execute(
                "INSERT INTO consumers (id,capsule_id,investigation_id,consumer,event,at) VALUES (?,?,?,?,?,?)",
                (new_id("cons"), capsule_id, investigation_id, consumer or "anonymous", event, now()),
            )

    def consumers_for(self, capsule_id: str) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM consumers WHERE capsule_id=? ORDER BY at ASC", (capsule_id,)
        ).fetchall()

    def audit(self, actor: str, action: str, target: str, detail: str = "") -> None:
        from .models import now

        with self.tx() as c:
            c.execute(
                "INSERT INTO audit_log (actor,action,target,detail,at) VALUES (?,?,?,?,?)",
                (actor or "anonymous", action, target, detail, now()),
            )

"""TraceDelta web workspace — inspect, not chat.

A focused capsule inspector over the same SQLite store the MCP server writes to.
It surfaces situation / typed claims / evidence drawer / timeline / version deltas
/ consumers / savings, plus honest stale and backend-unavailable states. Static
single-page front-end (no build step) + a small read-mostly JSON API.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..db import Store
from ..identity import scope_from_json
from ..models import now
from ..service import TraceDeltaService
from ..signoz.fixture import FixtureSigNoz

_STATIC = Path(__file__).parent / "static"
_DB = os.getenv("TRACEDELTA_DB", "tracedelta.db")

app = FastAPI(title="TraceDelta", docs_url="/api/docs")
_service = TraceDeltaService(store=Store(_DB), backend=FixtureSigNoz())


def svc() -> TraceDeltaService:
    return _service


@app.get("/api/investigations")
def investigations():
    s = svc()
    out = []
    for inv in s.store.all_investigations():
        cap = s.store.latest_capsule(inv.id)
        if not cap:
            continue
        scope = scope_from_json(inv.scope_json)
        out.append({
            "investigation_id": inv.id,
            "capsule_id": cap.id,
            "canonical_key": inv.canonical_key,
            "version": cap.version,
            "situation": cap.situation,
            "services": list(scope.services),
            "environment": scope.environment,
            "symptom": f"{scope.symptom_kind}:{scope.symptom_signature}",
            "age_seconds": now() - cap.evidence_as_of,
            "stale": s._is_stale(cap),
            "versions": [c.version for c in s.store.list_capsule_versions(inv.id)],
        })
    return out


@app.get("/api/capsule/{capsule_id}")
def capsule(capsule_id: str):
    r = svc().get_capsule(capsule_id, consumer="web-ui", detail="full")
    if r["status"] != "ok":
        return JSONResponse(r, status_code=404)
    return r["capsule"]


@app.get("/api/investigation/{investigation_id}/version/{version}")
def capsule_version(investigation_id: str, version: int):
    s = svc()
    cap = s.store.get_capsule_version(investigation_id, version)
    if not cap:
        return JSONResponse({"status": "not_found"}, status_code=404)
    return capsule(cap.id)


@app.get("/api/compare")
def compare(a: str, b: str):
    return svc().compare_capsules(a, b)


@app.post("/api/verify")
def verify(payload: dict):
    return svc().verify_claim(payload["capsule_id"], payload["claim_id"], consumer="web-ui")


@app.post("/api/drilldown")
def drilldown(payload: dict):
    return svc().drill_down(payload["capsule_id"], payload["evidence_id"],
                            fields=payload.get("fields"), consumer="web-ui")


@app.post("/api/refresh")
def refresh(payload: dict):
    return svc().refresh_capsule(capsule_id=payload.get("capsule_id", ""),
                                 investigation_id=payload.get("investigation_id", ""),
                                 consumer="web-ui")


@app.get("/api/savings")
def savings():
    return svc().report_savings()


@app.get("/api/consumers/{capsule_id}")
def consumers(capsule_id: str):
    rows = svc().store.consumers_for(capsule_id)
    return [{"consumer": r["consumer"], "event": r["event"], "at": r["at"]} for r in rows]


@app.get("/")
def index():
    return FileResponse(_STATIC / "index.html")


if _STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")


def main() -> None:
    import uvicorn

    uvicorn.run(app, host=os.getenv("WEB_HOST", "127.0.0.1"),
                port=int(os.getenv("WEB_PORT", "8700")))


if __name__ == "__main__":
    main()

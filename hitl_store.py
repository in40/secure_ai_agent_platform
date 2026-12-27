"""HITL-согласование: файловое хранилище запросов (общее для ноды и роутера).

Состояние — JSON-файлы в LANGFLOW_CONFIG_DIR/data/approvals/<id>.json, чтобы
работало между воркерами uvicorn (LANGFLOW_WORKERS>1).
"""

import json
import os
import time
import uuid
from pathlib import Path

ROOT = Path(os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow")) / "data" / "approvals"


def _path(rid: str) -> Path:
    return ROOT / f"{rid}.json"


def create(message: str, requested_by: str = "", meta: dict | None = None) -> dict:
    ROOT.mkdir(parents=True, exist_ok=True)
    rec = {
        "id": uuid.uuid4().hex[:12],
        "message": message,
        "requested_by": requested_by,
        "meta": meta or {},
        "status": "pending",
        "decided_by": None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "decided_at": None,
    }
    _path(rec["id"]).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return rec


def get(rid: str) -> dict | None:
    p = _path(rid)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def list_all(status: str | None = None) -> list[dict]:
    if not ROOT.is_dir():
        return []
    out = []
    for p in ROOT.glob("*.json"):
        try:
            rec = json.loads(p.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if status is None or rec.get("status") == status:
            out.append(rec)
    return sorted(out, key=lambda r: r.get("created_at", ""), reverse=True)


def decide(rid: str, decision: str, by: str) -> dict | None:
    rec = get(rid)
    if rec is None or rec["status"] != "pending":
        return rec
    rec["status"] = decision  # approved | denied
    rec["decided_by"] = by
    rec["decided_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _path(rid).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return rec

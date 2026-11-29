"""Append-only audit trail for the once-only demo.

Audit middleware, not a model behavior: every tool call, refusal, discrepancy,
and confirmation is written here by the harness around the tool call, never by
the model. Phase 1 sink is an append-only JSONL file; Phase 2 adds the Agent
Ops & Metrics sink without changing the schema.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PATH = REPO_ROOT / "outputs" / "audit.jsonl"

_SCHEMA = [
    "ts", "actor", "action", "case_id", "purpose_tag", "fields_requested",
    "fields_returned", "sources", "outcome", "clause", "registry_version",
    "model_version",
]


def audit_path() -> Path:
    return Path(os.environ.get("ONCE_ONLY_AUDIT_PATH") or DEFAULT_PATH)


def log_event(event: dict) -> dict:
    """Append one audit event; fills defaults and normalizes the schema."""
    record = {key: None for key in _SCHEMA}
    record.update(event)
    if record.get("ts") is None:
        record["ts"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path = audit_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def tail(limit: int = 100) -> list[dict]:
    path = audit_path()
    if not path.is_file():
        return []
    lines = path.read_text().strip().splitlines()
    return [json.loads(line) for line in lines[-limit:]]


def reset() -> int:
    """Clear the trail (demo reset); returns the number of events removed."""
    path = audit_path()
    if not path.is_file():
        return 0
    count = len(path.read_text().strip().splitlines())
    path.unlink()
    return count


def audited(action: str, case_id: str = "", purpose_tag: str = ""):
    """Decorator: wraps a tool function, logs the call and outcome automatically."""

    def decorator(fn):
        def wrapper(*args, actor: str = "case-agent", registry_version: str = "", model_version: str = "", **kwargs):
            fields_requested = kwargs.get("fields") or []
            try:
                result = fn(*args, **kwargs)
                outcome = result.get("status", "ok") if isinstance(result, dict) else "ok"
                sources = result.get("sources", []) if isinstance(result, dict) else []
                fields_returned = result.get("fields_returned", []) if isinstance(result, dict) else []
                clause = result.get("clause") if isinstance(result, dict) else None
                log_event({
                    "actor": actor, "action": action, "case_id": case_id,
                    "purpose_tag": purpose_tag, "fields_requested": fields_requested,
                    "fields_returned": fields_returned, "sources": sources,
                    "outcome": outcome, "clause": clause,
                    "registry_version": registry_version, "model_version": model_version,
                })
                return result
            except Exception as error:  # noqa: BLE001 - failures are audit events too
                log_event({
                    "actor": actor, "action": action, "case_id": case_id,
                    "purpose_tag": purpose_tag, "fields_requested": fields_requested,
                    "outcome": "error", "clause": None,
                    "registry_version": registry_version, "model_version": model_version,
                    "fields_returned": [], "sources": [],
                })
                raise

        return wrapper

    return decorator

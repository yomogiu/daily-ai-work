"""Shared session observations in the work vault, keyed by native client and ID."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from workvault import create_once, source_hash, validate_slug, vault_path


def observe(client, native_id, task, state, *, project=None, parent=None, result=None):
    """Append one observation. Only report states actually supplied by the runtime."""
    if client not in {"codex", "claude"} or not isinstance(native_id, str) or not native_id.strip():
        raise ValueError("Use the native client and its nonempty session or worker ID.")
    if state not in {"running", "idle", "blocked", "completed", "failed", "unreachable"}:
        raise ValueError("Unknown session state")
    if project:
        validate_slug(project)
    if not isinstance(task, str) or not task.strip():
        raise ValueError("Supply a short task description.")
    key = source_hash(json.dumps([client, parent, native_id]))
    now = datetime.now(timezone.utc)
    row = dict(client=client, native_id=native_id, task=task, state=state, project=project,
               parent=parent, result=result, observed_at=now.isoformat())
    name = now.strftime("%Y%m%dT%H%M%S%fZ-") + uuid4().hex + ".json"
    create_once(vault_path("commands", "_sessions", key, name), json.dumps(row))
    return key


def snapshot(*, stale_after=timedelta(minutes=30)):
    """Show last observation, its age, and native state without guessing liveness."""
    now = datetime.now(timezone.utc)
    rows = []
    folder = vault_path("commands", "_sessions")
    for group in sorted(folder.glob("*")):
        if not group.is_dir() or group.resolve() != group:
            continue
        latest = max(group.glob("*.json"), default=None)
        if latest is None:
            continue
        row = json.loads(vault_path("commands", "_sessions", group.name, latest.name).read_text(encoding="utf-8"))
        age = now - datetime.fromisoformat(row["observed_at"])
        row["stale"] = row["state"] not in {"completed", "failed"} and age >= stale_after
        rows.append(row)
    return sorted(rows, key=lambda row: row["observed_at"], reverse=True)

"""Shared session observations in the work vault, keyed by native client and ID."""
import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from workvault import create_once, source_hash, validate_slug, vault_path

_OMITTED = object()
_TERMINAL = {"completed", "failed", "interrupted"}


def observe(client, native_id, task, state, *, project=_OMITTED, parent=None, result=_OMITTED):
    """Append one observation. Omitted project/result carry forward; None clears them."""
    if client not in {"codex", "claude"} or not isinstance(native_id, str) or not native_id.strip():
        raise ValueError("Use the native client and its nonempty session or worker ID.")
    if state not in _TERMINAL | {"running", "idle", "blocked", "unreachable"}:
        raise ValueError("Unknown session state")
    if project is not _OMITTED and project is not None:
        validate_slug(project)
    if not isinstance(task, str) or not task.strip():
        raise ValueError("Supply a short task description.")
    key = source_hash(json.dumps([client, parent, native_id]))
    now = datetime.now(timezone.utc)
    row = dict(client=client, native_id=native_id, task=task, state=state,
               parent=parent, observed_at=now.isoformat())
    if project is not _OMITTED:
        row["project"] = project
    if result is not _OMITTED:
        row["result"] = result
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
        # Merge the append-only observations at read time so concurrent partial
        # refreshes cannot overwrite another observer's result or project.
        row = {}
        for entry in sorted(group.glob("*.json"), reverse=True):
            path = vault_path("commands", "_sessions", group.name, entry.name)
            observed = json.loads(path.read_text(encoding="utf-8"))
            if not row:
                row = observed
            else:
                for field in ("project", "result"):
                    if field in observed:
                        row.setdefault(field, observed[field])
            if "project" in row and "result" in row:
                break
        if not row:
            continue
        row.setdefault("project", None)
        row.setdefault("result", None)
        age = now - datetime.fromisoformat(row["observed_at"])
        row["stale"] = row["state"] not in _TERMINAL and age >= stale_after
        rows.append(row)
    return sorted(rows, key=lambda row: row["observed_at"], reverse=True)

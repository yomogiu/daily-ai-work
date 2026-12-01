"""Project records, command transcripts, and review checkpoints in the work vault."""

import hashlib
import json
import os
import re
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path


def settings_path():
    if os.environ.get("DAILY_AI_WORK_CONFIG"):
        return Path(os.environ["DAILY_AI_WORK_CONFIG"]).expanduser().resolve()
    if sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"])
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "daily-ai-work" / "today.json"


def settings():
    path = settings_path()
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as stream:
        config = json.load(stream)
    if not isinstance(config, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return config


def vault_root():
    value = settings().get("vault")
    if not value:
        raise ValueError("Set the Obsidian work vault with bootstrap.py --vault PATH.")
    root = Path(value)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("The configured vault must be an existing absolute directory.")
    return root.resolve()


def _now():
    return datetime.now(timezone.utc).isoformat()


def validate_slug(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value):
        raise ValueError("Use a lowercase command or project slug (letters, digits, hyphen, underscore).")
    if re.fullmatch(r"con|aux|nul|prn|com[0-9]|lpt[0-9]", value):
        raise ValueError("Reserved Windows filename")
    return value


def vault_path(*parts):
    root = vault_root()
    path = root.joinpath(*parts)
    if not path.is_relative_to(root) or path.resolve() != path:
        raise ValueError("Vault destination must be inside the vault without symlink redirects.")
    return path


def atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(data)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def create_once(path, content):
    """Publish complete UTF-8 bytes once, including when two sessions race."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        temp.write_bytes(content.encode("utf-8"))
        if os.name == "nt":
            os.rename(temp, path)
        else:
            os.link(temp, path)
        return True
    except FileExistsError:
        return False
    finally:
        temp.unlink(missing_ok=True)


def source_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _transcript(run):
    command, separator, key = run.partition("/")
    if not separator or not re.fullmatch(r"\d{8}T\d{6}Z-[0-9a-f]{32}", key):
        raise ValueError("Use the run identifier returned by begin_run().")
    return vault_path("commands", validate_slug(command), "transcripts", key + ".md")


def begin_run(command, agent):
    """Start one instrumented workplace command. Retain this ID across tool calls."""
    command = validate_slug(command)
    if command in {"projects", "inbox", "commands"}:
        raise ValueError("Command name conflicts with a reserved vault folder")
    key = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex
    run = f"{command}/{key}"
    create_once(vault_path("commands", command, "learnings.md"),
            f"# {command} learnings\n\nRecord reviewed corrections with their run IDs and expected behavior.\n")
    transcript = _transcript(run)
    create_once(transcript, f"# /{command} · {key}\n\n")
    record(run, "started", agent)
    return run


def record(run, kind, summary, *, project=None, sources=()):
    """Append an observable action, proposal, result, or feedback as one JSON record."""
    if kind not in {"started", "coverage", "proposal", "action", "outcome", "feedback", "error", "finished"}:
        raise ValueError("Unknown transcript event kind")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("An event needs a summary")
    if project:
        validate_slug(project)
    if isinstance(sources, str):
        raise ValueError("Pass source references as a sequence")
    row = dict(schema=1, run=run, at=_now(), kind=kind, summary=summary,
               project=project, sources=list(sources))
    path = _transcript(run)
    if not path.is_file():
        raise ValueError("Unknown command run")
    with path.open("a", encoding="utf-8") as stream:
        stream.write("- " + json.dumps(row, ensure_ascii=False) + "\n")


def mail_window(scope, first_start, end):
    return review_start("_mail", scope, first_start, end)


def review_start(collection, scope, first_start, end):
    """Freeze the first baseline and resume from completed reviews of this source."""
    if collection not in {"_mail", "_chat"}:
        raise ValueError("Unknown review collection")
    folder = vault_path("commands", collection, validate_slug(scope))
    baseline = vault_path("commands", collection, scope, "baseline.json")
    create_once(baseline, json.dumps(first_start.isoformat()))
    start = datetime.fromisoformat(json.loads(baseline.read_text(encoding="utf-8")))
    for receipt in folder.glob("*.review.json"):
        data = json.loads(receipt.read_text(encoding="utf-8"))
        start = max(start, datetime.fromisoformat(data["end"]))
    if start > end:
        raise ValueError("Review checkpoint is ahead of workstation time.")
    return start


def stage_mail(run, scope, start, end, count):
    """A successful fetch is eligible for acknowledgement only after review."""
    path = _transcript(run)
    if not path.is_file():
        raise ValueError("Unknown command run")
    coverage = dict(scope=validate_slug(scope), start=start.isoformat(), end=end.isoformat(), count=count)
    if not create_once(path.with_suffix(".mail.json"), json.dumps(coverage)):
        raise ValueError("This run already fetched mail. Start a new run to repeat the fetch.")
    record(run, "coverage", f"Fetched {count} mail items from {coverage['start']} through {coverage['end']}.")


def plan_chat(run, project, target, first_start, end):
    """Freeze this run's review interval for one configured conversation."""
    transcript = _transcript(run)
    if not transcript.is_file():
        raise ValueError("Unknown command run")
    scope = source_hash(json.dumps([project, target], sort_keys=True))
    path = transcript.with_suffix(f".{scope}.chat.json")
    if not path.is_file():
        start = review_start("_chat", scope, first_start, end)
        plan = dict(project=project, **target, scope=scope, start=start.isoformat(), end=end.isoformat())
        create_once(path, json.dumps(plan))
    return json.loads(path.read_text(encoding="utf-8"))


def finish_run(run, output, *, reviewed_mail=False, reviewed_chats=()):
    """Persist the inline output before acknowledging a fully reviewed mail batch."""
    transcript = _transcript(run)
    if not transcript.is_file() or not isinstance(output, str) or not output.strip():
        raise ValueError("An existing run and its nonempty final output are required.")
    command, key = run.split("/")
    # Use a dedicated output folder per command. Never overwrite a prior run.
    path = vault_path(command, key + ".md")
    relative = path.relative_to(vault_root()).as_posix()
    coverage = None
    if reviewed_mail:
        coverage = json.loads(transcript.with_suffix(".mail.json").read_text(encoding="utf-8"))
    chat_windows = []
    for scope in sorted(set(reviewed_chats)):
        if not re.fullmatch(r"[a-f0-9]{64}", scope):
            raise ValueError("Use the scope from a planned chat review.")
        chat_windows.append(json.loads(transcript.with_suffix(f".{scope}.chat.json").read_text(encoding="utf-8")))
    if not create_once(path, output) and path.read_bytes() != output.encode():
        raise ValueError("This run already has a different output.")
    status = "Output saved; mail review " + ("complete." if reviewed_mail else "unacknowledged.")
    if chat_windows:
        status += " Reviewed chat scopes: " + ", ".join(w["scope"] for w in chat_windows)
    finished = [row for row in events(run) if row["kind"] == "finished"]
    if not finished:
        record(run, "finished", status, sources=[relative])
    elif finished[-1]["summary"] != status:
        raise ValueError("Run already finished with a different review status.")
    if coverage:
        receipt = vault_path("commands", "_mail", validate_slug(coverage["scope"]), key + ".review.json")
        create_once(receipt, json.dumps(dict(**coverage, run=run, output=relative)))
    for window in chat_windows:
        receipt = vault_path("commands", "_chat", window["scope"], key + ".review.json")
        create_once(receipt, json.dumps(dict(**window, run=run, output=relative)))
    return relative


def store_meeting(project, reference, title, transcript):
    """Keep an available source transcript verbatim in its project; return the note path."""
    if not all(isinstance(v, str) and v.strip() for v in (reference, title, transcript)):
        raise ValueError("Supply a stable meeting reference, title, and actual transcript.")
    project = validate_slug(project)
    folder = ("projects", project, "meetings")
    path = vault_path(*folder, source_hash(reference) + ".md")
    content = f"# {title}\n\nSource: {reference}\n\n{transcript}"
    if not create_once(path, content) and path.read_bytes() != content.encode():
        raise ValueError("Meeting already exists with different content; review its revision.")
    return path.relative_to(vault_root()).as_posix()


def events(run):
    """Return the structured observable events from a command transcript for evaluation."""
    return [json.loads(line[2:]) for line in _transcript(run).read_text(encoding="utf-8").split("\n")
            if line.startswith("- ")]


def register_learning(run, correction, expected):
    """Record a reviewed correction for this command with its originating run."""
    if not all(isinstance(v, str) and v.strip() for v in (correction, expected)):
        raise ValueError("Supply both the observed correction and the expected behavior.")
    path = _transcript(run)
    if not path.is_file():
        raise ValueError("Unknown command run")
    command = run.split("/")[0]
    learnings = vault_path("commands", command, "learnings.md")
    link = path.relative_to(vault_root()).with_suffix("").as_posix()
    entry = f"- [[{link}|{run}]] · {correction.strip()} → {expected.strip()}\n"
    if entry not in learnings.read_text(encoding="utf-8"):
        with learnings.open("a", encoding="utf-8") as stream:
            stream.write(entry)
        record(run, "feedback", expected, sources=[f"commands/{command}/learnings.md"])

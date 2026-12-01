"""Local sources for the workplace today skill. All Outlook operations are reads."""

import hashlib
import os
import re
import sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from workvault import settings, settings_path, vault_root
import workvault


def overnight_window(cutoff="18:00", now=None):
    """Previous calendar evening through now, using workstation local time."""
    end = now if now is not None else datetime.now().astimezone()
    if end.tzinfo is None:
        raise ValueError("now must have a timezone")
    # Localize yesterday separately so a DST transition overnight is respected.
    yesterday = end.astimezone().date() - timedelta(days=1)
    start = datetime.combine(yesterday, time.fromisoformat(cutoff)).astimezone()
    return start, end


def outlook_inbox():
    mailbox = settings().get("mailbox")
    if not mailbox:
        raise ValueError("Select the Outlook account with bootstrap.py --mailbox ADDRESS.")
    if sys.platform != "win32":
        raise RuntimeError("Overnight mail requires classic Outlook running on this Windows desktop.")
    from win32com.client import GetActiveObject

    namespace = GetActiveObject("Outlook.Application").Session
    matches = [a for a in namespace.Accounts if str(a.SmtpAddress).casefold() == mailbox.casefold()]
    if len(matches) != 1:
        raise RuntimeError("The configured address must match exactly one signed-in Outlook account.")
    store = matches[0].DeliveryStore
    if store is None:
        raise RuntimeError("The configured account has no accessible delivery store.")
    inbox = store.GetDefaultFolder(6)  # olFolderInbox
    if inbox is None:
        raise RuntimeError("Outlook could not resolve the configured account's Inbox.")
    return inbox


def _source_ref(store_id, entry_id):
    return hashlib.sha256(f"{store_id}\0{entry_id}".encode()).hexdigest()


def overnight_mail():
    """Return the exact coverage window and mail headers, newest first."""
    start, end = overnight_window(settings().get("cutoff", "18:00"))
    inbox = outlook_inbox()
    store_id = inbox.StoreID
    messages = _folder_messages(inbox, store_id, start, end)
    return dict(start=start.isoformat(), end=end.isoformat(), messages=messages)


def _folder_messages(folder, store_id, start, end):
    items = folder.Items
    items.Sort("[ReceivedTime]", True)
    messages = []
    for item in items:
        if item.Class != 43 or not item.Sent:  # olMail; skip undelivered drafts in other folders
            continue
        # MAPI's delivery timestamp is UTC. Outlook's ReceivedTime is a
        # local wall clock carried in a COM DATE without a timezone.
        delivery = item.PropertyAccessor.GetProperty("http://schemas.microsoft.com/mapi/proptag/0x0E060040")
        received = delivery.replace(tzinfo=timezone.utc)
        if received < start:
            break
        if received < end:
            entry_id = item.EntryID
            messages.append(dict(entry_id=entry_id, source=_source_ref(store_id, entry_id),
                                 folder_id=folder.EntryID, received=received.astimezone().isoformat(),
                                 sender=item.SenderName, subject=item.Subject))
    return messages


def _received_folders(store):
    # Inspect the actual folder type to exclude virtual search results.
    excluded = set()
    for kind in (4, 5, 16):  # Outbox, Sent Items, Drafts
        folder = store.GetDefaultFolder(kind)
        if folder is not None:
            excluded.add(folder.EntryID)
    pending = [store.GetRootFolder()]
    while pending:
        folder = pending.pop()
        folder_type = folder.PropertyAccessor.GetProperty("http://schemas.microsoft.com/mapi/proptag/0x36010003")
        if folder_type == 2:  # FOLDER_SEARCH
            continue
        pending.extend(folder.Folders)
        if folder.DefaultItemType == 0 and folder.EntryID not in excluded:
            yield folder


def mail_since_review(run):
    """Fetch every received MailItem in the selected delivery store's mail folders."""
    first_start, end = overnight_window(settings().get("cutoff", "18:00"))
    inbox = outlook_inbox()
    store_id = inbox.StoreID
    scope = _source_ref(settings()["mailbox"].casefold(), store_id)
    start = workvault.mail_window(scope, first_start, end)
    messages = {}
    for folder in _received_folders(inbox.Store):
        for message in _folder_messages(folder, store_id, start, end):
            messages[message["source"]] = message
    ordered = sorted(messages.values(), key=lambda m: datetime.fromisoformat(m["received"]), reverse=True)
    workvault.stage_mail(run, scope, start, end, len(ordered))
    return dict(start=start.isoformat(), end=end.isoformat(), messages=ordered)


def _reviewed_message(entry_id, folder_id):
    inbox = outlook_inbox()
    item = inbox.Session.GetItemFromID(entry_id, inbox.StoreID)
    if item.Class != 43 or item.Parent.EntryID != (folder_id or inbox.EntryID):
        raise ValueError("The message is no longer in the reviewed folder.")
    return item


def mail_excerpt(entry_id, offset=0, *, folder_id=None):
    """Read a bounded plain-text excerpt of a message in its reviewed folder."""
    if not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a nonnegative integer")
    item = _reviewed_message(entry_id, folder_id)
    body = item.Body or ""
    stop = offset + 2000
    return dict(text=body[offset:stop], next_offset=stop if stop < len(body) else None)


_TASK = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\[([ /])\]\s+(.+)")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_SOURCE = re.compile(r"^outlook_source: ([0-9a-f]{64})$")


def _inspect_note(note, relative, tasks, sources, captures):
    fence = ""
    frontmatter = False
    with note.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            stripped = line.strip()
            if number == 1 and stripped == "---":
                frontmatter = True
                continue
            if frontmatter:
                source = _SOURCE.fullmatch(stripped)
                capture = re.fullmatch(r"capture_id: ([0-9a-f]{64})", stripped)
                if capture:
                    captures.add(capture[1])
                if source:
                    sources.add(source[1])
                if stripped in ("---", "..."):
                    frontmatter = False
                continue
            delimiter = _FENCE.match(line)
            if delimiter:
                run, tail = delimiter.groups()
                if not fence:
                    fence = run
                elif run.startswith(fence) and not tail.strip():
                    fence = ""
                continue
            match = _TASK.match(line)
            if match and not fence:
                task = dict(note=relative, line=number, status=match[1], task=match[2].strip())
                parts = Path(relative).parts
                if len(parts) >= 3 and parts[0] == "projects":
                    task.update(project=parts[1], priority="P2")
                priority = re.search(r"(?:^|\s)#(p[123])\b", task["task"], re.I)
                if priority:
                    task["priority"] = priority[1].upper()
                tasks.append(task)


def _raise_walk_error(error):
    raise error


def vault_tasks():
    """Read pending Markdown checkboxes and source references, including completed captures."""
    root = vault_root()
    tasks = []
    sources = set()
    captures = set()
    for parent, dirs, files in os.walk(root, onerror=_raise_walk_error):
        folder = Path(parent)
        relative_dir = folder.relative_to(root).parts
        if not relative_dir:
            reserved = {"commands", "today", "eod"}
            # Other workplace commands also have their own output directories.
            command_root = root / "commands"
            if command_root.is_dir() and not command_root.is_symlink():
                reserved.update(p.name for p in command_root.iterdir() if (p / "transcripts").is_dir())
            dirs[:] = [d for d in dirs if d not in reserved]
        if len(relative_dir) == 2 and relative_dir[0] == "projects":
            dirs[:] = [d for d in dirs if d != "meetings"]
        dirs[:] = sorted(
            d for d in dirs if not d.startswith(".") and (folder / d).resolve() == (folder / d)
        )
        for name in sorted(files):
            note = folder / name
            if name.lower() in {"agents.md", "learnings.md"} or name.startswith(".") or note.suffix.lower() != ".md" or note.is_symlink():
                continue
            _inspect_note(note, note.relative_to(root).as_posix(), tasks, sources, captures)
    return dict(tasks=tasks, captured_sources=sorted(sources), capture_ids=sorted(captures))


def capture_tasks(source, actions):
    """Create one Obsidian note per email, preserving existing captures on retries."""
    if not isinstance(source, str) or not re.fullmatch("[0-9a-f]{64}", source):
        raise ValueError("Use the source field from overnight_mail().")
    if not isinstance(actions, (list, tuple)) or not actions:
        raise ValueError("Supply the next actions as a nonempty list.")
    lines = []
    for action in actions:
        if not isinstance(action, str) or not action.strip() or len(action.splitlines()) != 1:
            raise ValueError("Each action must be a nonempty single line.")
        lines.append("- [ ] " + action.strip())
    root = vault_root()
    folder = root / "Today Inbox"
    if folder.resolve() != folder:
        raise ValueError("The Today Inbox directory must be inside the configured vault.")
    folder.mkdir(exist_ok=True)
    note = folder / f"Outlook-{source}.md"
    if source in vault_tasks()["captured_sources"]:
        return False
    content = "\n".join(["---", f"outlook_source: {source}", "---", "", *lines, ""])
    if not workvault.create_once(note, content):
        if source not in vault_tasks()["captured_sources"]:
            raise ValueError(f"An existing file occupies the capture path: {note.name}")
        return False
    return True


def register_tasks(origin, reference, actions, *, project=None, priority=None):
    """Register a source's actions for one project as (priority, text) or text entries."""
    if origin not in {"outlook", "slack", "teams", "meeting", "manual"} or not isinstance(reference, str) or not reference.strip():
        raise ValueError("Supply a supported origin and stable source reference.")
    if not isinstance(actions, (list, tuple)) or not actions:
        raise ValueError("Supply at least one action.")
    folder = ("projects", workvault.validate_slug(project), "tasks") if project else ("inbox", "tasks")
    # Reference already supplied by Outlook is a hash. Keep raw chat identifiers out of filenames.
    if origin == "outlook" and not re.fullmatch(r"[0-9a-f]{64}", reference):
        raise ValueError("Use Outlook's source hash.")
    source = reference if origin == "outlook" else workvault.source_hash(origin + "/" + reference)
    scope = project or ""
    capture = workvault.source_hash(f"{origin}/{source}/{scope}")
    path = workvault.vault_path(*folder, capture + ".md")
    lines = []
    for action in actions:
        level, text = (priority, action) if isinstance(action, str) else action
        level = level or ("P3" if origin in {"slack", "teams"} else "P2")
        if level not in {"P1", "P2", "P3"} or not isinstance(text, str) or not text.strip() or len(text.splitlines()) != 1:
            raise ValueError("Each task needs a single line and P1, P2, or P3 priority.")
        lines.append(f"- [ ] #{level.lower()} {text.strip()}")
    metadata = ["---", f"source_type: {origin}", f"capture_id: {capture}"]
    if project:
        metadata.append(f"project: {project}")
    # Keep a stable source reference on the note for project review and evals.
    reference_line = " ".join(reference.splitlines())
    metadata.extend(["---", "", f"Source ({origin}): {reference_line}", "", *lines, ""])
    known = vault_tasks()
    if capture in known["capture_ids"] or (origin == "outlook" and source in known["captured_sources"]):
        return False
    if not workvault.create_once(path, "\n".join(metadata)):
        if capture not in vault_tasks()["capture_ids"]:
            raise ValueError("An unrelated note occupies the task capture path.")
        return False
    return path.relative_to(vault_root()).as_posix()


def reply_draft(entry_id, *, folder_id=None):
    """Return an unsent native Reply for the exact reviewed message in the configured store."""
    return _reviewed_message(entry_id, folder_id).Reply()

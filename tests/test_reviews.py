import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import today
import workvault


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vault = self.root / "vault"
        self.vault.mkdir()
        config = self.root / "settings.json"
        config.write_text(json.dumps({"vault": str(self.vault), "mailbox": "work@example.test"}))
        env = patch.dict(os.environ, DAILY_AI_WORK_CONFIG=str(config))
        env.start()
        self.addCleanup(env.stop)
        self.end = datetime(2026, 10, 1, 9, tzinfo=timezone.utc)
        self.start = self.end - timedelta(hours=14)

    def test_failed_partial_and_overlapping_reviews_share_checkpoint(self):
        scope = "a" * 64
        def cursor():
            return workvault.mail_window(scope, self.start, self.end + timedelta(days=10))
        self.assertEqual(cursor(), self.start)
        older = workvault.begin_run("today", "codex")
        workvault.stage_mail(older, scope, self.start, self.end, 2)
        partial = workvault.begin_run("today", "claude")
        workvault.stage_mail(partial, scope, self.start, self.end, 2)
        workvault.finish_run(partial, "Mail body unavailable.", reviewed_mail=False)
        self.assertEqual(cursor(), self.start)
        later = self.end + timedelta(hours=8)
        eod = workvault.begin_run("eod", "claude")
        workvault.stage_mail(eod, scope, self.start, later, 3)
        output = workvault.finish_run(eod, "Evening closeout.", reviewed_mail=True)
        self.assertEqual((self.vault / output).read_text(), "Evening closeout.")
        self.assertEqual(cursor(), later)
        brief = workvault.finish_run(older, "Morning brief.", reviewed_mail=True)
        self.assertEqual(cursor(), later)
        self.assertEqual(brief, workvault.finish_run(older, "Morning brief.", reviewed_mail=True))
        self.assertEqual(sum(row["kind"] == "finished" for row in workvault.events(older)), 1)
        self.assertEqual(workvault.mail_window("b"*64, self.end, later), self.end)
        with self.assertRaises(ValueError):
            workvault.finish_run(older, "Changed output", reviewed_mail=True)
        self.assertEqual(cursor(), later)

    def test_folder_scope_dedup_and_exact_cutover(self):
        def folder(key, received, virtual=False, children=()):
            folder_props = Mock()
            folder_props.GetProperty.return_value = 2 if virtual else 1
            items = Mock()
            messages = []
            for ref, when in received:
                time_props = Mock()
                time_props.GetProperty.return_value = when.replace(tzinfo=None)
                messages.append(SimpleNamespace(Class=43, Sent=True, EntryID=ref, Subject=ref,
                                                SenderName="Sender", PropertyAccessor=time_props))
            items.__iter__ = lambda _: iter(messages)
            return SimpleNamespace(EntryID=key, DefaultItemType=0, Items=items, Folders=children,
                                   PropertyAccessor=folder_props)
        received = folder("Filed", [("next batch", self.end), ("expected", self.start)])
        virtual = folder("Search", [("duplicate", self.start)], virtual=True)
        sent = folder("Sent", [("outgoing", self.start)])
        root = folder("root", [], children=[received, virtual, sent])
        store = Mock()
        store.GetRootFolder.return_value = root
        store.GetDefaultFolder.side_effect = lambda kind: sent if kind == 5 else None
        inbox = SimpleNamespace(StoreID="id", Store=store)
        with patch.object(today, "outlook_inbox", return_value=inbox), patch.object(
                today, "overnight_window", return_value=(self.start, self.end)):
            run = workvault.begin_run("eod", "agent")
            batch = today.mail_since_review(run)
            self.assertEqual([m["entry_id"] for m in batch["messages"]], ["expected"])
            workvault.finish_run(run, "reviewed", reviewed_mail=True)
        with patch.object(today, "outlook_inbox", return_value=inbox), patch.object(
                today, "overnight_window", return_value=(self.start, self.end + timedelta(days=3))):
            run = workvault.begin_run("today", "agent")
            batch = today.mail_since_review(run)
            self.assertEqual(batch["start"], self.end.isoformat())
            self.assertEqual([m["entry_id"] for m in batch["messages"]], ["next batch"])

    def test_registry_transcripts_outputs_and_learnings(self):
        run = workvault.begin_run("today", "codex")
        proposal = "Review the launch\u2028with the owner"
        workvault.record(run, "proposal", proposal, project="launch", sources=["meeting-1"])
        source = "a" * 64
        today.register_tasks("outlook", source, [("P1", "Unblock release"), "Plan launch"], project="launch")
        self.assertFalse(today.register_tasks("outlook", source, ["Second copy"], project="launch"))
        note = today.register_tasks("slack", "thread-1", ["Share the link"], project="launch")
        self.assertIn("thread-1", (self.vault / note).read_text())
        today.register_tasks("teams", "thread-2", ["Confirm the room"])
        meeting = workvault.store_meeting("launch", "meeting-1", "Launch meeting", "- [ ] Quoted example")
        self.assertIn("projects/launch/meetings/", meeting)
        workvault.record(run, "action", "Captured meeting", project="launch", sources=[meeting])
        workvault.finish_run(run, "- [ ] Display only")
        workvault.register_learning(run, "An FYI became a task.", "Capture only a concrete ask.")
        learnings = (self.vault / "commands/today/learnings.md").read_text()
        self.assertIn(run, learnings)
        self.assertIn("Capture only a concrete ask.", learnings)
        self.assertEqual([r["kind"] for r in workvault.events(run)],
                         ["started", "proposal", "action", "finished", "feedback"])
        self.assertEqual(workvault.events(run)[1]["summary"], proposal)
        tasks = today.vault_tasks()["tasks"]
        self.assertEqual(sorted(t["priority"] for t in tasks), ["P1", "P2", "P3", "P3"])
        self.assertEqual(sum(t.get("project") == "launch" for t in tasks), 3)
        with self.assertRaises(ValueError):
            workvault.store_meeting("../elsewhere", "meeting-2", "Wrong location", "text")
        with self.assertRaises(ValueError):
            workvault.store_meeting("launch", "meeting-1", "Launch meeting", "changed text")

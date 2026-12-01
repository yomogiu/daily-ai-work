import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bootstrap
import today


class LocalWorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.vault = self.root / "work"
        self.vault.mkdir()
        env = patch.dict(os.environ, DAILY_AI_WORK_CONFIG=str(self.root / "private" / "config.json"))
        env.start()
        self.addCleanup(env.stop)
        bootstrap.configure(SimpleNamespace(vault=str(self.vault), mailbox="worker@example.test", cutoff=None))

    def test_bootstrap_preserves_settings_and_other_skill(self):
        bootstrap.configure(SimpleNamespace(vault=None, mailbox=None, cutoff="20:30"))
        self.assertEqual(today.settings(), dict(vault=str(self.vault), mailbox="worker@example.test", cutoff="20:30"))
        source = self.root / bootstrap.SKILL_PATH
        source.parent.mkdir(parents=True)
        source.write_bytes((bootstrap.ROOT / bootstrap.SKILL_PATH).read_bytes())
        bootstrap.install_skills(self.root)
        bootstrap.install_skills(self.root)
        for host in (".agents", ".claude"):
            self.assertEqual((self.root / host / bootstrap.SKILL_PATH).read_bytes(), source.read_bytes())
        occupied = self.root / ".claude" / bootstrap.SKILL_PATH
        occupied.write_text("my own skill")
        with self.assertRaisesRegex(ValueError, "existing skill"):
            bootstrap.install_skills(self.root)
        self.assertEqual(occupied.read_text(), "my own skill")

    def test_vault_capture_and_retry_after_manual_move_and_completion(self):
        (self.vault / "project.md").write_text(
            "---\ntitle: Project\n---\n- [ ] Prepare deck\n- [x] Done\n~~~md\n- [ ] example\n~~~\n",
            encoding="utf-8")
        (self.vault / ".trash").mkdir()
        (self.vault / ".trash" / "old.md").write_text("- [ ] ignore", encoding="utf-8")
        source = "c" * 64
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: today.capture_tasks(source, ["Review [[Project]]"]), range(2)))
        self.assertEqual(sorted(results), [False, True])
        note, = (self.vault / "Today Inbox").glob("*.md")
        renamed = note.rename(self.vault / "My review.md")
        renamed.write_text(renamed.read_text(encoding="utf-8").replace("[ ] Review", "[x] Reviewed"), encoding="utf-8")
        self.assertFalse(today.capture_tasks(source, ["Review again"]))
        self.assertEqual(today.vault_tasks()["tasks"], [
            dict(note="project.md", line=4, status=" ", task="Prepare deck")])
        self.assertIn("[x] Reviewed", renamed.read_text(encoding="utf-8"))

    def test_capture_leaves_unrelated_file_intact(self):
        source = "a" * 64
        folder = self.vault / "Today Inbox"
        folder.mkdir()
        occupied = folder / f"Outlook-{source}.md"
        occupied.write_text("manual note")
        with self.assertRaisesRegex(ValueError, "existing file"):
            today.capture_tasks(source, ["new task"])
        self.assertEqual(occupied.read_text(), "manual note")

    def test_local_evening_window(self):
        now = datetime.now().astimezone()
        start, end = today.overnight_window("19:15", now)
        self.assertEqual(start.date(), now.date() - timedelta(days=1))
        self.assertEqual((start.hour, start.minute), (19, 15))
        self.assertEqual(end, now)

    def test_outlook_window_and_body_access(self):
        end = datetime(2026, 9, 2, 9, tzinfo=timezone.utc)
        start = end - timedelta(hours=15)
        def message(entry, when):
            properties = Mock()
            properties.GetProperty.return_value = when.replace(tzinfo=None)
            return SimpleNamespace(Class=43, Sent=True, PropertyAccessor=properties, EntryID=entry,
                                   SenderName="Colleague", Subject="Request", Parent=SimpleNamespace(EntryID="inbox"))
        wanted = message("yes", start)
        items = Mock()
        items.__iter__ = Mock(return_value=iter([
            message("future", end + timedelta(seconds=1)), SimpleNamespace(Class=26),
            wanted, message("old", start - timedelta(seconds=1))]))
        inbox = SimpleNamespace(Items=items, StoreID="store", EntryID="inbox", Session=Mock())
        with patch.object(today, "outlook_inbox", return_value=inbox), patch.object(
                today, "overnight_window", return_value=(start, end)):
            headers = today.overnight_mail()
            items.Sort.assert_called_once_with("[ReceivedTime]", True)
            self.assertEqual([m["entry_id"] for m in headers["messages"]], ["yes"])
            self.assertNotIn("Body", json.dumps(headers))
            wanted.Body = "x" * 2001
            inbox.Session.GetItemFromID.return_value = wanted
            self.assertEqual(today.mail_excerpt("yes")["next_offset"], 2000)
            self.assertEqual(today.mail_excerpt("yes", 2000), dict(text="x", next_offset=None))
            wanted.Parent.EntryID = "other"
            with self.assertRaisesRegex(ValueError, "no longer"):
                today.mail_excerpt("yes")

    def test_only_configured_account_is_used(self):
        account = Mock(SmtpAddress="WORKER@example.test")
        other = Mock(SmtpAddress="private@example.test")
        namespace = SimpleNamespace(Accounts=[other, account])
        client = SimpleNamespace(GetActiveObject=Mock(return_value=SimpleNamespace(Session=namespace)))
        modules = {"win32com": SimpleNamespace(client=client), "win32com.client": client}
        # Resolve the real local config before simulating the Windows COM session.
        config = today.settings()
        with patch.dict("sys.modules", modules), patch("sys.platform", "win32"), patch.object(
                today, "settings", return_value=config):
            self.assertIs(today.outlook_inbox(), account.DeliveryStore.GetDefaultFolder.return_value)
            other.DeliveryStore.GetDefaultFolder.assert_not_called()
            namespace.Accounts = [other]
            with self.assertRaisesRegex(RuntimeError, "exactly one"):
                today.outlook_inbox()

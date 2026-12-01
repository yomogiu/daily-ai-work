import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import bootstrap
import graph_work
import projects
import sessions
import today


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        shutil.copytree(bootstrap.ROOT / "templates", self.root / "templates")
        project_patch = patch.object(projects, "ROOT", self.root)
        project_patch.start()
        self.addCleanup(project_patch.stop)
        config = self.root / "private.json"
        vault = self.root / "vault"
        vault.mkdir()
        config.write_text(json.dumps({"vault": str(vault)}))
        env = patch.dict(os.environ, DAILY_AI_WORK_CONFIG=str(config))
        env.start()
        self.addCleanup(env.stop)

    def test_bootstrap_and_existing_checkout(self):
        folder = projects.scaffold("research")
        self.assertEqual(projects.configured_projects(), ["research"])
        (folder / "AGENTS.md").write_text("my rules")
        bindings = folder / "connections.local.json"
        bindings.write_text(json.dumps({"github_repos": ["acme/service"]}))
        projects.scaffold("research")
        self.assertEqual((folder / "AGENTS.md").read_text(), "my rules")
        dest = folder / "repo" / "service"
        with patch("projects.subprocess.run") as call:
            projects.clone_repos("research")
            call.assert_called_once_with(["gh", "repo", "clone", "github.com/acme/service", str(dest)], check=True)
        subprocess.run(["git", "init", "-q", str(dest)], check=True)
        subprocess.run(["git", "-C", str(dest), "remote", "add", "origin", "git@github.com:acme/service.git"], check=True)
        (dest / "unsaved.md").write_text("local work")
        self.assertEqual(projects.clone_repos("research"), [str(dest)])
        bindings.write_text(json.dumps({"github_repos": ["different/service"]}))
        with self.assertRaisesRegex(ValueError, "origin"):
            projects.clone_repos("research")
        self.assertEqual((dest / "unsaved.md").read_text(), "local work")

    def test_mcp_setup_preserves_config(self):
        bootstrap.install_connections(self.root)
        path = self.root / ".mcp.json"
        self.assertEqual(set(json.loads(path.read_text())["mcpServers"]), {"slack", "notion"})
        path.write_text('{"existing": true}')
        bootstrap.install_connections(self.root)
        self.assertEqual(json.loads(path.read_text()), {"existing": True})

    def test_session_identity_and_terminal_status(self):
        sessions.observe("codex", "research", "question A", "running", project="proj1", parent="parent-A")
        sessions.observe("codex", "research", "question B", "running", project="proj2", parent="parent-B")
        sessions.observe("codex", "research", "question A", "completed", project="proj1", parent="parent-A", result="A")
        rows = sessions.snapshot()
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["project"]: r["state"] for r in rows}, {"proj1":"completed", "proj2":"running"})

    def test_status_refresh_keeps_project_and_cited_result_until_cleared(self):
        worker = ("codex", "research", "Trace a finding")
        link = "[[commands/aside/transcripts/test-run]]"
        sessions.observe(*worker, "running", parent="p", project="docs", result=None)
        sessions.observe(*worker, "completed", parent="p", result=link)
        sessions.observe(*worker, "completed", parent="p")
        row, = sessions.snapshot()
        self.assertEqual((row["state"], row["project"], row["result"]), ("completed", "docs", link))

        sessions.observe(*worker, "running", parent="p", project=None, result=None)
        sessions.observe(*worker, "interrupted", parent="p")
        row, = sessions.snapshot(stale_after=timedelta(0))
        self.assertEqual((row["state"], row["project"], row["result"], row["stale"]),
                         ("interrupted", None, None, False))

    def test_graph_pages_scopes_continuation_and_writes(self):
        proj = projects.scaffold("p")
        (proj / "connections.local.json").write_text(json.dumps({
            "teams_chats":["allowed"], "teams_channels":[], "onenote_section":"s", "sharepoint_site":"site"}))
        credential = Mock()
        credential.get_token.return_value.token = "fixture"
        with patch.object(graph_work, "_credentials", return_value=(credential, None)):
            graph = graph_work.Graph("p")
        def response(data):
            return SimpleNamespace(status_code=200, json=lambda: data)
        http = Mock()
        http.request.side_effect = [response({"value":[1], "@odata.nextLink":graph_work.BASE + "/next"}),
                                    response({"value":[2]}), response({"id":"page"}),
                                    response({"value":[], "@odata.nextLink":"https://outside.invalid/x"}),
                                    response({"file":{}, "@microsoft.graph.downloadUrl":"https://files.example/item"})]
        http.get.return_value = SimpleNamespace(status_code=200, content=b"file")
        with patch.dict(sys.modules, requests=http):
            self.assertEqual(list(graph.chat_messages("allowed")), [1, 2])
            self.assertEqual(graph.create_note("Launch <x>", "note & text"), {"id":"page"})
            call = http.request.call_args
            self.assertIn(b"Launch &lt;x&gt;", call.kwargs["data"])
            self.assertIn(b"note &amp; text", call.kwargs["data"])
            with self.assertRaisesRegex(ValueError, "endpoint"):
                list(graph.note_pages())
            with self.assertRaisesRegex(ValueError, "outside"):
                graph.chat_messages("different")
            self.assertEqual(graph.sharepoint_file("item"), b"file")
            self.assertNotIn("headers", http.get.call_args.kwargs)
            self.assertEqual(http.request.call_count, 5)
        scopes = [call.args[0] for call in credential.get_token.call_args_list]
        self.assertEqual(scopes[2:], ["https://graph.microsoft.com/" + s for s in ("Notes.Create","Notes.Read","Sites.Selected")])

    def test_reply_is_native_unsent_object(self):
        item = Mock(Class=43, Parent=SimpleNamespace(EntryID="folder"))
        inbox = Mock(StoreID="work", EntryID="inbox")
        inbox.Session.GetItemFromID.return_value = item
        with patch.object(today, "outlook_inbox", return_value=inbox):
            self.assertIs(today.reply_draft("message", folder_id="folder"), item.Reply.return_value)
            item.Reply.return_value.Send.assert_not_called()
            with self.assertRaises(ValueError):
                today.reply_draft("message", folder_id="other")
        item.Reply.assert_called_once()

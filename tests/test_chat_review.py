import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import chat_review
import graph_work
import today
import workvault


class ChatReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        config = self.root / "config.json"
        config.write_text(json.dumps({"vault": str(self.root)}))
        env = patch.dict(os.environ, DAILY_AI_WORK_CONFIG=str(config))
        env.start()
        self.addCleanup(env.stop)
        self.bindings = {"slack_workspace": "W", "slack_channels": ["C"],
                         "teams_channels": [{"team": "T", "channel": "D"}], "teams_chats": ["DM"]}
        patcher = patch("projects.bindings", return_value=self.bindings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.start = datetime(2026, 10, 2, tzinfo=timezone.utc)
        self.end = self.start + timedelta(hours=8)

    def test_both_commands_share_only_acknowledged_conversations(self):
        with patch("today.overnight_window", return_value=(self.start, self.end)):
            first = workvault.begin_run("today", "codex")
            slack, = chat_review.windows(first, "p", "slack")
            dm, channel = chat_review.windows(first, "p", "teams")
            ts = str(int(self.start.timestamp())) + ".000000"
            messages = [{"ts": ts, "text": "Share the link", "thread_ts": "100.000001"},
                        {"ts": str(int(self.end.timestamp())) + ".000000", "text": "Next review"}]
            page = chat_review.slack_messages(slack, "W", "C", messages)
            self.assertEqual(len(page), 1)
            self.assertTrue(today.register_tasks("slack", page[0]["reference"], [page[0]["text"]], project="p"))
            with self.assertRaises(ValueError):
                chat_review.slack_messages(slack, "unrelated", "C", messages)
            workvault.finish_run(first, "Reviewed chat, channel unavailable.", reviewed_chats=[slack["scope"], dm["scope"]])
        self.assertEqual(today.vault_tasks()["tasks"][0]["priority"], "P3")
        with patch("today.overnight_window", return_value=(self.start, self.end + timedelta(days=2))):
            second = workvault.begin_run("eod", "claude")
            again, = chat_review.windows(second, "p", "slack")
            new_dm, retry = chat_review.windows(second, "p", "teams")
            for source in (again, new_dm):
                self.assertEqual(source["start"], self.end.isoformat())
            self.assertEqual((retry["scope"], retry["start"]), (channel["scope"], self.start.isoformat()))
            with self.assertRaises(FileNotFoundError):
                workvault.finish_run(second, "invalid", reviewed_chats=["a" * 64])

    def test_chat_window_limits_graph_request_and_filters_exact_bounds(self):
        with patch("today.overnight_window", return_value=(self.start, self.end)):
            run = workvault.begin_run("eod", "claude")
            window, _ = chat_review.windows(run, "p", "teams")
        rows = [{"id": str(i), "lastModifiedDateTime": stamp.isoformat()} for i, stamp in enumerate(
                (self.start - timedelta(microseconds=1), self.start, self.end))]
        with patch("graph_work._credentials", return_value=(Mock(), None)), patch.object(
                graph_work.Graph, "_pages", return_value=rows) as pages:
            self.assertEqual([m["id"] for m in chat_review.teams_messages(window)], ["1"])
        self.assertEqual(pages.call_args.args, ("teams_chat", "/chats/DM/messages"))
        self.assertIn("lastModifiedDateTime gt", pages.call_args.kwargs["$filter"])

    def test_teams_recent_reply_to_old_root_including_continuation(self):
        def message(key, stamp):
            return {"id": key, "createdDateTime": stamp, "body": {"content": key}}
        old = message("root", "2026-09-30T12:00:00Z")
        old["replies"] = [message("older", "2026-10-01T23:00:00Z")]
        old["replies@odata.nextLink"] = graph_work.BASE + "/next"
        new = message("new", "2026-10-02T00:00:00.0000000Z")
        new["replyToId"] = "root"
        with patch("today.overnight_window", return_value=(self.start, self.end)):
            run = workvault.begin_run("today", "codex")
            _, window = chat_review.windows(run, "p", "teams")
        with patch("graph_work._credentials", return_value=(Mock(), None)), patch.object(
                graph_work.Graph, "_pages", side_effect=[[old], [new]]) as pages:
            rows = chat_review.teams_messages(window)
        self.assertEqual([row["reference"] for row in rows], ["teams:T/D/new"])
        self.assertEqual(rows[0]["reply_to"], "root")
        self.assertEqual(pages.call_count, 2)
        with patch("graph_work._credentials", return_value=(Mock(), None)), patch.object(
                graph_work.Graph, "_pages", side_effect=[[old], RuntimeError("rate limited")]):
            with self.assertRaisesRegex(RuntimeError, "rate limited"):
                chat_review.teams_messages(window)

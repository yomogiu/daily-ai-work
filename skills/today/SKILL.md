---
name: today
description: Produce the morning brief from Outlook, configured Slack and Teams conversations, and registered Obsidian tasks, log the brief and decisions, then start actionable project work.
---

<!-- Managed by daily-ai-work bootstrap.py -->

Use the checkout's virtual environment and the workplace command protocol in
the root AGENTS.md. Start a today run and retain the returned run ID.

1. Run the **Chat review** procedure in docs/connections.md for every configured
   project, independently of Outlook. Retain the fully reconciled chat scope
   IDs for finish_run. Include Slack and Teams coverage even when unconfigured.
   Read `today.vault_tasks()` and `today.mail_since_review(run)`. The window
   starts at the latest completed today **or** eod mail review for this account
   and store. Read every returned header regardless of Outlook read status.
   Use `today.mail_excerpt(entry_id, folder_id=folder_id)` when you need the
   body to decide what was asked. Follow `next_offset` until the decision is
   supported. Reconcile new actions with registered tasks using the protocol.
2. Rank P1 time-critical or blocking project commitments first, P2 planned
   project work next, then P3 small asks including Slack/Teams follow-ups.
   Keep existing priorities unless the user or new evidence changes them.
   Group by project within each tier. Show unassigned or ambiguous work
   separately. Include the review window, coverage gaps, source references,
   upcoming deadlines, and decisions needed as applicable.
3. Refresh the vault task list after captures. Draft the morning brief. Log proposed actions. Start the highest-priority
   clear, authorized task (e.g. investigate its checkout or draft a reply in
   chat). Log the actual action and result, or the blocker. Include that result
   in the brief. Save it with `workvault.finish_run(run, brief, reviewed_mail=mail_ok, reviewed_chats=chat_scopes)` and present the same full
   brief inline with the returned vault path. Set `reviewed_mail=True` only
   after the entire fetched batch was reviewed and reconciled. Preserve the
   checkpoint if required evidence or task writes failed.

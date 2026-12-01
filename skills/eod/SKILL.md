---
name: eod
description: Close the workday by reconciling Outlook mail, meeting transcripts, and Slack or Teams asks with project tasks, saving a daily closeout and the shared mail checkpoint.
---

<!-- Managed by daily-ai-work bootstrap.py -->

Use the checkout's virtual environment and workplace command protocol in the
root AGENTS.md. Begin an eod run. Read `today.vault_tasks()` and
`today.mail_since_review(run)`. Review every header and any necessary
`today.mail_excerpt(entry_id, folder_id=folder_id)` pages as for a morning run.

Review today's project meetings and chat activity through available authorized
work connections or supplied exports. Enumerate `projects.configured_projects()`
and load each binding. Use the project chats/channels with `graph_work.Graph`
and the Slack user connection; include in-scope thread replies. Use the Graph
calendar once per account for the local day and match meetings to project
evidence. Use its transcript helpers for authorized meetings. Connection
instructions and scope boundaries are in docs/connections.md. Also check existing project meeting notes.
Use actual transcripts when available. Store them with
`workvault.store_meeting(project, stable_meeting_ref, title, transcript)`.
If a meeting has only a calendar listing, record the coverage gap. If a
transcript has ambiguous ownership, identify the meeting for filing.

Reconcile commitments, completions, changed deadlines, and small Slack/Teams
asks with registered tasks. Update existing task lines against the current
file and keep unrelated edits. Record proposals separately from confirmed
updates. Cite evidence before marking any task complete. Use the shared
capture and priority rules. Record unavailable sources and continue the
others. Never treat an unavailable chat feed as an empty one.

Save an inline closeout with project changes, outstanding P1/P2 work, P3
follow-ups, source coverage and tomorrow's first action. Use
`workvault.finish_run(run, output, reviewed_mail=...)`. A complete, durably
reconciled mail review advances the shared checkpoint even if a chat source
was unavailable. A partial mail review keeps it in place. Show the full
closeout inline and link its saved output.

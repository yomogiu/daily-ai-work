---
name: aside
description: Delegate a bounded background research question to a native Codex or Claude Code worker while the main workplace session continues.
---

<!-- Managed by daily-ai-work bootstrap.py -->

Begin an aside run using the root workplace protocol. Read agents/AGENTS.md
and project guidance. Log the scoped question as a proposal. In Codex spawn
the workplace_researcher custom agent; in Claude Code delegate to the
workplace-researcher background agent. Pass the checkout path, project,
question and permitted sources. Give it enough context to return usable
citations. If the runtime cannot dispatch, record the blocker and report it.

On successful dispatch use sessions.observe(client, native_id, task, "running",
project=slug, parent=parent_id, result=None) with the actual returned handle and stable owning session ID. Clearing the result starts the new assignment cleanly if the worker handle is reused. If the parent has no native ID, retain the unique aside run ID as the registry parent for this launch. Log the dispatch
and finish the command with a saved handoff and the handle. Return control
to the foreground. On notification, record the cited findings in the same
run using workvault.record with the researcher's source references. Update
sessions.observe using the original client, worker handle and parent. Include
a short finding or blocker and the link `[[commands/aside/transcripts/<run-key>]]`
in the result so /everyone can lead back to the evidence. Use `completed`,
`failed` or `interrupted` according to the native outcome.
In Claude, use native ListAgents and SendMessage to reach an existing
user-designated peer when requested; verify the target and send only the
authorized question or summary. Keep separate client IDs for separate sessions.

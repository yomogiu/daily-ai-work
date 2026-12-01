---
name: everyone
description: Report the status, task, project, last observation and available results of active workplace agent sessions across Codex and Claude Code.
---

<!-- Managed by daily-ai-work bootstrap.py -->

Begin an everyone run, then read sessions.snapshot(). Reconcile the registry
with actual runtime discovery: native Codex child listing or status handles
in the owning session; Claude Code ListAgents for reachable sessions. When
invoked to request updates, ask relevant workplace peers for concise status
through their native messaging mechanism. Include live workplace sessions
discovered outside /aside. Keep unrelated sessions' content private.
In Codex desktop, use the available chat listing for peer discovery. Filter
metadata by the workplace checkout or its project directories before looking
at any chat details. A desktop peer has its own chat ID. Keep a child listed
by the native agent runtime under its owning parent's ID.
Where available, `claude agents --json --cwd <workplace-root>` provides an additional local discovery source. Filter returned sessions to the workplace before reporting.
Record each verified observation using sessions.observe. On a status-only refresh, pass the
same client, handle, parent and task to sessions.observe and omit project
and result. Passing None explicitly clears either field. Show newly finished
findings with their saved evidence links. A missing listing, stale ping or absent reply is
insufficient evidence of completion. Label the last observation and any
unreachable client explicitly. If live discovery is unavailable, show the
registry with timestamps. Render project, task, client, state, last update,
blocker or result, including a clear empty state. Log coverage and save
the same report inline and in the vault via workvault.finish_run.

# Research routing

Use workplace_researcher for a bounded evidence question. Give it the project
slug, precise question, allowed sources, and a definition of done. For code
research name the checkout and file scope. For external research send a
minimal topic, and use public primary sources only if the task permits it.
A child returns its finding, source references, uncertainty and blockers.
The parent owns vault writes, external communications and implementation.
For multiple independent questions dispatch one worker per question when
the runtime permits. Use the native returned handle for subsequent status.

The Claude researcher has an explicit read and search tool list. Codex uses
the parent session's sandbox. Select a read-only parent environment for jobs
that require filesystem write isolation.

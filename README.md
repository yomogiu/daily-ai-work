# Workplace setup

Run this from the checkout with Python 3.9+ on the Windows desktop where
classic Outlook is running. Choose the work vault and signed-in work account.

```powershell
py -3 bootstrap.py --vault "C:\Work\Obsidian" --mailbox "me@company.com"
```

Bootstrap installs the Python helpers and the four workplace skills and native research agents, and checks
access. Start a new session in this checkout. In Codex use **`$today`**,
**`$eod`**, **`$aside`**, or **`$everyone`**. In Claude Code use **`/today`**,
**`/eod`**, **`/aside`**, or **`/everyone`**. On macOS or Linux,
`python3 bootstrap.py --vault PATH` sets up the vault portion.

## Workflow diagrams

- [How the four workplace commands fit together](docs/workflows.md)
- [Daily reviews with `/today` and `/eod`](docs/workflows.md#daily-reviews)

## Projects and research sessions

Create a project with `python bootstrap.py --project proj1`. Its
`proj/proj1/AGENTS.md` holds team instructions; its ignored
`connections.local.json` selects resources. Populate `github_repos` and run
`python bootstrap.py --project proj1 --clone` to load each independent
checkout under `proj/proj1/repo/<name>`. Project setup is repeatable.

Use `--graph` for Microsoft Graph dependencies and `--mcp` for the optional
Slack and Notion OAuth endpoints. The [connection guide](docs/connections.md)
covers the sign-in steps, project fields and actual reads and writes. Use
the native gh and acli commands with the authenticated work account.

`aside` sends a scoped question to a native background researcher and saves
the handoff. `everyone` combines runtime discovery with the last observations
under `commands/_sessions/` in the vault. It reports each task's project,
owner, last update and any result. After 30 minutes without an update,
unfinished observations display as stale. The report identifies which client
it could reach. Claude peer messaging requires a compatible client/provider;
Codex child visibility follows the owning session. See the
[research router](agents/AGENTS.md), [Claude session messaging](https://code.claude.com/docs/en/cross-session-messaging)
and [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents?surface=app).

## Mail review

Both commands cover received Outlook mail since the last completed mail
review in this vault for the configured account and delivery store. The scan
includes read and unread mail, Inbox subfolders, and other real mail folders
in that store. Virtual search folders and the Sent Items, Drafts, and Outbox
folders are excluded. Separately mounted archives and other accounts have a
different store. The first review starts at 18:00 on the previous local
calendar day, configurable with `--cutoff HH:MM`.

Fetching fixes the end time for that run. The next successful review begins
at that boundary, including mail received exactly then. A finished brief or
closeout and a fully reconciled mail batch are required for a checkpoint.
An interrupted run or partial mail review leaves the interval available on
retry. Overlapping completed reviews keep the furthest covered end time.
The checkpoint is independent of Outlook's read/unread flags.

## Vault layout

```text
projects/<slug>/tasks/                   project commitments
projects/<slug>/meetings/                available source transcripts
inbox/tasks/                             items awaiting project assignment
today/<run>.md                           morning brief, also presented inline
eod/<run>.md                             end-of-day closeout, also inline
commands/<command>/transcripts/<run>.md  observable command events
commands/<command>/learnings.md          reviewed corrections and expected behavior
commands/_mail/<account-store-hash>/     baseline and completed review receipts
```

Project slugs match the workspace's `proj/<slug>`. Checkboxes use `#p1` for
urgent or blocking project work, `#p2` for planned project work, and `#p3`
for small asks. Small Slack and Teams asks default to P3. Unclassified older
notes remain visible. Prior briefs, command logs and meeting transcript text
are excluded from task discovery. Legacy `Today Inbox/` task notes retain
their source-based deduplication. Keep capture metadata when moving or
completing a note.

Both morning and evening reviews read configured Slack channels and Teams
chats/channels alongside Outlook and vault tasks. Each project conversation
has its own checkpoint shared between the two commands. A partial review
retries from its last successful checkpoint. Slack uses the agent's signed-in
Slack connector; Teams uses delegated Graph access. Configure the workspaces
and conversation IDs in each project's `connections.local.json`. Each brief
reports actual coverage, including unavailable or unconfigured providers.
EOD also reviews accessible meetings and supplied transcripts.
The vault keeps actual meeting transcripts, task summaries and run outputs.
Mail bodies and chat threads remain at their sources.

## Command evaluations

Each transcript belongs to one invocation, including interrupted ones. Read
`workvault.events(run)` to inspect the timestamped proposals, actions, project
and source references, outcomes, and feedback. A finished event links the
actual output. Register a reviewed correction with the following helper:

```python
workvault.register_learning(run, "A small Teams ask ranked above a release blocker.",
                            "Rank the project blocker P1 and the small ask P3.")
```

Both clients read the command's learnings on subsequent runs. The checkout's
AGENTS.md describes how a reviewed correction becomes shared project guidance.

## Local configuration

The mailbox address, vault path, and first-run cutoff live in
`%LOCALAPPDATA%\daily-ai-work\today.json` on Windows or
`$XDG_CONFIG_HOME/daily-ai-work/today.json` (normally
`~/.config/daily-ai-work/today.json`) elsewhere. Set `DAILY_AI_WORK_CONFIG`
for both bootstrap and the agent to select another profile. Credentials stay
with the connected applications. Use a vault and agent account approved for
the work content.

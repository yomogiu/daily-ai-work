# Workplace connections

From the workplace root, select a project with `projects.bindings("proj1")`.
Use only the selected work identity and the project resources listed there.
Keep credentials in each provider's sign-in mechanism. Record source IDs and
the outcome of authorized writes in the command transcript. For an ambiguous
write result, inspect the destination before retrying.

## GitHub and Atlassian

Use `gh auth login` and `acli jira auth login` once if needed. Check
`gh auth status` and `acli jira auth status` before using the work identity.
Match the active Jira site to the project's `jira_site` and use its
`jira_project`. Use an explicit repository from `github_repos` with gh.
For example, with TEAM and acme/service configured:

```sh
acli jira workitem search --jql "project = TEAM AND statusCategory != Done" --json --paginate
gh issue list --repo github.com/acme/service --state open
gh pr list --repo github.com/acme/service
```

Inspect source issues before updating shared work. Apply the user's requested
mutations through the same CLI and target. To load local code, configure an
owner/name in `github_repos` and rerun bootstrap with `--project SLUG --clone`.
Each clone has its own Git root. Repeat setup verifies its origin and preserves
local changes. [GitHub CLI](https://cli.github.com/manual/gh_repo_clone) ·
[Atlassian CLI](https://developer.atlassian.com/cloud/acli/reference/commands/jira-workitem-search/)

## Slack and Notion

Use an existing authorized connector if available. For either CLI,
`python bootstrap.py --mcp` creates project-local HTTP server configurations
for both clients. If a config already contains other settings, bootstrap
prints the template to merge. Complete OAuth for the desired service from
the workplace checkout: `codex mcp login slack`, `codex mcp login notion`,
or Claude Code's `/mcp`. Slack workspaces may require an approved Slack app
and client ID. Use the organization's approved registration for that case.
[Slack setup](https://docs.slack.dev/ai/slack-mcp-server/connect-to-harnesses/) ·
[Notion setup](https://developers.notion.com/guides/mcp/get-started-with-mcp)

- **Slack:** verify the workspace against `slack_workspace` and restrict
  searches/history to `slack_channels` (channel IDs). Read the thread for
  context, capture small asks as P3 with their permalink. For an authorized
  send, use the user's Slack connection, specify the channel and parent
  thread, and retain the returned message reference.
- **Notion:** fetch `notion_parent` through the connected workspace. Search
  within that page for an existing meeting or project note, then create a
  child page or append to the specified existing note as requested. Keep
  the returned page URL in the project record. Obsidian owns personal tasks.

## Microsoft Graph

For Teams, SharePoint and OneNote, install optional support with
`python bootstrap.py --graph`. Register or obtain your organization's Entra
public-client application with a desktop redirect URI of `http://localhost`.
Set `DAILY_AI_GRAPH_TENANT_ID` and `DAILY_AI_GRAPH_CLIENT_ID` to its two
UUIDs. From the checkout virtual environment, sign in interactively for the
operations you need. For example:

```python
from graph_work import Graph, sign_in
sign_in("teams_chat", "sharepoint", "notes_read", "notes_create")
g = Graph("proj1")
```

The signed-in identity record is stored beside the private workstation profile.
Azure Identity stores tokens using OS-protected persistence. On Linux this
requires an available Secret Service. Managed tenant consent and SharePoint
resource assignments apply. Graph uses the Microsoft public cloud endpoints.
[Delegated sign-in](https://learn.microsoft.com/en-us/python/api/azure-identity/azure.identity.interactivebrowsercredential)
· [SharePoint selected access](https://learn.microsoft.com/en-us/graph/permissions-selected-overview)

| Project binding | Helper and purpose | Sign-in capability |
|---|---|---|
| `teams_chats` (chat IDs) | `g.chat_messages(chat)` | `teams_chat` |
| `teams_channels` (objects with `team` and `channel` IDs) | `g.channel_messages(team, channel)`; pass `replies_to=message_id` for replies | `teams_channel` |
| `sharepoint_site` (Graph site ID) | `g.sharepoint_children()` lists the default library; pass a folder item ID to descend. `g.sharepoint_file(item_id)` reads file bytes. For edits use the document open in desktop Office. | `sharepoint` |
| `onenote_section` (section ID in the user's notebooks) | `g.note_pages()`, `g.read_note(page_id)`, `g.create_note(title, text)`, `g.append_note(page_id, text)` | `notes_read`, `notes_create`, or `notes_read` + `notes_edit` for append |
| Signed-in user's meetings | `g.calendar(start, end)` with timezone-aware bounds, then `g.meetings_for_link(join_url)`, `g.transcripts(meeting_id)`, `g.transcript_text(meeting_id, transcript_id)` for accessible transcripts | `calendar`, `meeting_lookup`, `transcripts` |

Collection helpers return paginated iterators. For a daily review filter
timestamps to the review interval, include thread replies, and record gaps if
paging fails. Meeting lookup and transcript access depend on meeting type,
the signed-in user's access and tenant policy. Store the returned original
transcript with `workvault.store_meeting`. For OneNote captures use the
returned page link as evidence in the project log.
[Teams messages](https://learn.microsoft.com/en-us/graph/api/chat-list-messages?view=graph-rest-1.0)
· [OneNote pages](https://learn.microsoft.com/en-us/graph/api/section-post-pages?view=graph-rest-1.0)

## Desktop Office

In the interactive Windows session attach to an existing Word document,
Excel workbook or PowerPoint presentation with the `office_live` helpers.
Use its native object model for edits. SharePoint-hosted files open in
desktop Office may report an HTTPS FullName; match the value Office reports.
For an explicitly requested **new** document, use the native application's
Documents.Add(), Workbooks.Add(), or Presentations.Add() and the requested
save destination.

For Outlook, use the configured account's mail review and excerpt helpers.
`today.reply_draft(entry_id, folder_id=folder_id)` returns a native unsent
reply. Use its recipients and conversation context. Prepend the requested
text while preserving the original formatting (HTMLBody for HTML mail);
call Save() to keep a draft when requested. For an explicitly authorized
send, verify the target account, recipients and the final body, then call
Send() on that reviewed reply once. Check Outlook's Sent Items on uncertain
delivery. Drafting and review do not require sending.

# How the workplace commands fit together

Bootstrap installs the same four commands for Codex and Claude Code. Invoke them with `$` in Codex or `/` in Claude Code. Each project’s local settings select the conversations and repositories in scope.

```mermaid
flowchart TB
    subgraph reviews["Daily reviews"]
        direction TB
        sources["Outlook mail · configured Slack and Teams chats<br/>Existing tasks in Obsidian"]
        meetings["Calendar · meeting notes and transcripts"]
        sources --> today["/today"]
        sources --> eod["/eod"]
        meetings --> eod
        today --> morning["Rank commitments and start the<br/>highest-priority authorized task"]
        eod --> evening["Update commitments and deadlines<br/>and identify tomorrow’s first action"]
    end

    subgraph agents["Background research and status"]
        direction TB
        aside["/aside"] --> worker["Dispatch a researcher<br/>and return control to the user"]
        worker --> parent["Parent records the outcome<br/>and links the cited findings"]
        parent --> registry[("Session registry in Obsidian")]
        everyone["/everyone"] -->|Checks live status| live["Reachable workplace sessions in Codex and Claude"]
        everyone -->|Reads and updates observations| registry
    end

    morning -->|Morning brief| vault[("Obsidian work vault")]
    evening -->|Daily closeout| vault
    everyone -->|Saves status report| vault
    parent -->|Research transcript| vault
```

The morning and evening reviews share a mail checkpoint and a separate checkpoint for each configured conversation. Once a review is saved, fully reconciled sources advance. An incomplete source is retried from its last successful checkpoint.

The researcher returns its findings to the parent session, which owns the vault writes. The session registry is part of the same work vault. `/everyone` combines those saved observations with live status and shows the last observation time when a session is unreachable.

## Daily reviews

```mermaid
flowchart TB
    today["/today · Morning"] -->|Reviews| shared["New Outlook mail and configured Slack and Teams messages<br/>alongside existing Obsidian tasks"]
    eod["/eod · End of day"] -->|Reviews| shared
    eod -->|Also checks| meetings["Today’s calendar, meeting notes<br/>and available transcripts"]

    today --> rank["Rank commitments and start the<br/>highest-priority authorized task"]
    rank --> brief["Morning brief with priorities,<br/>action taken and any blockers"]
    eod --> reconcile["Update commitments, completions<br/>and changed deadlines"]
    reconcile --> closeout["Daily closeout with open work<br/>and tomorrow’s first action"]

    brief -->|Save| vault[("Obsidian work vault")]
    closeout -->|Save| vault
    vault --> resume["Next review resumes each mail or chat source<br/>from its last completed review"]
```

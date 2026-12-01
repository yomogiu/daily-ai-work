"""Review only the Slack and Teams conversations bound to a workplace project."""
import re
from datetime import datetime, timezone
from decimal import Decimal

import projects
import today
import workvault
from graph_work import Graph


def _ids(bindings, key):
    values = bindings.get(key, [])
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"{key} must be a list of nonempty IDs")
    return values


def windows(run, project, provider):
    """One independent today/eod cursor per project and conversation."""
    bindings = projects.bindings(project)
    targets = []
    if provider == "slack":
        channels = _ids(bindings, "slack_channels")
        workspace = bindings.get("slack_workspace")
        if channels and (not isinstance(workspace, str) or not workspace.strip()):
            raise ValueError("Select slack_workspace for the configured channels.")
        targets.extend(dict(provider=provider, workspace=workspace, channel=c) for c in channels)
    elif provider == "teams":
        targets.extend(dict(provider=provider, chat=c) for c in _ids(bindings, "teams_chats"))
        channels = bindings.get("teams_channels", [])
        if not isinstance(channels, list):
            raise ValueError("teams_channels must be a list of team/channel pairs")
        for pair in channels:
            if not isinstance(pair, dict) or not all(isinstance(pair.get(k), str) and pair[k].strip()
                                                     for k in ("team", "channel")):
                raise ValueError("Each Teams channel needs its team and channel IDs.")
            targets.append(dict(provider=provider, team=pair["team"], channel=pair["channel"]))
    else:
        raise ValueError("Choose slack or teams.")
    initial, end = today.overnight_window(workvault.settings().get("cutoff", "18:00"))
    return [workvault.plan_chat(run, project, target, initial, end) for target in targets]


def _timestamp(value):
    # Graph can return seven fractional digits; Python 3.9 accepts three or six.
    value = re.sub(r"(?<=\d)\.(\d+)(?=Z|[+-])", lambda m: "." + m[1][:6].ljust(6, "0"), value)
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.utcoffset() is None:
        raise ValueError("Expected an offset-aware message timestamp.")
    return stamp


def teams_messages(window):
    """Return in-window messages and replies. Incomplete Graph reads raise."""
    if window["provider"] != "teams":
        raise ValueError("Slack windows use the signed-in Slack connector.")
    graph = Graph(window["project"])
    start, end = map(datetime.fromisoformat, (window["start"], window["end"]))
    if "chat" in window:
        messages = graph.chat_messages(window["chat"], start=start, end=end)
        conversation = window["chat"]
    else:
        messages = graph.channel_thread_messages(window["team"], window["channel"])
        conversation = window["team"] + "/" + window["channel"]
    found = {}
    for message in messages:
        stamp = _timestamp(message.get("lastModifiedDateTime") or message["createdDateTime"])
        if start <= stamp < end and not message.get("deletedDateTime"):
            reference = f"teams:{conversation}/{message['id']}"
            found[reference] = dict(reference=reference, permalink=message.get("webUrl"),
                                    id=message["id"], reply_to=message.get("replyToId"),
                                    at=stamp.isoformat(), sender=message.get("from"), body=message.get("body"))
    return list(found.values())


def slack_messages(window, workspace, channel, messages):
    """Filter one verified MCP result page by precise Slack ts and retain message references."""
    if window["provider"] != "slack" or (window["workspace"], window["channel"]) != (workspace, channel):
        raise ValueError("Slack results do not match the configured workspace and channel.")
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)

    def unix_seconds(value):
        delta = datetime.fromisoformat(value) - epoch
        return Decimal(delta.days * 86400 + delta.seconds) + Decimal(delta.microseconds) / 1000000

    start, end = unix_seconds(window["start"]), unix_seconds(window["end"])
    found = {}
    for message in messages:
        if message.get("channel", channel) != channel:
            raise ValueError("Mixed channels in a Slack review page.")
        ts = message["ts"]
        if not isinstance(ts, str) or not re.fullmatch(r"\d+\.\d+", ts):
            raise ValueError("Use each Slack message's original string ts.")
        if start <= Decimal(ts) < end:
            reference = f"slack:{workspace}/{channel}/{ts}"
            found[ts] = dict(reference=reference, permalink=message.get("permalink"),
                             ts=ts, reply_to=message.get("thread_ts"),
                             sender=message.get("user"), text=message.get("text", ""))
    return list(found.values())

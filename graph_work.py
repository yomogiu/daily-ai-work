"""Project-scoped Microsoft Graph operations using the signed-in user's account."""
import os
from datetime import timedelta, timezone
from html import escape
from urllib.parse import quote, urlsplit
from uuid import UUID

import projects
from workvault import atomic_write, settings_path

BASE = "https://graph.microsoft.com/v1.0"
SCOPES = {
    "teams_chat": "Chat.Read",
    "teams_channel": "ChannelMessage.Read.All",
    "sharepoint": "Sites.Selected",
    "notes_read": "Notes.Read",
    "notes_create": "Notes.Create",
    "notes_edit": "Notes.ReadWrite",
    "calendar": "Calendars.ReadBasic",
    "meeting_lookup": "OnlineMeetings.Read",
    "transcripts": "OnlineMeetingTranscript.Read.All",
}


def _segment(value):
    if not isinstance(value, str) or not value.strip() or value in {".", ".."}:
        raise ValueError("A nonempty Microsoft resource ID is required.")
    return quote(value, safe="")


def _credentials():
    from azure.identity import AuthenticationRecord, InteractiveBrowserCredential, TokenCachePersistenceOptions
    try:
        tenant = str(UUID(os.environ["DAILY_AI_GRAPH_TENANT_ID"]))
        client = str(UUID(os.environ["DAILY_AI_GRAPH_CLIENT_ID"]))
    except (KeyError, ValueError) as error:
        raise ValueError("Set the work tenant and public client application UUIDs; see docs/connections.md.") from error
    config = settings_path()
    path = config.with_name(f"{config.name}.{tenant}.{client}.identity.json")
    record = AuthenticationRecord.deserialize(path.read_text(encoding="utf-8")) if path.is_file() else None
    credential = InteractiveBrowserCredential(
        tenant_id=tenant, client_id=client,
        authentication_record=record, disable_automatic_authentication=True,
        cache_persistence_options=TokenCachePersistenceOptions(name=f"daily-ai-work-{tenant}-{client}"),
    )
    return credential, path


def sign_in(*capabilities):
    """Interactive enrollment; the SDK keeps tokens in the OS-protected cache."""
    if not capabilities or any(c not in SCOPES for c in capabilities):
        raise ValueError(f"Choose one or more capabilities from {list(SCOPES)}")
    credential, path = _credentials()
    try:
        record = credential.authenticate(scopes=["https://graph.microsoft.com/" + SCOPES[c] for c in capabilities])
        atomic_write(path, record.serialize().encode())
        return record.username
    finally:
        credential.close()


class Graph:
    def __init__(self, project):
        self.bindings = projects.bindings(project)
        self.credential, _ = _credentials()

    def _request(self, capability, method, url, **options):
        import requests
        if url.startswith("/"):
            url = BASE + url
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "graph.microsoft.com" or not parsed.path.startswith("/v1.0/"):
            raise ValueError("Unexpected Graph endpoint in response.")
        scope = "https://graph.microsoft.com/" + SCOPES[capability]
        token = self.credential.get_token(scope).token
        headers = dict(options.pop("headers", {}), Authorization="Bearer " + token)
        response = requests.request(method, url, headers=headers, allow_redirects=False, timeout=45, **options)
        if not 200 <= response.status_code < 300:
            raise RuntimeError(f"Graph {capability} returned HTTP {response.status_code}. "
                               f"Request ID: {response.headers.get('request-id', 'unavailable')}")
        return response

    def _pages(self, capability, url, **params):
        seen = set()
        while url:
            if url in seen:
                raise RuntimeError("Graph repeated a continuation URL.")
            seen.add(url)
            page = self._request(capability, "GET", url, params=params).json()
            yield from page["value"]
            url = page.get("@odata.nextLink")
            params = {}

    def chat_messages(self, chat, *, start=None, end=None):
        if chat not in self.bindings["teams_chats"]:
            raise ValueError("Chat is outside this project's configured chats.")
        params = {"$top": 50}
        if start is not None or end is not None:
            if start is None or end is None or start.utcoffset() is None or end.utcoffset() is None or end < start:
                raise ValueError("Supply an offset-aware review interval.")
            # Graph supports strict gt/lt. Overlap the lower edge, round the upper
            # edge up, and apply exact half-open bounds in the review helper.
            lower = (start - timedelta(milliseconds=1)).astimezone(timezone.utc)
            upper = (end + timedelta(milliseconds=1)).astimezone(timezone.utc)
            low = lower.isoformat(timespec="milliseconds").replace("+00:00", "Z")
            high = upper.isoformat(timespec="milliseconds").replace("+00:00", "Z")
            params.update({"$orderby": "lastModifiedDateTime desc",
                           "$filter": f"lastModifiedDateTime gt {low} and lastModifiedDateTime lt {high}"})
        return self._pages("teams_chat", f"/chats/{_segment(chat)}/messages", **params)

    def channel_messages(self, team, channel, *, replies_to=None):
        if {"team": team, "channel": channel} not in self.bindings["teams_channels"]:
            raise ValueError("Channel is outside this project's configured channels.")
        url = f"/teams/{_segment(team)}/channels/{_segment(channel)}/messages"
        if replies_to:
            url += f"/{_segment(replies_to)}/replies"
        return self._pages("teams_channel", url)

    def channel_thread_messages(self, team, channel):
        """Stream roots and expanded replies, including all continuation pages."""
        if {"team": team, "channel": channel} not in self.bindings["teams_channels"]:
            raise ValueError("Channel is outside this project's configured channels.")
        path = f"/teams/{_segment(team)}/channels/{_segment(channel)}/messages"
        for root in self._pages("teams_channel", path, **{"$expand": "replies", "$top": 50}):
            yield root
            yield from root["replies"]
            if root.get("replies@odata.nextLink"):
                yield from self._pages("teams_channel", root["replies@odata.nextLink"])

    def sharepoint_children(self, folder=None):
        site = _segment(self.bindings["sharepoint_site"])
        parent = "items/" + _segment(folder) if folder else "root"
        return self._pages("sharepoint", f"/sites/{site}/drive/{parent}/children",
                           **{"$select": "id,name,webUrl,eTag,file,folder,lastModifiedDateTime"})

    def sharepoint_file(self, item):
        """Read file bytes on demand. The signed download URL stays inside the helper."""
        import requests
        site = _segment(self.bindings["sharepoint_site"])
        url = f"/sites/{site}/drive/items/{_segment(item)}"
        metadata = self._request("sharepoint", "GET", url,
                                 params={"$select": "id,file,@microsoft.graph.downloadUrl"}).json()
        signed = metadata.get("@microsoft.graph.downloadUrl", "")
        if not signed.startswith("https://") or "file" not in metadata:
            raise ValueError("SharePoint did not return a downloadable file.")
        # This request is already authorized by the signed URL. Suppress .netrc
        # credentials and do not forward the Graph bearer token to the download host.
        try:
            response = requests.get(signed, auth=lambda request: request, allow_redirects=False, timeout=60)
        except requests.RequestException:
            raise RuntimeError("SharePoint file download failed in transit.") from None
        if response.status_code != 200:
            raise RuntimeError(f"SharePoint file download returned HTTP {response.status_code}.")
        return response.content

    def note_pages(self):
        section = _segment(self.bindings["onenote_section"])
        return self._pages("notes_read", f"/me/onenote/sections/{section}/pages",
                           **{"$select": "id,title,lastModifiedDateTime,links"})

    def _note_path(self, page):
        if not any(note["id"] == page for note in self.note_pages()):
            raise ValueError("Page is outside the project's OneNote section.")
        return f"/me/onenote/pages/{_segment(page)}/content"

    def read_note(self, page):
        return self._request("notes_read", "GET", self._note_path(page)).text

    def create_note(self, title, text):
        section = _segment(self.bindings["onenote_section"])
        html = f"<html><head><title>{escape(title)}</title></head><body>{_paragraphs(text)}</body></html>"
        return self._request("notes_create", "POST", f"/me/onenote/sections/{section}/pages",
                             headers={"Content-Type": "text/html"}, data=html.encode()).json()

    def append_note(self, page, text):
        self._request("notes_edit", "PATCH", self._note_path(page),
                      json=[{"target": "body", "action": "append", "content": _paragraphs(text)}])

    def calendar(self, start, end):
        if start.utcoffset() is None or end.utcoffset() is None or start >= end:
            raise ValueError("Supply a timezone-aware calendar interval.")
        return self._pages("calendar", "/me/calendarView", startDateTime=start.isoformat(), endDateTime=end.isoformat(),
                           **{"$select": "id,subject,start,end,webLink,onlineMeeting,isCancelled"})

    def meetings_for_link(self, join_url):
        # Calendar join URLs and onlineMeeting IDs are different identifiers.
        literal = join_url.replace("'", "''")
        return self._pages("meeting_lookup", "/me/onlineMeetings", **{"$filter": f"JoinWebUrl eq '{literal}'"})

    def transcripts(self, meeting):
        return self._pages("transcripts", f"/me/onlineMeetings/{_segment(meeting)}/transcripts")

    def transcript_text(self, meeting, transcript):
        url = f"/me/onlineMeetings/{_segment(meeting)}/transcripts/{_segment(transcript)}/content"
        return self._request("transcripts", "GET", url, params={"$format": "text/vtt"}).text


def _paragraphs(text):
    return "".join(f"<p>{escape(line)}</p>" for line in text.splitlines())

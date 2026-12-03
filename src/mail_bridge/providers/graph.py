"""Outlook and Microsoft 365 through Microsoft Graph, read-only (Mail.Read)."""

from collections.abc import Callable
from datetime import UTC, datetime

import requests

from ..model import Mail
from ..poll import AuthExpired
from ..sanitize import html_to_text
from . import TIMEOUT, check_id

GRAPH = "https://graph.microsoft.com/v1.0"
SELECT = "id,internetMessageId,from,subject,receivedDateTime,webLink,body,isDraft,parentFolderId"
PREFER = 'IdType="ImmutableId", outlook.body-content-type="text"'
MAX_PAGES = 20


def _parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(UTC)


class GraphGet:
    """The one way the bridge talks to Graph: a GET to graph.microsoft.com, nothing else."""

    prefer = PREFER

    def __init__(self, name: str, auth: Callable[[], str], session=None):
        self.name = name
        self.auth = auth
        self.session = session or requests.Session()

    def _get(self, url: str, params: dict | None = None) -> dict:
        if not url.startswith(GRAPH + "/"):
            raise RuntimeError("refusing a Graph link to another host")
        headers = {"Authorization": f"Bearer {self.auth()}", "Prefer": self.prefer}
        r = self.session.get(url, params=params, headers=headers, timeout=TIMEOUT)
        if r.status_code == 401:
            raise AuthExpired(self.name)
        r.raise_for_status()
        return r.json()


class GraphReader(GraphGet):
    def __init__(self, mailbox: str, auth: Callable[[], str], session=None):
        super().__init__(mailbox, auth, session)
        self.mailbox = mailbox
        self._skip_folders: set[str] | None = None

    def _mail(self, m: dict) -> Mail:
        ea = (m.get("from") or {}).get("emailAddress") or {}
        name, addr = ea.get("name") or "", ea.get("address") or ""
        body = m.get("body") or {}
        text = body.get("content") or ""
        if (body.get("contentType") or "").lower() == "html":
            text = html_to_text(text)
        return Mail(
            mailbox=self.mailbox,
            provider_id=m["id"],
            message_id=m.get("internetMessageId"),
            sender=f"{name} <{addr}>" if name else addr,
            subject=m.get("subject") or "",
            received=_parse_time(m["receivedDateTime"]),
            link=m.get("webLink") or "",
            body_text=text,
        )

    def _skipped(self) -> set[str]:
        """The Sent Items and Drafts folder ids, so the owner's own mail never matches."""
        if self._skip_folders is None:
            ids = set()
            for well_known in ("sentitems", "drafts"):
                ids.add(self._get(f"{GRAPH}/me/mailFolders/{well_known}", {"$select": "id"})["id"])
            self._skip_folders = ids
        return self._skip_folders

    def _keep(self, m: dict) -> bool:
        return not m.get("isDraft") and m.get("parentFolderId") not in self._skipped()

    def fetch(self, since: datetime) -> list[Mail]:
        stamp = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        params = {
            "$filter": f"receivedDateTime ge {stamp}",
            "$select": SELECT,
            "$orderby": "receivedDateTime asc",
            "$top": "50",
        }
        self._skipped()
        data = self._get(f"{GRAPH}/me/messages", params)
        out = [self._mail(m) for m in data.get("value", []) if self._keep(m)]
        pages = 1
        while data.get("@odata.nextLink") and pages < MAX_PAGES:
            data = self._get(data["@odata.nextLink"])
            out += [self._mail(m) for m in data.get("value", []) if self._keep(m)]
            pages += 1
        return out

    def fetch_one(self, provider_id: str) -> Mail:
        check_id(provider_id)
        return self._mail(self._get(f"{GRAPH}/me/messages/{provider_id}", {"$select": SELECT}))

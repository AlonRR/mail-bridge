"""Gmail through the Gmail API, read-only (gmail.readonly)."""

import base64
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import quote

import requests

from ..model import Mail
from ..poll import AuthExpired
from ..sanitize import html_to_text
from . import TIMEOUT, check_id

API = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
MAX_PAGES = 20


def _decode(data: str) -> str:
    raw = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    return raw.decode("utf-8", errors="replace")


def _find(part: dict, mime: str) -> str | None:
    if part.get("mimeType") == mime and (part.get("body") or {}).get("data"):
        return _decode(part["body"]["data"])
    for p in part.get("parts") or []:
        got = _find(p, mime)
        if got is not None:
            return got
    return None


class GmailReader:
    def __init__(self, mailbox: str, auth: Callable[[], str], session=None, account=""):
        self.mailbox = mailbox
        self.auth = auth
        self.session = session or requests.Session()
        self.account = account

    def _get(self, url: str, params: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.auth()}"}
        r = self.session.get(url, params=params, headers=headers, timeout=TIMEOUT)
        if r.status_code == 401:
            raise AuthExpired(self.mailbox)
        r.raise_for_status()
        return r.json()

    def _link(self, message_id: str | None, provider_id: str) -> str:
        base = "https://mail.google.com/mail/"
        if self.account:
            base += "?authuser=" + quote(self.account, safe="")
        if message_id:
            mid = message_id.strip().strip("<>")
            return base + "#search/" + quote("rfc822msgid:" + mid, safe="")
        return base + "#all/" + quote(provider_id, safe="")

    def _mail(self, m: dict) -> Mail:
        payload = m.get("payload") or {}
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        text = _find(payload, "text/plain")
        if text is None:
            html = _find(payload, "text/html")
            text = html_to_text(html) if html else ""
        msgid = headers.get("message-id")
        return Mail(
            mailbox=self.mailbox,
            provider_id=m["id"],
            message_id=msgid,
            sender=headers.get("from", ""),
            subject=headers.get("subject", ""),
            received=datetime.fromtimestamp(int(m["internalDate"]) / 1000, tz=UTC),
            link=self._link(msgid, m["id"]),
            body_text=text,
        )

    def fetch(self, since: datetime) -> list[Mail]:
        q = f"after:{int(since.timestamp())} -in:drafts -in:sent -in:chats"
        params = {"q": q, "maxResults": "100"}
        ids: list[str] = []
        for _ in range(MAX_PAGES):
            data = self._get(API, params)
            ids += [x["id"] for x in data.get("messages", [])]
            if not data.get("nextPageToken"):
                break
            params = {**params, "pageToken": data["nextPageToken"]}
        out = []
        for i in ids:
            data = self._get(f"{API}/{check_id(i)}", {"format": "full"})
            labels = set(data.get("labelIds") or [])
            if "DRAFT" in labels or ("SENT" in labels and "INBOX" not in labels):
                continue  # the owner's own drafts and sent mail never match
            out.append(self._mail(data))
        return sorted(out, key=lambda m: m.received)

    def fetch_one(self, provider_id: str) -> Mail:
        check_id(provider_id)
        return self._mail(self._get(f"{API}/{provider_id}", {"format": "full"}))

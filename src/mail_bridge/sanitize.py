"""Turning untrusted mail text into something safe to put on one line of a bus message."""

import re
import unicodedata
from email.utils import parseaddr
from html.parser import HTMLParser

SUBJECT_MAX = 120
_ADDR = re.compile(r"^[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")


def _strip_controls(s: str) -> str:
    # Cc: control characters (newlines, bell); Cf: format characters (bidi overrides,
    # zero-width joiners), which can make a line display differently from what it holds.
    return "".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") else c for c in s)


def sender_address(raw: str) -> str:
    """The bare address from a From header, lowercased; "" if there is no usable one."""
    _, addr = parseaddr(_strip_controls(raw or ""))
    addr = addr.strip().lower()
    return addr if _ADDR.match(addr) else ""


def clean_subject(raw: str, limit: int | None = SUBJECT_MAX) -> str:
    """One line of plain text; cut to `limit` characters, or not at all when limit is None."""
    out = " ".join(_strip_controls(raw or "").split())
    if limit is not None and len(out) > limit:
        out = out[: limit - 1] + "…"
    return out


def clean_link(url: str) -> str:
    """Only an https link with no whitespace or control characters; "" otherwise."""
    url = url or ""
    if not url.startswith("https://") or any(
        c.isspace() or unicodedata.category(c) in ("Cc", "Cf") for c in url
    ):
        return ""
    return url


class _Text(HTMLParser):
    _SKIP = {"script", "style", "head", "title", "noscript"}
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self.skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self.skip:
            self.skip -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html or "")
    p.close()
    text = "".join(p.parts).replace("\xa0", " ")
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)

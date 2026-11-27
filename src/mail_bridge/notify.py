"""A Home Assistant notification to the owner's phone (D7), for a sign-in that expired."""

import re
from collections.abc import Callable

import requests

_SERVICE = re.compile(r"^[a-z0-9_]{1,80}$")


class HaNotifier:
    def __init__(self, url: str, service: str, auth: Callable[[], str], post=requests.post):
        if not _SERVICE.match(service or ""):
            raise ValueError("the notify service is a Home Assistant name such as mobile_app_x")
        if not url.startswith(("http://", "https://")):
            raise ValueError("bad Home Assistant URL")
        self.url = url.rstrip("/") + f"/api/services/notify/{service}"
        self.auth = auth
        self.post = post

    def notify(self, title: str, message: str) -> None:
        r = self.post(
            self.url,
            json={"title": title, "message": message},
            headers={"Authorization": f"Bearer {self.auth()}"},
            timeout=20,
        )
        if r.status_code >= 300:
            raise RuntimeError(f"Home Assistant answered {r.status_code}")

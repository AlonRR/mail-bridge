"""A fake HTTP session that answers from made-up recorded responses."""


class FakeResp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, routes):
        self.routes = routes  # list of (predicate(url, params) -> bool, FakeResp)
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {}), dict(headers or {})))
        for pred, resp in self.routes:
            if pred(url, params or {}):
                return resp
        raise AssertionError(f"no fake route for {url} {params}")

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


class RecordingSession:
    """A fake HTTP transport for the calendar tests that records the method of every request.

    Only GET is answered. Any other method is recorded and then refused, so a test can assert
    that the calendar reader never wrote anything (D50 (a)).
    """

    def __init__(self, routes):
        self.routes = routes  # list of (predicate(url, params) -> bool, FakeResp)
        self.requests = []  # (METHOD, url, params, headers)

    @property
    def methods(self):
        return [r[0] for r in self.requests]

    def _record(self, method, url, params, headers):
        self.requests.append((method, url, dict(params or {}), dict(headers or {})))

    def get(self, url, params=None, headers=None, timeout=None):
        self._record("GET", url, params, headers)
        for pred, resp in self.routes:
            if pred(url, params or {}):
                return resp
        raise AssertionError(f"no fake route for {url} {params}")

    def request(self, method, url, **kw):
        self._record(method.upper(), url, kw.get("params"), kw.get("headers"))
        raise AssertionError(f"a calendar reader sent {method}")

    def post(self, url, **kw):
        return self.request("POST", url, **kw)

    def patch(self, url, **kw):
        return self.request("PATCH", url, **kw)

    def put(self, url, **kw):
        return self.request("PUT", url, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)

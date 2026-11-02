"""Test helper: a routing fake for VerdaClient._request (the one HTTP seam).

Routes are keyed by (METHOD, path). A route value is either a single
(status, data) tuple, or a list of them popped in order (for endpoints that must
answer differently across calls, e.g. POST /instances 503 then 200, or GET
/instances none-then-running). Every call is recorded for order assertions.
"""
from ansible_collections.fundament.cloud.plugins.module_utils import verda


class Router:
    def __init__(self, routes=None):
        self.calls = []              # (method, path, body)
        self.routes = routes or {}

    def set(self, method, path, value):
        self.routes[(method, path)] = value

    def __call__(self, method, path, body=None, query=None, auth=True):
        self.calls.append((method, path, body))
        key = (method, path)
        if key not in self.routes:
            raise AssertionError(f"unexpected request {method} {path}")
        value = self.routes[key]
        if isinstance(value, list):
            return value.pop(0)
        return value

    def paths(self):
        return [(m, p) for (m, p, _b) in self.calls]


def make_client(router):
    client = verda.VerdaClient("cid", "csecret")
    client._token = "test-token"      # skip the auth round-trip
    client._request = router
    return client

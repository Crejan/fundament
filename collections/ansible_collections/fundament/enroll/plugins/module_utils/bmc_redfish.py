"""A minimal Redfish client for BMCs: the bmc_bios and bmc_account modules.

Basic auth from the Python HTTP client only: a password never reaches a
command line or the terminal. BMC certificates are self-signed, so TLS is not
verified. Without a user the client sends no Authorization header (the service
root is unauthenticated).

"""

import base64
import json
import ssl
import urllib.error
import urllib.request

HTTPError = urllib.error.HTTPError


def etag_of(body, headers):
    return headers.get("ETag") or (body or {}).get("@odata.etag")


class Redfish:
    def __init__(self, address, user=None, password=None, timeout=15):
        self.base = f"https://{address}"
        self.auth = ("Basic " + base64.b64encode((f"{user}:{password}").encode()).decode()
                     if user else None)
        self.timeout = timeout
        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def request(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if self.auth:
            req.add_header("Authorization", self.auth)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        with urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx) as resp:
            raw = resp.read()
            return (json.loads(raw) if raw else {}), resp.headers

    def get(self, path):
        return self.request("GET", path)[0]

    def read(self, path):
        """(body, etag); (None, None) when the resource does not exist yet (404)."""
        try:
            body, headers = self.request("GET", path)
        except HTTPError as exc:
            if exc.code == 404:
                return None, None
            raise
        return body, etag_of(body, headers)

    def patch(self, path, body, if_match=None, if_none_match=None):
        headers = {}
        if if_match:
            headers["If-Match"] = if_match
        if if_none_match:
            headers["If-None-Match"] = if_none_match
        return self.request("PATCH", path, body, headers)[0]

    def post(self, path, body):
        return self.request("POST", path, body)[0]

    def logs_in(self):
        """Whether the credentials are accepted; 401/403 is False, anything else raises."""
        try:
            self.request("GET", "/redfish/v1/Systems")
        except HTTPError as exc:
            if exc.code in (401, 403):
                return False
            raise
        return True

    def members(self, path):
        """The @odata.id of every member of a collection."""
        return [m["@odata.id"] for m in self.get(path).get("Members", [])]

    def system(self):
        path = self.members("/redfish/v1/Systems")[0]
        body, headers = self.request("GET", path)
        return path, body, etag_of(body, headers)

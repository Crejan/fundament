"""fundament-dns-source-verda <settings>: the provider's running instances as A records.

The two calls of the provider's API the controller's client (fundament.cloud, module_utils
verda) makes for the same answer: the OAuth2 client-credentials token, then the instances.
That client is an Ansible module_util and a host carries no Ansible, so the calls are made
here through the kit's HTTP primitive, on the same credential slot,
`<client id>:<client secret>`.

An instance without an address yet is skipped; instance names are not unique at the provider,
so a name two instances share gets an id suffix each and neither takes the other's record.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from typing import Any

from ..http import http_request
from ..settings import SettingsError
from . import settings

DEFAULT_API_BASE = "https://api.verda.com/v1"
TIMEOUT = 30
_UNSAFE = re.compile(r"[^a-z0-9-]+")


class SourceError(Exception):
    pass


def label(name: str) -> str:
    return _UNSAFE.sub("-", name.strip().lower()).strip("-")[:63].strip("-")


def _call(url: str, *, data: dict | None = None, token: str | None = None) -> Any:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    answer = http_request(url, timeout=TIMEOUT, method="POST" if data is not None else "GET",
                          data=json.dumps(data).encode() if data is not None else None,
                          headers=headers, max_bytes=8 << 20)
    where = url.split("?")[0]
    if not answer.answered:
        raise SourceError(f"{where}: {answer.error}")
    if not answer.ok:
        raise SourceError(f"{where}: HTTP {answer.status}")
    try:
        return answer.json()
    except ValueError:
        raise SourceError(f"{where}: no JSON") from None


def instances(api_base: str, credential: str) -> list[dict]:
    client_id, _, secret = credential.strip().partition(":")
    if not client_id or not secret:
        raise SourceError("the token is not <client id>:<client secret>")
    auth = _call(f"{api_base}/oauth2/token", data={
        "grant_type": "client_credentials", "client_id": client_id, "client_secret": secret})
    if not isinstance(auth, dict) or not auth.get("access_token"):
        raise SourceError("the token endpoint answered without an access_token")
    found = _call(f"{api_base}/instances?status=running", token=auth["access_token"])
    if not isinstance(found, list) or not all(isinstance(i, dict) for i in found):
        raise SourceError("the instances endpoint answered no list of instances")
    return found


def records(found: list[dict]) -> list[dict[str, str]]:
    usable = [i for i in found if i.get("ip") and label(str(i.get("hostname") or ""))]
    counts = Counter(label(str(i["hostname"])) for i in usable)
    out = []
    for i in usable:
        base = label(str(i["hostname"]))
        name = base if counts[base] == 1 else label(f"{base[:54]}-{str(i.get('id', ''))[:8]}")
        out.append({"name": name, "type": "A", "value": str(i["ip"])})
    return out


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: fundament-dns-source-verda <settings>", file=sys.stderr)
        return 2
    try:
        source = settings(args[0])["source"]
        with open(str(source.get("token_file") or ""), encoding="utf-8") as handle:
            credential = handle.read()
        api_base = str(source.get("api_base") or DEFAULT_API_BASE).rstrip("/")
        json.dump(records(instances(api_base, credential)), sys.stdout)
    except (SettingsError, SourceError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0

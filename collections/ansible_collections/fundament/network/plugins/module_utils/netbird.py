# The NetBird management API, read side: every list the mesh inventory names, through one
# HTTP seam (`open_url`, which the tests replace). The client sends GET and nothing else.
#
# Endpoints, as the OpenAPI document "NetBird REST API" (info.version 0.0.1, paths under
# /api) and docs.netbird.io/api/resources/* state them; none of these lists paginates (only
# the event endpoints take page and page_size):
#   GET /api/accounts                      [Account], settings.network_range
#   GET /api/groups                        [Group], peers and resources by id
#   GET /api/peers                         [PeerBatch]
#   GET /api/networks                      [Network], router and resource ids
#   GET /api/networks/{id}/routers         [NetworkRouter]
#   GET /api/networks/{id}/resources       [NetworkResource]
#   GET /api/routes                        [Route], deprecated in favour of networks
#   GET /api/policies                      [Policy], rules with GroupMinimum sources
#   GET /api/dns/nameservers               [NameserverGroup], groups by id
#   GET /api/dns/settings                  DNSSettings
#   GET /api/setup-keys                    [SetupKey]; its `key` is never kept
#   GET /api/posture-checks                [PostureCheck]
# Auth is a personal access token, `Authorization: Token <token>`.
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError

from ansible.module_utils.urls import open_url

# A management older than the Networks API, or one without the deprecated routes, answers
# 404 on these: the inventory says so and reads on.
OPTIONAL = ("/api/networks", "/api/routes")
# What each object keeps: names and facts for the review, never a key, a user or an address
# a person connects from.
GROUP = ("id", "name", "issued")
PEER = ("id", "name", "ip", "connected", "approval_required")
ROUTER = ("id", "metric", "masquerade", "enabled")
RESOURCE = ("id", "name", "description", "address", "type", "enabled")
ROUTE = ("id", "network_id", "description", "network", "domains", "metric", "masquerade",
         "enabled", "network_type", "keep_route")
POLICY = ("id", "name", "description", "enabled")
RULE = ("name", "enabled", "action", "bidirectional", "protocol", "ports", "port_ranges")
NAMESERVER = ("id", "name", "description", "nameservers", "enabled", "primary", "domains",
              "search_domains_enabled")
SETUP_KEY = ("name", "type", "expires", "used_times", "usage_limit", "revoked", "state")
POSTURE = ("id", "name", "description")


class NetbirdError(Exception):
    """A read that did not come back; the message names the path and the status."""


class NetbirdClient:
    def __init__(self, api, token, timeout=30):
        self.api = api.rstrip("/")
        self._token = token
        self.timeout = timeout
        self.requests = 0

    def get(self, path):
        """(status, parsed body) of one GET. A redirect is not followed: it would carry the
        token to another URL."""
        self.requests += 1
        headers = {"Authorization": "Token " + self._token, "Accept": "application/json"}
        try:
            resp = open_url(self.api + path, headers=headers, method="GET",
                            timeout=self.timeout, validate_certs=True, follow_redirects="none")
            status, text = resp.getcode(), resp.read()
        except HTTPError as exc:
            status, text = exc.code, exc.read() if exc.fp is not None else b""
        except URLError as exc:
            raise NetbirdError(f"GET {self.api}{path}: {exc.reason}") from None
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        try:
            return status, json.loads(text) if text else None
        except ValueError:
            return status, text

    def read(self, path, kind=list):
        status, data = self.get(path)
        if status == 404 and path in OPTIONAL:
            return None
        if status in (401, 403):
            raise NetbirdError(f"GET {path}: HTTP {status}, the management refused the token")
        if status == 429:
            raise NetbirdError(f"GET {path}: HTTP 429, the API's rate limit; run again later")
        if 300 <= status < 400:
            raise NetbirdError(f"GET {path}: HTTP {status}, a redirect; the provider's api "
                               "names the API base")
        if status != 200 or not isinstance(data, kind):
            message = data.get("message") if isinstance(data, dict) else None
            raise NetbirdError(f"GET {path}: HTTP {status}"
                               + (f", {message}" if message else ", not the documented shape"))
        return data


def _pick(obj, keys):
    return {k: obj.get(k) for k in keys}


def _names(items):
    return sorted(str(i.get("name")) for i in items or () if isinstance(i, dict))


def read_account(client):
    """Every object the inventory reviews, normalised to names: a group, a peer or a resource
    named by id is resolved; what the management does not offer is listed in `missing`."""
    missing = []
    accounts = client.read("/api/accounts")
    settings = (accounts[0].get("settings") or {}) if accounts else {}
    raw_groups = client.read("/api/groups")
    peers = client.read("/api/peers")
    group_names = {g.get("id"): g.get("name") for g in raw_groups}
    peer_names = {p.get("id"): p.get("name") for p in peers}
    networks = []
    listed = client.read("/api/networks")
    if listed is None:
        missing.append("/api/networks: 404, a management without the Networks API")
    for net in listed or ():
        base = f"/api/networks/{net.get('id')}"
        routers = client.read(f"{base}/routers")
        resources = client.read(f"{base}/resources")
        networks.append({
            "id": net.get("id"), "name": net.get("name"), "description": net.get("description"),
            "routers": [{**_pick(r, ROUTER),
                         "peer": peer_names.get(r.get("peer"), r.get("peer")),
                         "peer_groups": [group_names.get(g, g) for g in r.get("peer_groups") or ()]}
                        for r in routers],
            "resources": [{**_pick(r, RESOURCE), "groups": _names(r.get("groups"))}
                          for r in resources]})
    addresses = {r["id"]: r["address"] for n in networks for r in n["resources"]}
    groups = [{**_pick(g, GROUP), "peers": _names(g.get("peers")),
               "resources": sorted(str(addresses.get(r.get("id"), r.get("id")))
                                   for r in g.get("resources") or ())}
              for g in raw_groups]
    routes = client.read("/api/routes")
    if routes is None:
        missing.append("/api/routes: 404, a management without the deprecated routes")
    def resource(ref):
        """A rule's resource: a peer by name, a network resource by its address."""
        if not isinstance(ref, dict) or not ref.get("id"):
            return None
        if ref.get("type") == "peer":
            return f"peer {peer_names.get(ref['id'], ref['id'])}"
        return str(addresses.get(ref["id"], ref["id"]))

    policies = [{**_pick(p, POLICY), "source_posture_checks": p.get("source_posture_checks") or [],
                 "rules": [{**_pick(r, RULE), "sources": _names(r.get("sources")),
                            "destinations": _names(r.get("destinations")),
                            "source_resource": resource(r.get("sourceResource")),
                            "destination_resource": resource(r.get("destinationResource"))}
                           for r in p.get("rules") or ()]}
                for p in client.read("/api/policies")]
    nameservers = [{**_pick(n, NAMESERVER),
                    "groups": [group_names.get(g, g) for g in n.get("groups") or ()]}
                   for n in client.read("/api/dns/nameservers")]
    dns = client.read("/api/dns/settings", dict)
    setup_keys = [_pick(k, SETUP_KEY) for k in client.read("/api/setup-keys")]
    checks = [{**_pick(c, POSTURE), "checks": sorted((c.get("checks") or {}).keys())}
              for c in client.read("/api/posture-checks")]
    posture = {c["id"]: c["name"] for c in checks}
    for policy in policies:
        policy["source_posture_checks"] = [posture.get(i, i)
                                           for i in policy["source_posture_checks"]]
    ranges = [r for r in (settings.get("network_range"), settings.get("network_range_v6")) if r]
    return {
        "settings": {"network_range": settings.get("network_range"),
                     "network_range_v6": settings.get("network_range_v6"),
                     "dns_domain": settings.get("dns_domain")},
        "seen": ranges + [p["ip"] for p in peers if p.get("ip")],
        "groups": groups,
        "peers": [{**_pick(p, PEER), "groups": _names(p.get("groups"))} for p in peers],
        "networks": networks,
        "routes": [{**_pick(r, ROUTE),
                    "peer": peer_names.get(r.get("peer"), r.get("peer")),
                    "peer_groups": [group_names.get(g, g) for g in r.get("peer_groups") or ()],
                    "groups": [group_names.get(g, g) for g in r.get("groups") or ()],
                    "access_control_groups": [group_names.get(g, g)
                                              for g in r.get("access_control_groups") or ()]}
                   for r in routes or ()],
        "policies": policies,
        "nameservers": nameservers,
        "dns_settings": {"disabled_management_groups": [
            group_names.get(g, g) for g in dns.get("disabled_management_groups") or ()]},
        "setup_keys": setup_keys,
        "posture_checks": checks,
        "missing": missing,
        "requests": client.requests,
    }

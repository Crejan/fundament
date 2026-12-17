# The NetBird management API: every list the mesh inventory names (GET), and the writes of the
# converge (POST, PUT, DELETE on the six kinds it owns), through one HTTP seam (`open_url`,
# which the tests replace). The inventory's play sends GET and nothing else.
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
# The converge writes, each whole-object (PUT replaces what it names):
#   /api/groups[/{id}]                    {name, peers: [id], resources: [{id, type}]}
#   /api/networks[/{id}]                  {name, description}
#   /api/networks/{id}/resources[/{rid}]  {name, description, address, enabled, groups: [id]}
#   /api/networks/{id}/routers[/{rid}]    {peer_groups: [id], metric, masquerade, enabled}
#   /api/policies[/{id}]                  {name, description, enabled, rules}
#   /api/dns/nameservers[/{id}]           {name, description, nameservers, enabled,
#                                          groups: [id], primary, domains, search_domains_enabled}
# each with POST (create), PUT (replace) and DELETE.
# Auth is a personal access token, `Authorization: Token <token>`.
from __future__ import annotations

import json
import time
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
# The name prefix that marks an object as the product's (`fundament_model.meshnet.MARK`), and
# the start of the description of every object that has one.
MARK = "fundament:"
DESCRIBED = "fundament "
# Kinds the converge writes, in write order; deletes run in reverse.
WRITE_ORDER = ("group", "network", "resource", "router", "policy", "nameserver")
# Kinds whose delete takes access away: it runs although a write of the same run failed.
REVOKING = ("policy", "nameserver")
RETRIES = 4
RETRY_CAP = 30


class NetbirdError(Exception):
    """A request that did not come back; the message names the path and the status. `applied`:
    the steps of a converge done before it failed."""

    def __init__(self, message, applied=None):
        super().__init__(message)
        self.applied = applied or []


class NetbirdClient:
    def __init__(self, api, token, timeout=30):
        if not str(api).startswith("https://"):
            raise NetbirdError(f"the API base {api} is not an https URL: the token is sent "
                               "to it, so it is never sent in clear")
        self.api = api.rstrip("/")
        self._token = token
        self.timeout = timeout
        self.requests = 0

    def get(self, path):
        """(status, parsed body) of one GET. A redirect is not followed: it would carry the
        token to another URL."""
        return self.call("GET", path)

    def call(self, method, path, body=None):
        """(status, parsed body) of one request; a 429 is retried after the delay it names."""
        for attempt in range(RETRIES + 1):
            status, data, wait = self._send(method, path, body)
            if status != 429 or attempt == RETRIES:
                return status, data
            time.sleep(wait)
        raise AssertionError("unreachable")

    def _send(self, method, path, body):
        self.requests += 1
        headers = {"Authorization": "Token " + self._token, "Accept": "application/json"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body)
        wait = 1
        try:
            resp = open_url(self.api + path, data=data, headers=headers, method=method,
                            timeout=self.timeout, validate_certs=True, follow_redirects="none")
            status, text = resp.getcode(), resp.read()
        except HTTPError as exc:
            status, text = exc.code, exc.read() if exc.fp is not None else b""
            if status == 429:
                after = str((exc.headers or {}).get("Retry-After", ""))
                wait = min(int(after), RETRY_CAP) if after.isdigit() else wait
        except URLError as exc:
            raise NetbirdError(f"{method} {self.api}{path}: {exc.reason}") from None
        return status, self._parse(text), wait

    @staticmethod
    def _parse(text):
        if isinstance(text, bytes):
            text = text.decode("utf-8", "replace")
        try:
            return json.loads(text) if text else None
        except ValueError:
            return text

    def write(self, method, path, body=None):
        """The parsed answer of a POST, PUT or DELETE; anything but 200 is an error naming the
        request and the status, with the API's message. The token is in no message."""
        status, data = self.call(method, path, body)
        if status in (401, 403):
            raise NetbirdError(f"{method} {path}: HTTP {status}, the management refused the "
                               "token")
        if status != 200:
            message = data.get("message") if isinstance(data, dict) else None
            raise NetbirdError(f"{method} {path}: HTTP {status}"
                               + (f", {message}" if message else ""))
        return data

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
               "resource_refs": [_pick(r, ("id", "type")) for r in g.get("resources") or ()],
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
    return {
        "settings": {"network_range": settings.get("network_range"),
                     "network_range_v6": settings.get("network_range_v6"),
                     "dns_domain": settings.get("dns_domain")},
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


def is_marked(kind, obj):
    """Whether an object of the account is the product's: its name starts with `fundament:`,
    and where the kind has a description, that starts with `fundament ` too. A hand-made object
    that only borrows the name is not marked, and is never written or deleted."""
    if not str(obj.get("name") or "").startswith(MARK):
        return False
    return kind == "group" or str(obj.get("description") or "").startswith(DESCRIBED)


def _collection(kind, network=None):
    base = {"group": "/api/groups", "network": "/api/networks", "policy": "/api/policies",
            "nameserver": "/api/dns/nameservers"}
    if kind in base:
        return base[kind]
    return f"/api/networks/{network}/{'resources' if kind == 'resource' else 'routers'}"


def _held(found):
    """Every object the converge may name by id, by (kind, id): the object, and its network's."""
    out = {}
    for kind, key in (("group", "groups"), ("network", "networks"), ("policy", "policies"),
                      ("nameserver", "nameservers")):
        for obj in found.get(key) or ():
            out[(kind, obj.get("id"))] = (obj, None)
    for net in found.get("networks") or ():
        for kind, key in (("resource", "resources"), ("router", "routers")):
            for obj in net.get(key) or ():
                out[(kind, obj.get("id"))] = (obj, net)
    return out


def check_steps(found, steps):
    """What in a plan's steps writes an object the product did not mark; empty when none.
    Checked before the first write, from the account as it was read."""
    held = _held(found)
    created = {step["name"] for step in steps if step["op"] == "create"
               and step["kind"] == "network"}
    problems = []
    for step in steps:
        op, kind, name = step["op"], step["kind"], step["name"]
        if kind not in WRITE_ORDER or op not in ("create", "update", "delete"):
            problems.append(f"{op} {kind} {name}: not a step the converge takes")
        elif op == "create":
            ok = str(name).startswith(MARK) and (
                kind not in ("resource", "router") or str(step["network"]).startswith(MARK)
                and (step["network"] in created or any(
                    n.get("name") == step["network"] and is_marked("network", n)
                    for n in found.get("networks") or ())))
            if not ok:
                problems.append(f"create {kind} {name}: not named as the product's own")
        else:
            obj, net = held.get((kind, step.get("id")), (None, None))
            ok = obj is not None and (
                (kind == "router" or is_marked(kind, obj))
                and (net is None or is_marked("network", net)))
            if not ok:
                problems.append(f"{op} {kind} {name}: {step.get('id')} is not an object the "
                                "product marked")
    return problems


class _Ids:
    """Name -> id of what steps may refer to by name: the account's groups, peers and
    networks, and whatever the run created."""

    def __init__(self, found):
        self.map = {"group": {g["name"]: g["id"] for g in found.get("groups") or ()},
                    "peer": {p["name"]: p["id"] for p in found.get("peers") or ()},
                    "network": {n["name"]: n["id"] for n in found.get("networks") or ()}}

    def one(self, kind, name):
        try:
            return self.map[kind][name]
        except KeyError:
            raise NetbirdError(f"no {kind} named {name}") from None

    def many(self, kind, names):
        return [self.one(kind, n) for n in names or ()]


def _wire(kind, body, ids):
    """A step's body with the names it holds turned into the ids the API takes."""
    body = dict(body)
    if kind == "group":
        body["peers"] = ids.many("peer", body.get("peers"))
    elif kind == "resource":
        body["groups"] = ids.many("group", body.get("groups"))
    elif kind == "router":
        body["peer_groups"] = ids.many("group", body.get("peer_groups"))
    elif kind == "nameserver":
        body["groups"] = ids.many("group", body.get("groups"))
    elif kind == "policy":
        body["rules"] = [{**r, "sources": ids.many("group", r.get("sources")),
                          "destinations": ids.many("group", r.get("destinations"))}
                         for r in body.get("rules") or ()]
    return body


def _apply_step(client, ids, step, check_mode):
    op, kind, name = step["op"], step["kind"], step["name"]
    net = ids.map["network"].get(step.get("network")) if step.get("network") else None
    path = _collection(kind, net)
    entry = {"op": op, "kind": kind, "name": name, "id": step.get("id")}
    if not check_mode:
        if op == "delete":
            client.write("DELETE", f"{path}/{step['id']}")
        else:
            body = _wire(kind, step["body"], ids)
            if op == "create":
                made = client.write("POST", path, body)
                entry["id"] = made.get("id") if isinstance(made, dict) else None
                if not entry["id"]:
                    raise NetbirdError(f"POST {path}: no id in the answer")
            else:
                client.write("PUT", f"{path}/{step['id']}", body)
        if kind in ("group", "network"):
            if op == "delete":
                ids.map[kind].pop(name, None)
            else:
                ids.map[kind][name] = entry["id"]
    return entry


def apply_steps(client, found, steps, check_mode=False):
    """Run a plan's steps in order and return what each did. Refuses, before any write, a
    step on an object that is not marked. A check run sends nothing. After a failed step only
    the deletes of policies and nameserver groups still run, so what a removed flow admitted
    does not stay open because another write fails; the error then carries what was applied."""
    problems = check_steps(found, steps)
    if problems:
        raise NetbirdError("; ".join(problems))
    ids = _Ids(found)
    done, errors, skipped = [], [], 0
    for step in steps:
        if errors and not (step["op"] == "delete" and step["kind"] in REVOKING):
            skipped += 1
            continue
        try:
            done.append(_apply_step(client, ids, step, check_mode))
        except NetbirdError as exc:
            errors.append(str(exc))
    if errors:
        raise NetbirdError(f"{'; '.join(errors)} ({len(done)} step(s) applied, {skipped} not "
                           "run after the failure; the next run plans the rest)", done)
    return done

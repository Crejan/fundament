"""A stand-in of the NetBird management API, behind `open_url`, for the converge's tests.

It keeps the account as the API does (ids it mints, groups held by their resources, a network's
routers and resources inside it) and answers the endpoints the product calls with what the
OpenAPI document "NetBird REST API" 0.0.1 states for them: the required fields of each request
body, the ids a body names must exist, a router names peer groups or a peer, a rule's ports
exclude its port ranges and belong to tcp and udp, a nameserver group is primary or has match
domains, a PUT replaces the whole object (a group's `resources` left out empties it). Beyond the
document, a delete of a group something still names is refused, the strict reading of an
answer the document does not give. A recorded account seeds it; every request is recorded.
"""

from __future__ import annotations

import io
import json
from copy import deepcopy
from urllib.error import HTTPError
from urllib.parse import urlsplit

PROTOCOLS = ("all", "tcp", "udp", "icmp", "netbird-ssh")


class _Response:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def getcode(self):
        return 200

    def read(self):
        return self.body


class Standin:
    def __init__(self, seed: dict, token: str):
        self.token = token
        self.calls: list[tuple[str, str, object]] = []
        self.n = 0
        self.static = {p: deepcopy(seed[p]) for p in (
            "/api/accounts", "/api/peers", "/api/routes", "/api/dns/settings",
            "/api/setup-keys", "/api/posture-checks")}
        self.groups = {g["id"]: {"name": g["name"], "issued": g.get("issued", "api"),
                                 "peers": [p["id"] for p in g["peers"]]}
                       for g in seed["/api/groups"]}
        self.networks, self.routers, self.resources = {}, {}, {}
        for net in seed["/api/networks"]:
            self.networks[net["id"]] = {"name": net["name"],
                                        "description": net.get("description", "")}
            for r in seed[f"/api/networks/{net['id']}/routers"]:
                self.routers[r["id"]] = {**deepcopy(r), "network": net["id"]}
            for r in seed[f"/api/networks/{net['id']}/resources"]:
                self.resources[r["id"]] = {**deepcopy(r), "network": net["id"],
                                           "groups": [g["id"] for g in r["groups"]]}
        self.policies = {p["id"]: {**deepcopy(p), "rules": [
            {**r, "sources": [g["id"] for g in r["sources"]],
             "destinations": [g["id"] for g in r["destinations"]]} for r in p["rules"]]}
            for p in seed["/api/policies"]}
        self.nameservers = {n["id"]: deepcopy(n) for n in seed["/api/dns/nameservers"]}

    # -- the account as the API renders it ---------------------------------------------------
    def _mint(self, prefix):
        self.n += 1
        return f"{prefix}-new{self.n}"

    def _ref(self, gid):
        return {"id": gid, "name": self.groups[gid]["name"]}

    def _group(self, gid):
        g = self.groups[gid]
        held = [{"id": i, "type": "host"} for i, r in self.resources.items()
                if gid in r["groups"]]
        peers = [{"id": p, "name": next(x["name"] for x in self.static["/api/peers"]
                                        if x["id"] == p)} for p in g["peers"]]
        return {"id": gid, "name": g["name"], "issued": g["issued"], "peers": peers,
                "peers_count": len(peers), "resources": held, "resources_count": len(held)}

    def _read(self, path):
        if path in self.static:
            return deepcopy(self.static[path])
        if path == "/api/groups":
            return [self._group(g) for g in self.groups]
        if path == "/api/networks":
            return [{"id": i, **n, "routers": [r for r, v in self.routers.items()
                                               if v["network"] == i],
                     "resources": [r for r, v in self.resources.items() if v["network"] == i],
                     "policies": [], "routing_peers_count": 0}
                    for i, n in self.networks.items()]
        for kind, store in (("routers", self.routers), ("resources", self.resources)):
            if path.startswith("/api/networks/") and path.endswith(f"/{kind}"):
                net = path.split("/")[3]
                if net not in self.networks:
                    raise _Error(404, "network not found")
                return [self._render(kind, i, v) for i, v in store.items()
                        if v["network"] == net]
        if path == "/api/policies":
            return [{**p, "rules": [{**r, "sources": [self._ref(g) for g in r["sources"]],
                                     "destinations": [self._ref(g) for g in r["destinations"]]}
                                    for r in p["rules"]]} for i, p in
                    ((i, {"id": i, **v}) for i, v in self.policies.items())]
        if path == "/api/dns/nameservers":
            return [{"id": i, **v} for i, v in self.nameservers.items()]
        raise _Error(404, f"no such path {path}")

    def _render(self, kind, i, v):
        out = {k: x for k, x in v.items() if k != "network"}
        if kind == "resources":
            out["groups"] = [self._ref(g) for g in v["groups"]]
            out["type"] = "host"
        return {"id": i, **out}

    # -- validation ------------------------------------------------------------------------
    def _need(self, body, *fields):
        if not isinstance(body, dict):
            raise _Error(422, "invalid body")
        for f in fields:
            if f not in body:
                raise _Error(422, f"{f} is required")

    def _groups_exist(self, ids):
        for g in ids or ():
            if g not in self.groups:
                raise _Error(422, f"group {g} not found")

    def _group_in_use(self, gid):
        users = [f"policy {p['name']}" for p in self.policies.values() for r in p["rules"]
                 if gid in r["sources"] + r["destinations"]]
        users += [f"nameserver group {n['name']}" for n in self.nameservers.values()
                  if gid in n["groups"]]
        users += [f"router {i}" for i, r in self.routers.items()
                  if gid in r.get("peer_groups", ())]
        users += [f"resource {r['name']}" for r in self.resources.values() if gid in r["groups"]]
        users += [f"route {r['id']}" for r in self.static["/api/routes"]
                  if gid in r.get("peer_groups", []) + r.get("groups", [])]
        if users:
            raise _Error(422, f"group is linked to {users[0]}")

    def _policy(self, body):
        self._need(body, "name", "enabled", "rules")
        if not body["rules"]:
            raise _Error(422, "a policy needs a rule")
        for r in body["rules"]:
            self._need(r, "name", "enabled", "bidirectional", "protocol", "action")
            if r["protocol"] not in PROTOCOLS or r["action"] not in ("accept", "drop"):
                raise _Error(422, "invalid protocol or action")
            if r.get("ports") and r.get("port_ranges"):
                raise _Error(422, "ports and port_ranges exclude each other")
            if (r.get("ports") or r.get("port_ranges")) and r["protocol"] not in ("tcp", "udp"):
                raise _Error(422, f"ports are not valid for protocol {r['protocol']}")
            if not r.get("sources") or not r.get("destinations"):
                raise _Error(422, "a rule needs a source and a destination group")
            self._groups_exist(r["sources"] + r["destinations"])

    def _nameserver(self, body):
        self._need(body, "name", "description", "nameservers", "enabled", "groups", "primary",
                   "domains", "search_domains_enabled")
        if not 1 <= len(body["name"]) <= 40:
            raise _Error(422, "name is 1 to 40 characters")
        if not 1 <= len(body["nameservers"]) <= 3:
            raise _Error(422, "a nameserver group has one to three nameservers")
        for s in body["nameservers"]:
            self._need(s, "ip", "ns_type", "port")
        if bool(body["primary"]) == bool(body["domains"]):
            raise _Error(422, "a group is primary or has match domains, not both or neither")
        if body["search_domains_enabled"] and not body["domains"]:
            raise _Error(422, "search domains need match domains")
        if not body["groups"]:
            raise _Error(422, "a nameserver group needs a distribution group")
        self._groups_exist(body["groups"])

    def _router(self, body):
        self._need(body, "metric", "masquerade", "enabled")
        if not 1 <= body["metric"] <= 9999:
            raise _Error(422, "metric is 1 to 9999")
        if bool(body.get("peer")) == bool(body.get("peer_groups")):
            raise _Error(422, "a router names a peer or peer groups, not both or neither")
        self._groups_exist(body.get("peer_groups"))

    def _resource(self, body):
        self._need(body, "name", "address", "enabled", "groups")
        self._groups_exist(body["groups"])

    # -- writes ------------------------------------------------------------------------------
    def _write(self, method, path, body):
        parts = path.strip("/").split("/")[1:]  # after `api`
        if parts[0] == "groups":
            return self._write_group(method, parts, body)
        if parts[0] == "networks":
            return self._write_network(method, parts, body)
        if parts[:2] == ["dns", "nameservers"]:
            return self._crud(method, parts[2:], body, self.nameservers, "ns",
                              self._nameserver, lambda b: dict(b))
        if parts[0] == "policies":
            return self._crud(method, parts[1:], body, self.policies, "pol", self._policy,
                              lambda b: {**b, "source_posture_checks": b.get(
                                  "source_posture_checks", []), "rules": [
                                  {"id": self._mint("rule"), **r} for r in b["rules"]]})
        raise _Error(404, f"no such path {path}")

    def _crud(self, method, rest, body, store, prefix, check, make):
        if method == "POST" and not rest:
            check(body)
            i = self._mint(prefix)
            store[i] = make(body)
            return {"id": i, **store[i]}
        if not rest or rest[0] not in store:
            raise _Error(404, "not found")
        i = rest[0]
        if method == "DELETE":
            del store[i]
            return {}
        check(body)
        store[i] = make(body)
        return {"id": i, **store[i]}

    def _write_group(self, method, parts, body):
        if method == "DELETE":
            if len(parts) < 2 or parts[1] not in self.groups:
                raise _Error(404, "not found")
            self._group_in_use(parts[1])
            del self.groups[parts[1]]
            return {}
        self._need(body, "name")
        for p in body.get("peers") or ():
            if not any(x["id"] == p for x in self.static["/api/peers"]):
                raise _Error(422, f"peer {p} not found")
        gid = parts[1] if len(parts) > 1 else self._mint("grp")
        if method == "PUT" and gid not in self.groups:
            raise _Error(404, "not found")
        listed = {r["id"] for r in body.get("resources") or ()}
        for rid in listed:
            if rid not in self.resources:
                raise _Error(422, f"resource {rid} not found")
        self.groups[gid] = {"name": body["name"], "issued": self.groups.get(gid, {}).get(
            "issued", "api"), "peers": list(body.get("peers") or ())}
        for rid, res in self.resources.items():  # the whole object: what it does not list leaves
            held = gid in res["groups"]
            if rid in listed and not held:
                res["groups"].append(gid)
            elif held and rid not in listed:
                res["groups"].remove(gid)
        return self._group(gid)

    def _write_network(self, method, parts, body):
        if len(parts) <= 2:
            if method == "DELETE":
                if len(parts) < 2 or parts[1] not in self.networks:
                    raise _Error(404, "not found")
                for store in (self.routers, self.resources):
                    for i in [i for i, v in store.items() if v["network"] == parts[1]]:
                        del store[i]
                del self.networks[parts[1]]
                return {}
            self._need(body, "name")
            nid = parts[1] if len(parts) > 1 else self._mint("net")
            if method == "PUT" and nid not in self.networks:
                raise _Error(404, "not found")
            self.networks[nid] = {"name": body["name"],
                                  "description": body.get("description", "")}
            return {"id": nid, **self.networks[nid]}
        nid, kind = parts[1], parts[2]
        if nid not in self.networks:
            raise _Error(404, "network not found")
        store, check = ((self.routers, self._router) if kind == "routers"
                        else (self.resources, self._resource))
        rest = parts[3:]
        if method != "DELETE" and rest and rest[0] in store and store[rest[0]]["network"] != nid:
            raise _Error(404, "not found")
        if method == "POST" and not rest:
            check(body)
            i = self._mint("rtr" if kind == "routers" else "res")
            store[i] = {**deepcopy(body), "network": nid}
            return {"id": i, **body}
        if not rest or rest[0] not in store or store[rest[0]]["network"] != nid:
            raise _Error(404, "not found")
        if method == "DELETE":
            del store[rest[0]]
            return {}
        check(body)
        store[rest[0]] = {**deepcopy(body), "network": nid}
        return {"id": rest[0], **body}

    # -- the seam ----------------------------------------------------------------------------
    def __call__(self, url, data=None, headers=None, method=None, **_):
        path = urlsplit(url).path
        body = json.loads(data) if data else None
        self.calls.append((method, path, body))
        try:
            if headers.get("Authorization") != f"Token {self.token}":
                raise _Error(401, "token invalid")
            if method == "GET":
                return _Response(self._read(path))
            return _Response(self._write(method, path, body))
        except _Error as err:
            raise HTTPError(url, err.code, err.message, {},
                            io.BytesIO(json.dumps({"message": err.message}).encode())) from None

    def writes(self):
        return [(m, p, b) for m, p, b in self.calls if m != "GET"]

    def snapshot(self):
        """The account as a read gives it, for a before and after."""
        return {p: self._read(p) for p in (
            "/api/groups", "/api/networks", "/api/policies", "/api/dns/nameservers")} | {
            f"/api/networks/{n}/{k}": self._read(f"/api/networks/{n}/{k}")
            for n in self.networks for k in ("routers", "resources")}


class _Error(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message

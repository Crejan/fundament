"""The steps that bring a NetBird account to what the model derives (`fundament_model.mesh`).

Identity is the `fundament:` name, and an object is the product's only where `is_marked` says
so (the prefix, and for a kind with a description, the description's start). The plan names a
create, an update or a delete only for such an object; a hand-made one is listed as left alone.
A hand-made object of a derived name is a refusal, never an overwrite. Writes come first, in
`WRITE_ORDER`, deletes after them in reverse, so no window has a rule missing and no group in
use is deleted. Comparison is normalised (peers, ports, domains, groups as sets), so a converged
account gives a plan of nothing.
"""

from __future__ import annotations

import ipaddress

from ansible_collections.fundament.network.plugins.module_utils.netbird import (
    DESCRIBED,
    WRITE_ORDER,
    is_marked,
)

NAMESERVER_NAME_MAX = 40
BUILT_IN_POLICY, BUILT_IN_GROUP = "Default", "All"


def _described(origin):
    return f"{DESCRIBED}{origin}; edits are overwritten"


def _set(values):
    return sorted({str(v) for v in values or ()})


def _diff(label, want, have):
    want, have = set(want), set(have)
    if want == have:
        return []
    parts = [f"+ {v}" for v in sorted(want - have)] + [f"- {v}" for v in sorted(have - want)]
    return [f"{label}: {', '.join(parts)}"]


def _field(label, want, have):
    return [] if want == have else [f"{label}: {have} -> {want}"]


def _address(value):
    try:
        return str(ipaddress.ip_network(str(value), strict=False))
    except ValueError:
        return str(value)


def _ranges(rule):
    """A rule's ports as a set of (first, last); empty: every port."""
    out = {(int(p), int(p)) for p in rule.get("ports") or () if str(p).isdigit()}
    out |= {(int(r["start"]), int(r["end"])) for r in rule.get("port_ranges") or ()
            if isinstance(r, dict) and "start" in r and "end" in r}
    return out


def _wire_ports(ranges):
    """`ports` for single ports, `port_ranges` where any is a range; the API takes one."""
    if not ranges:
        return {}
    if all(a == b for a, b in ranges):
        return {"ports": [str(a) for a, _ in sorted(ranges)]}
    return {"port_ranges": [{"start": a, "end": b} for a, b in sorted(ranges)]}


def _rule_key(rule):
    return (rule.get("protocol"), rule.get("action"), bool(rule.get("bidirectional")),
            bool(rule.get("enabled", True)), tuple(_set(rule.get("sources"))),
            tuple(_set(rule.get("destinations"))), tuple(sorted(_ranges(rule))),
            bool(rule.get("source_resource") or rule.get("destination_resource")))


def _rule_text(key):
    proto, action, bidi, enabled, sources, dests, ports, bound = key
    shown = ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in ports) or "every port"
    return (f"{action} {proto} {shown}: {', '.join(sources) or '-'} -> {', '.join(dests) or '-'}"
            + (" (bidirectional)" if bidi else "") + ("" if enabled else " (disabled)")
            + (" (resource-bound)" if bound else ""))


class _Plan:
    def __init__(self, found, wanted):
        self.found, self.wanted = found, wanted
        self.writes = {k: [] for k in WRITE_ORDER}
        self.deletes = {k: [] for k in WRITE_ORDER}
        self.refusals, self.notes = [], list(wanted.get("notes") or ())
        self.foreign, self.unchanged = {}, 0
        self.peers = {}
        for p in found.get("peers") or ():
            self.peers.setdefault(p.get("name"), []).append(p)

    # -- helpers -------------------------------------------------------------------------
    def _by_name(self, objs):
        out = {}
        for obj in objs:
            out.setdefault(obj.get("name"), []).append(obj)
        return out

    def _step(self, op, kind, name, why, body=None, found=None, network=None):
        step = {"op": op, "kind": kind, "name": name, "why": why}
        if body is not None:
            step["body"] = body
        if found is not None:
            step["id"] = found.get("id")
        if network is not None:
            step["network"] = network
        (self.writes if op != "delete" else self.deletes)[kind].append(step)

    def _decide(self, kind, name, same, body, why_fn, network=None):
        """One derived object against the account's objects of its name: a create, an update, a
        refusal or nothing."""
        label = f"{kind} {name}"
        if len(same) > 1:
            ids = ", ".join(str(o.get("id")) for o in same)
            self.refusals.append(f"{label}: {len(same)} objects carry this name ({ids}); "
                                 "remove the extra ones by hand")
        elif same and not is_marked(kind, same[0]):
            self.refusals.append(f"{label}: a hand-made object of this name stands "
                                 f"({same[0].get('id')}); the converge never overwrites one")
        elif not same:
            self._step("create", kind, name, ["not in the account"], body, network=network)
        else:
            why = why_fn(same[0])
            if why:
                self._step("update", kind, name, why, body, same[0], network)
            else:
                self.unchanged += 1

    def _surplus(self, kind, objs, wanted_names, network=None, owned=False):
        """The account's objects that the model no longer derives: marked ones are deleted
        (`owned`: every one, as the objects of a marked network), the rest are left alone."""
        for obj in objs:
            if obj.get("name") in wanted_names:
                continue
            if owned or is_marked(kind, obj):
                self._step("delete", kind, obj.get("name") or kind, ["the model no longer "
                           "derives it"], found=obj, network=network)
            else:
                self.foreign.setdefault(kind, []).append(obj.get("name"))

    # -- refusals that hold before anything is planned ---------------------------------------
    def _preflight(self):
        found, wanted = self.found, self.wanted
        if (wanted.get("policies") or wanted.get("nameservers")):
            members = wanted.get("source_group")
            held = [g for g in found.get("groups") or () if g.get("name") == members]
            if not members:
                self.refusals.append("the provider states no members, the group of the "
                                     "management the policies admit; nothing is written")
            elif not held:
                self.refusals.append(f"no group named {members} in the account: it is the "
                                     "operator's, the product never makes it")
            elif len(held) > 1:
                self.refusals.append(f"{len(held)} groups named {members} "
                                     f"({', '.join(str(g.get('id')) for g in held)}): the "
                                     "source group must be one")
        if wanted.get("networks") and any(m.startswith("/api/networks")
                                          for m in found.get("missing") or ()):
            self.refusals.append("the management has no Networks API (404 on /api/networks): "
                                 "the model's routing cannot be written")
        settings = found.get("settings") or {}
        for key in ("prefix", "prefix6"):
            want, have = wanted.get(key), settings.get(
                "network_range" if key == "prefix" else "network_range_v6")
            if want and have and ipaddress.ip_network(str(want)) != ipaddress.ip_network(have):
                self.refusals.append(f"the provider's {key} is {want}, the account's range is "
                                     f"{have}; the product never renumbers a mesh")
            elif want and not have:
                self.notes.append(f"the account reports no {key} to compare with {want}")
        for name in wanted.get("peers") or ():
            if len(self.peers.get(name, ())) > 1:
                ids = ", ".join(str(p.get("id")) for p in self.peers[name])
                self.refusals.append(f"peer {name}: {len(self.peers[name])} peers carry this "
                                     f"name ({ids}), a re-enrolled host's stale peer; delete "
                                     "the old one")
        for item in wanted.get("nameservers") or ():
            if len(item["name"]) > NAMESERVER_NAME_MAX:
                self.refusals.append(f"nameserver group {item['name']}: the API takes at most "
                                     f"{NAMESERVER_NAME_MAX} characters in a name")

    # -- kinds ---------------------------------------------------------------------------
    def groups(self):
        found = self.found.get("groups") or []
        by_name = self._by_name(found)
        wanted = self.wanted.get("groups") or []
        for g in wanted:
            enrolled = [p for p in g["peers"] if len(self.peers.get(p, ())) == 1]
            for p in g["peers"]:
                if p not in self.peers:
                    self.notes.append(f"peer {p} is not enrolled: group {g['name']} lacks it "
                                      "until the next run after its enrolment")
            body = {"name": g["name"], "peers": enrolled}
            same = by_name.get(g["name"], [])
            member = set(same[0].get("peers") or ()) if len(same) == 1 else set()
            for p in enrolled:
                peer = self.peers[p][0]
                if peer.get("approval_required"):
                    self.refusals.append(f"peer {p} ({peer.get('id')}) waits for approval in "
                                         f"the management: approve it, or remove it, before "
                                         f"group {g['name']} takes it")
                elif p not in member:
                    # A name is all the model knows of a peer: the one who runs the plan sees
                    # which peer of the account it is taking.
                    self.notes.append(f"group {g['name']} takes peer {p}: id {peer.get('id')}, "
                                      f"mesh address {peer.get('ip')}")

            def why(obj, enrolled=enrolled):
                return _diff("peers", enrolled, obj.get("peers"))

            if len(same) == 1 and is_marked("group", same[0]):
                body["resources"] = list(same[0].get("resource_refs") or ())
            self._decide("group", g["name"], same, body, why)
        names = {g["name"] for g in wanted}
        self._surplus("group", found, names)

    def _group_in_use(self, group):
        """What the account's hand-made objects still hold of a group the plan deletes."""
        f, out = self.found, []
        name = group.get("name")
        for p in f.get("policies") or ():
            if not is_marked("policy", p) and any(
                    name in (r.get("sources") or []) + (r.get("destinations") or [])
                    for r in p.get("rules") or ()):
                out.append(f"policy {p.get('name')}")
        out += [f"nameserver group {n.get('name')}" for n in f.get("nameservers") or ()
                if not is_marked("nameserver", n) and name in (n.get("groups") or ())]
        for n in f.get("networks") or ():
            if is_marked("network", n):
                continue
            if any(name in (r.get("peer_groups") or ()) for r in n.get("routers") or ()) or any(
                    name in (r.get("groups") or ()) for r in n.get("resources") or ()):
                out.append(f"network {n.get('name')}")
        out += [f"route {r.get('network_id') or r.get('id')}" for r in f.get("routes") or ()
                if name in (r.get("peer_groups") or []) + (r.get("groups") or [])
                + (r.get("access_control_groups") or [])]
        if name in (f.get("dns_settings") or {}).get("disabled_management_groups") or ():
            out.append("the DNS settings")
        return out

    def networks(self):
        found = self.found.get("networks") or []
        by_name = self._by_name(found)
        wanted = self.wanted.get("networks") or []
        for n in wanted:
            body = {"name": n["name"], "description": _described(f"segment {n['segment']}")}
            same = by_name.get(n["name"], [])
            self._decide("network", n["name"], same, body,
                         lambda o, b=body: _field("description", b["description"],
                                                  o.get("description")))
            mine = same[0] if len(same) == 1 and is_marked("network", same[0]) else None
            if same and mine is None:
                continue  # refused above: nothing inside it is touched
            self._resources(n, mine)
            self._routers(n, mine)
        names = {n["name"] for n in wanted}
        for net in found:
            if net.get("name") not in names and is_marked("network", net):
                for r in net.get("resources") or ():
                    self._step("delete", "resource", r.get("name"), ["its network goes"],
                               found=r, network=net["name"])
                for r in net.get("routers") or ():
                    self._step("delete", "router", f"{net['name']} router", ["its network goes"],
                               found=r, network=net["name"])
        self._surplus("network", found, names)

    def _resources(self, n, mine):
        have = (mine or {}).get("resources") or []
        by_name = self._by_name(have)
        for r in n["resources"]:
            body = {"name": r["name"], "description": _described(f"segment {n['segment']}"),
                    "address": r["address"], "enabled": r["enabled"], "groups": r["groups"]}

            def why(o, b=body):
                return (_field("address", _address(b["address"]), _address(o.get("address")))
                        + _diff("groups", b["groups"], o.get("groups"))
                        + _field("enabled", b["enabled"], o.get("enabled"))
                        + _field("description", b["description"], o.get("description")))

            self._decide("resource", r["name"], by_name.get(r["name"], []), body, why,
                         network=n["name"])
        if mine is not None:
            self._surplus("resource", have, {r["name"] for r in n["resources"]},
                          network=n["name"])

    def _routers(self, n, mine):
        want = n["routers"][0]
        body = {"peer_groups": want["peer_groups"], "metric": want["metric"],
                "masquerade": want["masquerade"], "enabled": want["enabled"]}
        have = (mine or {}).get("routers") or []
        name = f"{n['name']} router"
        if not have:
            self._step("create", "router", name, ["not in the account"], body, network=n["name"])
            return
        first = have[0]
        why = (_diff("peer groups", body["peer_groups"], first.get("peer_groups"))
               + _field("peer", None, first.get("peer"))
               + _field("masquerade", body["masquerade"], first.get("masquerade"))
               + _field("metric", body["metric"], first.get("metric"))
               + _field("enabled", body["enabled"], first.get("enabled")))
        if why:
            self._step("update", "router", name, why, body, first, n["name"])
        else:
            self.unchanged += 1
        for extra in have[1:]:
            self._step("delete", "router", name, ["a second router in a network of the product"],
                       found=extra, network=n["name"])

    def policies(self):
        found = self.found.get("policies") or []
        by_name = self._by_name(found)
        wanted = self.wanted.get("policies") or []
        for p in wanted:
            rules = []
            for r in p["rules"]:
                ranges = {(a, b) for a, b in r["ports"] or ()}
                rules.append({"name": r["name"], "enabled": r["enabled"], "action": r["action"],
                              "bidirectional": r["bidirectional"], "protocol": r["protocol"],
                              "sources": list(p["sources"]),
                              "destinations": list(r["destinations"]), **_wire_ports(ranges)})
            body = {"name": p["name"], "description": _described(f"flow {p['flow']} from the "
                                                                  "mesh"),
                    "enabled": True, "rules": rules}

            def why(o, b=body):
                want = {_rule_key(r) for r in b["rules"]}
                have = {_rule_key(r) for r in o.get("rules") or ()}
                return (_diff("rules", {_rule_text(k) for k in want},
                              {_rule_text(k) for k in have})
                        + _field("enabled", True, o.get("enabled"))
                        + _field("description", b["description"], o.get("description"))
                        + _diff("posture checks", [], o.get("source_posture_checks")))

            self._decide("policy", p["name"], by_name.get(p["name"], []), body, why)
        self._surplus("policy", found, {p["name"] for p in wanted})
        for p in found:
            if p.get("name") == BUILT_IN_POLICY and any(
                    BUILT_IN_GROUP in (r.get("sources") or []) and BUILT_IN_GROUP in (
                        r.get("destinations") or []) and r.get("enabled", True)
                    for r in p.get("rules") or ()):
                self.notes.append("the vendor's Default policy stands: while it does, every "
                                  "peer reaches every peer's mesh address whatever the flows say")

    def nameservers(self):
        found = self.found.get("nameservers") or []
        by_name = self._by_name(found)
        wanted = self.wanted.get("nameservers") or []
        for n in wanted:
            body = {"name": n["name"], "description": _described(f"dns service {n['service']}"),
                    "enabled": n["enabled"], "nameservers": n["nameservers"],
                    "groups": n["groups"], "primary": n["primary"], "domains": n["domains"],
                    "search_domains_enabled": n["search_domains_enabled"]}

            def servers(items):
                return [f"{s.get('ip')}:{s.get('port')}/{s.get('ns_type')}" for s in items or ()]

            def why(o, b=body):
                return (_diff("nameservers", servers(b["nameservers"]),
                              servers(o.get("nameservers")))
                        + _diff("domains", b["domains"], o.get("domains"))
                        + _diff("groups", b["groups"], o.get("groups"))
                        + _field("primary", b["primary"], o.get("primary"))
                        + _field("search domains", b["search_domains_enabled"],
                                 o.get("search_domains_enabled"))
                        + _field("enabled", b["enabled"], o.get("enabled"))
                        + _field("description", b["description"], o.get("description")))

            self._decide("nameserver", n["name"], by_name.get(n["name"], []), body, why)
        self._surplus("nameserver", found, {n["name"] for n in wanted})

    def left_alone(self):
        f = self.found
        for r in f.get("routes") or ():
            self.foreign.setdefault("route", []).append(r.get("network_id") or r.get("id"))
        for kind, key in (("group", "groups"), ("network", "networks"), ("policy", "policies"),
                          ("nameserver", "nameservers")):
            names = {o.get("name") for o in f.get(key) or ()}
            self.foreign[kind] = sorted(n for n in self.foreign.get(kind, []) if n in names)
        self.foreign = {k: v for k, v in sorted(self.foreign.items()) if v}

    def guard_deletes(self):
        for step in self.deletes["group"]:
            for obj in self.found.get("groups") or ():
                if obj.get("id") == step.get("id"):
                    used = self._group_in_use(obj)
                    if used:
                        self.refusals.append(f"group {obj.get('name')} is no longer derived, "
                                             f"but is still held by {', '.join(used)}")

    def run(self):
        self._preflight()
        self.groups()
        self.networks()
        self.policies()
        self.nameservers()
        self.left_alone()
        self.guard_deletes()
        steps = [s for k in WRITE_ORDER for s in self.writes[k]]
        steps += [s for k in reversed(WRITE_ORDER) for s in self.deletes[k]]
        count = {op: sum(1 for s in steps if s["op"] == op) for op in ("create", "update",
                                                                       "delete")}
        lines = [f"{s['op']} {s['kind']} {s['name']}"
                 + (f" ({'; '.join(s['why'])})" if s["op"] == "update" else "") for s in steps]
        lines += [f"left alone, hand-made {kind}: {', '.join(map(str, names))}"
                  for kind, names in self.foreign.items()]
        return {"provider": self.wanted.get("provider"), "steps": steps,
                "refusals": list(dict.fromkeys(self.refusals)),
                "notes": list(dict.fromkeys(self.notes)),
                "foreign": self.foreign, "lines": lines,
                "summary": {**count, "unchanged": self.unchanged,
                            "foreign": sum(len(v) for v in self.foreign.values())}}


def netbird_plan(found, wanted):
    """The plan: steps in write order, what refuses the run, notes, the hand-made objects left
    alone, printable lines and a count."""
    return _Plan(found, wanted).run()


class FilterModule:
    def filters(self):
        return {"netbird_plan": netbird_plan}

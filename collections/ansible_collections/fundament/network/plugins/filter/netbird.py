"""A NetBird account's objects against what the model derives (`fundament_model.mesh`).

Each object the account holds is `owned` (the model derives one of that name, or a hand-made
one holds what a derived one would: `corresponds` names it), `would-change` (owned, with the
fields that differ) or `no-model-fact` (nothing in the model states it). A derived object the
account lacks is listed as absent. Identity is the `fundament:` name; a hand-made object
matches by function: a group by its peers and resources, a network by its routing peers and a
prefix that holds its resources, a route by its network and routing peers, a policy by its
protocols, ports and destinations, a nameserver group by its match domains (the same, or a
part of them). Sources are not compared: the review judges them.
"""

from __future__ import annotations

import ipaddress

from fundament_model.mesh import MARK

OWNED, WOULD_CHANGE, NO_MODEL_FACT = "owned", "would-change", "no-model-fact"
CLASSES = (OWNED, WOULD_CHANGE, NO_MODEL_FACT)
# The vendor's own objects of every account.
BUILT_IN_GROUP = "All"
BUILT_IN_POLICY = "Default"
TAKEOVER = "hand-made; a takeover (step 4) would rename it to"


def _net(value):
    try:
        return ipaddress.ip_network(str(value), strict=False)
    except ValueError:
        return None


def _within(net, prefix) -> bool:
    return (net is not None and prefix is not None and net.version == prefix.version
            and net.subnet_of(prefix))


def _addr(value) -> str:
    """An address as the model writes it (`<ip>/32`); a domain as it is."""
    net = _net(value)
    return str(net) if net is not None else str(value)


def _marked(name) -> bool:
    return str(name or "").startswith(MARK)


def _set(values) -> list[str]:
    return sorted({str(v) for v in values or ()})


def _diff(label, want, have) -> list[str]:
    want, have = set(want), set(have)
    if want == have:
        return []
    parts = [f"+ {v}" for v in sorted(want - have)] + [f"- {v}" for v in sorted(have - want)]
    return [f"{label}: {', '.join(parts)}"]


def _field(label, want, have) -> list[str]:
    return [] if want == have else [f"{label}: {have} -> {want}"]


def _entry(name, cls, reason, fields, corresponds=None, differences=()):
    return {"name": str(name), "class": cls, "reason": reason, "corresponds": corresponds,
            "differences": list(differences), "fields": fields}


def _owned(name, found_name, differences, reason, fields):
    hand = "" if found_name == name else f"; {TAKEOVER} {name}"
    cls = WOULD_CHANGE if differences else OWNED
    return _entry(found_name, cls, reason + hand, fields,
                  None if found_name == name else name, differences)


class _Account:
    """The found objects with the lookups the comparisons share."""

    def __init__(self, found):
        self.found = found
        self.groups = {g["name"]: g for g in found.get("groups") or ()}

    def members(self, group_names) -> set[str]:
        return {p for g in group_names for p in (self.groups.get(g) or {}).get("peers") or ()}

    def resources(self, group_names) -> set[str]:
        return {_addr(r) for g in group_names
                for r in (self.groups.get(g) or {}).get("resources") or ()}

    def routing(self, router) -> set[str]:
        return ({router["peer"]} if router.get("peer") else set()) | self.members(
            router.get("peer_groups") or ())

    def used_by(self, group) -> list[str]:
        f, out = self.found, []
        out += [f"policy {p['name']}" for p in f.get("policies") or ()
                if any(group in r.get("sources", []) + r.get("destinations", [])
                       for r in p.get("rules") or ())]
        out += [f"nameserver group {n['name']}" for n in f.get("nameservers") or ()
                if group in n.get("groups") or ()]
        out += [f"network {n['name']}" for n in f.get("networks") or ()
                if any(group in r.get("peer_groups") or () for r in n.get("routers") or ())
                or any(group in r.get("groups") or () for r in n.get("resources") or ())]
        out += [f"route {r.get('network_id') or r.get('id')}" for r in f.get("routes") or ()
                if group in (r.get("peer_groups") or []) + (r.get("groups") or [])
                + (r.get("access_control_groups") or [])]
        if group in (f.get("dns_settings") or {}).get("disabled_management_groups") or ():
            out.append("the DNS settings")
        return list(dict.fromkeys(out))


def _groups(acct, wanted):
    by_name = {g["name"]: g for g in wanted.get("groups") or ()}
    by_function = {(frozenset(g["peers"]), frozenset(g["resources"])): g["name"]
                   for g in by_name.values() if g["peers"] or g["resources"]}
    out = []
    for g in acct.found.get("groups") or ():
        peers, resources = _set(g.get("peers")), _set(_addr(r) for r in g.get("resources") or ())
        fields = {"peers": peers, "resources": resources, "used_by": acct.used_by(g["name"])}
        want = by_name.get(g["name"]) or (None if g["name"] == BUILT_IN_GROUP else by_name.get(
            by_function.get((frozenset(peers), frozenset(resources)))))
        if want is not None:
            out.append(_owned(want["name"], g["name"],
                              _diff("peers", want["peers"], peers)
                              + _diff("resources", want["resources"], resources),
                              f"the model derives it: {want['origin']}", fields))
        elif _marked(g["name"]):
            out.append(_entry(g["name"], NO_MODEL_FACT, "marked, and the model derives no such "
                              "group: the converge (step 3) deletes it", fields))
        elif g["name"] == BUILT_IN_GROUP:
            out.append(_entry(g["name"], NO_MODEL_FACT, "the vendor's built-in group of every "
                              "peer", fields))
        else:
            out.append(_entry(g["name"], NO_MODEL_FACT, "nothing in the model states this "
                              "group", fields))
    return out, by_name


def _router_text(router, acct):
    peers = ", ".join(sorted(acct.routing(router))) or "no peer"
    return (f"{peers} via {', '.join(router.get('peer_groups') or []) or 'the peer'}, "
            f"masquerade {router.get('masquerade')}, metric {router.get('metric')}, "
            f"enabled {router.get('enabled')}")


def _network_diff(want, net, acct, marked):
    have_routers = net.get("routers") or []
    out = []
    if len(have_routers) != 1:
        out.append(f"routers: {len(have_routers)} -> 1")
    router, want_router = (have_routers or [{}])[0], want["routers"][0]
    out += _diff("routing peers", want["routing_peers"], acct.routing(router))
    if marked:
        out += _diff("router peer groups", want_router["peer_groups"],
                     router.get("peer_groups") or ())
    for key in ("masquerade", "metric", "enabled"):
        out += _field(f"router {key}", want_router[key], router.get(key))
    have = {_addr(r.get("address")): r for r in net.get("resources") or ()}
    out += _diff("resources", [r["address"] for r in want["resources"]], have)
    if marked:
        for r in want["resources"]:
            if r["address"] in have:
                out += _diff(f"resource {r['address']} groups", r["groups"],
                             have[r["address"]].get("groups") or ())
    return out


def _networks(acct, wanted):
    by_name = {n["name"]: n for n in wanted.get("networks") or ()}
    out = []
    for net in acct.found.get("networks") or ():
        routers = net.get("routers") or []
        routing = set().union(*(acct.routing(r) for r in routers)) if routers else set()
        nets = [_net(r.get("address")) for r in net.get("resources") or ()]
        fields = {"routers": [_router_text(r, acct) for r in routers],
                  "resources": [f"{_addr(r.get('address'))} ({', '.join(r.get('groups') or [])})"
                                for r in net.get("resources") or ()]}
        want = by_name.get(net["name"])
        if want is None and not _marked(net["name"]) and nets:
            want = next((w for w in by_name.values() if set(w["routing_peers"]) == routing
                         and all(_within(n, _net(w["prefix"])) for n in nets)), None)
        if want is not None:
            out.append(_owned(want["name"], net["name"],
                              _network_diff(want, net, acct, _marked(net["name"])),
                              f"the model routes segment {want['segment']} "
                              f"({want['prefix']}) through it", fields))
        elif _marked(net["name"]):
            out.append(_entry(net["name"], NO_MODEL_FACT, "marked, and no mesh-peer service "
                              "routes it: the converge (step 3) deletes it", fields))
        else:
            out.append(_entry(net["name"], NO_MODEL_FACT, "no mesh-peer service routes a "
                              "segment holding its resources through its routing peers",
                              fields))
    return out, by_name


def _routes(acct, wanted):
    networks = wanted.get("networks") or []
    out = []
    for route in acct.found.get("routes") or ():
        name = route.get("network_id") or route.get("description") or route.get("id")
        routing = ({route["peer"]} if route.get("peer") else set()) | acct.members(
            route.get("peer_groups") or ())
        prefix = _net(route.get("network"))
        fields = {"network": route.get("network") or ", ".join(route.get("domains") or []),
                  "routing_peers": sorted(routing), "masquerade": route.get("masquerade"),
                  "metric": route.get("metric"), "enabled": route.get("enabled"),
                  "distribution": route.get("groups") or [],
                  "access_control": route.get("access_control_groups") or []}
        want = next((w for w in networks if _within(prefix, _net(w["prefix"]))
                     and set(w["routing_peers"]) == routing), None)
        if prefix is not None and prefix.prefixlen == 0:
            out.append(_entry(name, NO_MODEL_FACT, "an exit node's route; the model derives "
                              "none", fields))
        elif want is not None:
            router = want["routers"][0]
            out.append(_entry(name, WOULD_CHANGE, "a deprecated route; the model derives this "
                              f"function as network {want['name']} (networks, not routes; a "
                              "route bypasses the access policies), which replaces it", fields,
                              want["name"], ["kind: route -> network"]
                              + _field("masquerade", router["masquerade"], route.get("masquerade"))
                              + _field("metric", router["metric"], route.get("metric"))))
        else:
            out.append(_entry(name, NO_MODEL_FACT, "no mesh-peer service routes this network "
                              "through these peers", fields))
    return out


def _routing_of(acct, peer):
    f = acct.found
    out = [f"network {n['name']}" for n in f.get("networks") or ()
           if any(peer in acct.routing(r) for r in n.get("routers") or ())]
    out += [f"route {r.get('network_id') or r.get('id')}" for r in f.get("routes") or ()
            if peer == r.get("peer") or peer in acct.members(r.get("peer_groups") or ())]
    return out


def _peers(acct, wanted, groups):
    model = wanted.get("peers") or {}
    owed = {host: sorted(g["name"] for g in groups.values() if host in g["peers"])
            for host in model}
    names = [p.get("name") for p in acct.found.get("peers") or ()]
    out = []
    for peer in acct.found.get("peers") or ():
        name = peer.get("name")
        routing = _routing_of(acct, name)
        fields = {"ip": peer.get("ip"), "groups": peer.get("groups") or [],
                  "routing": routing, "connected": peer.get("connected")}
        extra = []
        if names.count(name) > 1:
            extra.append(f"{names.count(name)} peers carry this name: a re-enrolled host's "
                         "stale peer, which the converge refuses")
        if peer.get("approval_required"):
            extra.append("waiting for approval")
        tail = "; " + "; ".join(extra) if extra else ""
        if name in model:
            routes = model[name]["routes"]
            have = [g for g in peer.get("groups") or () if _marked(g)]
            out.append(_owned(name, name, _diff("groups", owed[name], have),
                              f"model host {name} peers in this mesh, routing "
                              f"{', '.join(routes) or 'nothing'}{tail}", fields))
        else:
            out.append(_entry(name, NO_MODEL_FACT, "no model host peers under this name (a "
                              "person's device, or a host the model does not name)"
                              + (f"; it routes: {', '.join(routing)}" if routing else "") + tail,
                              fields))
    absent = [{"name": h, "reason": "the model's peer is not enrolled"}
              for h in model if h not in names]
    return out, absent


def _ports(rule):
    """A rule's port ranges, (start, end) each; None: every port."""
    ranges = [(int(p), int(p)) for p in rule.get("ports") or () if str(p).isdigit()]
    ranges += [(int(r["start"]), int(r["end"])) for r in rule.get("port_ranges") or ()
               if isinstance(r, dict) and "start" in r and "end" in r]
    return ranges or [None]


def _atoms(rules, destinations) -> set[tuple]:
    """(protocol, port range, destination) of every accepting, enabled rule."""
    out = set()
    for rule in rules:
        if rule.get("action") != "accept" or rule.get("enabled") is False:
            continue
        for dest in destinations(rule):
            for ports in _ports(rule):
                out.add((rule.get("protocol"), ports, dest))
    return out


def _covers(have, want) -> bool:
    proto, ports, dest = have
    w_proto, w_ports, w_dest = want
    if proto not in (w_proto, "all"):
        return False
    if ports is not None and (w_ports is None or not ports[0] <= w_ports[0] <= w_ports[1]
                              <= ports[1]):
        return False
    return dest == w_dest or _within(_net(w_dest), _net(dest))


def _rule_text(rule):
    ports = ", ".join(str(p[0]) if p[0] == p[1] else f"{p[0]}-{p[1]}"
                      for p in _ports(rule) if p) or "every port"
    source = ", ".join(rule.get("sources") or []) or rule.get("source_resource") or "-"
    dest = ", ".join(rule.get("destinations") or []) or rule.get("destination_resource") or "-"
    return (f"{rule.get('action')} {rule.get('protocol')} {ports}: {source} -> {dest}"
            + ("" if rule.get("enabled", True) else " (disabled)")
            + (" (bidirectional)" if rule.get("bidirectional") else ""))


def _policies(acct, wanted, groups):
    def found_dests(rule):
        names = rule.get("destinations") or []
        out = {_addr(r) for r in acct.resources(names)} | {
            f"peer {p}" for p in acct.members(names)}
        res = rule.get("destination_resource")
        if res:
            out.add(res if str(res).startswith("peer ") else _addr(res))
        return out

    def wanted_dests(rule):
        out = set()
        for name in rule["destinations"]:
            g = groups.get(name) or {}
            out |= set(g.get("resources") or ()) | {f"peer {p}" for p in g.get("peers") or ()}
        return out

    derived = {}
    for p in wanted.get("policies") or ():
        rules = [{**r, "ports": [str(a) for a, b in r["ports"] or () if a == b],
                  "port_ranges": [{"start": a, "end": b} for a, b in r["ports"] or ()
                                  if a != b]} for r in p["rules"]]
        derived[p["name"]] = (p, _atoms(rules, wanted_dests))
    out = []
    for policy in acct.found.get("policies") or ():
        rules = policy.get("rules") or []
        atoms = _atoms(rules, found_dests)
        fields = {"enabled": policy.get("enabled"), "rules": [_rule_text(r) for r in rules],
                  "posture_checks": policy.get("source_posture_checks") or []}
        name = policy.get("name")
        want = name if name in derived else None if name == BUILT_IN_POLICY else next(
            (n for n, (_, a) in derived.items() if atoms and a == atoms), None)
        if want is not None:
            differences = _diff("rules", {_atom_text(a) for a in derived[want][1]},
                                {_atom_text(a) for a in atoms})
            differences += _field("enabled", True, policy.get("enabled"))
            differences += [f"rule {r.get('name')}: bidirectional -> false" for r in rules
                            if r.get("bidirectional")]
            out.append(_owned(want, name, differences, f"the model derives it: flow "
                              f"{derived[want][0]['flow']} from the mesh (sources not "
                              "compared)", fields))
            continue
        overlaps = [n for n, (_, a) in derived.items()
                    if any(_covers(h, w) for h in atoms for w in a)]
        hint = f"; it admits part of {', '.join(overlaps)}" if overlaps else ""
        if _marked(name):
            reason = "marked, and no flow from the mesh derives it: the converge deletes it"
        elif name == BUILT_IN_POLICY and any(
                BUILT_IN_GROUP in r.get("sources", []) and BUILT_IN_GROUP in
                r.get("destinations", []) for r in rules):
            reason = ("the vendor's default policy: while it stands, every peer reaches every "
                      "peer's mesh address whatever the flows say")
        else:
            reason = "no flow from the mesh states it"
        out.append(_entry(name, NO_MODEL_FACT, reason + hint, fields))
    return out, derived


def _atom_text(atom):
    proto, ports, dest = atom
    shown = "every port" if ports is None else (
        str(ports[0]) if ports[0] == ports[1] else f"{ports[0]}-{ports[1]}")
    return f"{proto} {shown} to {dest}"


def _nameservers(acct, wanted):
    by_name = {n["name"]: n for n in wanted.get("nameservers") or ()}
    out = []
    for ns in acct.found.get("nameservers") or ():
        servers = _set(f"{s.get('ip')}:{s.get('port')}/{s.get('ns_type')}"
                       for s in ns.get("nameservers") or ())
        domains = _set(ns.get("domains"))
        fields = {"nameservers": servers, "domains": domains, "groups": ns.get("groups") or [],
                  "primary": ns.get("primary"), "enabled": ns.get("enabled")}
        # A hand-made group per domain still serves part of the derived one.
        want = by_name.get(ns.get("name")) or next(
            (w for w in by_name.values() if domains and set(w["domains"]) == set(domains)),
            None) or next((w for w in by_name.values() if domains and not ns.get("primary")
                           and set(domains) <= set(w["domains"])), None)
        if want is not None:
            differences = _diff("nameservers", [f"{s['ip']}:{s['port']}/{s['ns_type']}"
                                                for s in want["nameservers"]], servers)
            differences += _diff("domains", want["domains"], domains)
            for key in ("primary", "search_domains_enabled", "enabled"):
                differences += _field(key, want[key], ns.get(key))
            out.append(_owned(want["name"], ns.get("name"), differences,
                              f"the model derives it: dns service {want['service']} for the "
                              "routed segments' zones (groups not compared)", fields))
        elif _marked(ns.get("name")):
            out.append(_entry(ns.get("name"), NO_MODEL_FACT, "marked, and no dns service the "
                              "mesh is admitted to derives it: the converge deletes it", fields))
        elif ns.get("primary"):
            out.append(_entry(ns.get("name"), NO_MODEL_FACT, "a primary nameserver group (every "
                              "domain); the model derives none", fields))
        else:
            out.append(_entry(ns.get("name"), NO_MODEL_FACT, "no dns service the mesh is "
                              "admitted to serves these domains", fields))
    return out, by_name


def _absent(entries, wanted_names, kind):
    held = {e["name"] for e in entries} | {e["corresponds"] for e in entries if e["corresponds"]}
    return [{"name": n, "reason": f"the model derives this {kind}; the account has none (the "
             "converge, step 3, creates it)"} for n in wanted_names if n not in held]


def netbird_inventory(found, wanted):
    """The report: per kind the account's objects with their class and reason, the derived
    objects the account lacks, the notes, and a count per class."""
    acct = _Account(found)
    groups, wanted_groups = _groups(acct, wanted)
    networks, wanted_networks = _networks(acct, wanted)
    routes = _routes(acct, wanted)
    peers, absent_peers = _peers(acct, wanted, wanted_groups)
    policies, wanted_policies = _policies(acct, wanted, wanted_groups)
    nameservers, wanted_ns = _nameservers(acct, wanted)
    dns = (found.get("dns_settings") or {}).get("disabled_management_groups") or []
    settings = [_entry("DNS settings", NO_MODEL_FACT, "the model derives no DNS management "
                       "switch" + (f"; DNS management is off for {', '.join(dns)}" if dns
                                   else "; DNS management is on for every group"),
                       {"disabled_management_groups": dns})]
    setup_keys = [_entry(k.get("name"), NO_MODEL_FACT, f"{k.get('state')}; the model holds one "
                         f"setup key slot (site/provider/{wanted.get('provider')}/setup-key), "
                         "made by hand; which key it holds is never compared",
                         {"expires": k.get("expires")})
                  for k in found.get("setup_keys") or ()]
    posture = [_entry(c.get("name"), NO_MODEL_FACT, "the model states no posture check",
                      {"checks": c.get("checks") or [],
                       "used_by": [p["name"] for p in found.get("policies") or ()
                                   if c.get("name") in p.get("source_posture_checks") or ()]})
               for c in found.get("posture_checks") or ()]
    kinds = [
        ("groups", "Groups", groups, _absent(groups, wanted_groups, "group")),
        ("networks", "Networks, their routers and resources", networks,
         _absent(networks, wanted_networks, "network")),
        ("routes", "Routes (deprecated)", routes, []),
        ("peers", "Peers", peers, absent_peers),
        ("policies", "Policies and their rules", policies,
         _absent(policies, wanted_policies, "policy")),
        ("nameservers", "Nameserver groups", nameservers,
         _absent(nameservers, wanted_ns, "nameserver group")),
        ("dns_settings", "DNS settings", settings, []),
        ("setup_keys", "Setup keys", setup_keys, []),
        ("posture_checks", "Posture checks", posture, []),
    ]
    sections = [{"kind": k, "title": t, "objects": objs, "absent": absent}
                for k, t, objs, absent in kinds]
    summary = {c: sum(1 for s in sections for o in s["objects"] if o["class"] == c)
               for c in CLASSES}
    summary["absent"] = sum(len(s["absent"]) for s in sections)
    return {"provider": wanted.get("provider"), "settings": found.get("settings") or {},
            "requests": found.get("requests"), "prefix": wanted.get("prefix"),
            "source_group": wanted.get("source_group"),
            "notes": list(found.get("missing") or ()) + list(wanted.get("notes") or ()),
            "summary": summary, "sections": sections}


class FilterModule:
    def filters(self):
        return {"netbird_inventory": netbird_inventory}

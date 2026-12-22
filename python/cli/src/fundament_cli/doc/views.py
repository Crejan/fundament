"""The site as the pages show it: plain rows and Mermaid text, read through the model's
queries and bindings only, so a page always equals what the converge derives. A row names an
entry by its name, or as text whose entries `link` (`links.Linker`) has linked from the page.

Every list is sorted or kept in the model's own order (rules in sequence); nothing here
reads a file of the site but through `load_site`.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from fundament_model import (
    address_source,
    addresses,
    all_flows,
    backend,
    backups_on,
    classes_of,
    containers,
    datasets_on,
    flows_to,
    gateway,
    grants_on,
    names,
    nat,
    persons,
    providers,
    rendered_flows,
    role_list,
    services_on,
    shares_for_class,
    wireguard_peers,
)
from fundament_model.bindings import Refusal, bind_opnsense_converge, smart_alerted, smart_scraped
from fundament_model.derived import ADMITS, APPLIED, COVERED, OFF, implicit_flows
from fundament_model.edge import is_proxy, publications
from fundament_model.entities import AT_HOST, FENCED, Flow, Ref, Site
from fundament_model.entitlements import entitlement_hosts, entitlements, gate_groups
from fundament_model.errors import ModelError
from fundament_model.firewalls import egress_off, egress_role, firewall_off, firewall_role
from fundament_model.holders import NARROWS, WIDENS, held_rows
from fundament_model.holds import role_holds
from fundament_model.hosted import hosted_ldap, primary_mail, shared_client, shared_client_ref
from fundament_model.masquerade import host_rules as arriving_rules
from fundament_model.opnsense import attached_segments, ipsec_segments
from fundament_model.people import (
    active_grants,
    admitted,
    converged,
    holding_roles,
    hosted_client,
    without_directory_client,
)
from fundament_model.policy import flows_from, routed_segments
from fundament_model.policy import outbound as host_outbound
from fundament_model.policy_lock import enforced_at
from fundament_model.query import share_clients
from fundament_model.sources import ref_sources
from fundament_model.vulns import findings_files

from .links import FLOWS, Linker, category, slug
from .mermaid import Diagram
from .reach import entries
from .users import kept

APPLIANCE_ROLE = "fundament.network.opnsense_converge"


_SOURCE_TEXT = {"dhcp": "dhcp", "provider": "provider-assigned, not known to the site"}


def ref_text(ref: Ref | None) -> str:
    if ref is None:
        return "-"
    return ref.name if ref.kind in ("internet",) else f"{ref.kind} {ref.name}"


def ports_text(site: Site, flow: Flow) -> str:
    """What a flow narrows to: its ports, else its target service's endpoints, else all."""
    def one(proto: str, ports: Any, icmp: tuple[str, ...]) -> str:
        if ports is not None:
            return f"{proto}/{ports}"
        return f"{proto} {','.join(icmp)}" if icmp else proto
    if flow.ports:
        return " ".join(one(p.proto, p.ports, p.icmp_types) for p in flow.ports)
    if flow.target.kind == "service" and flow.target.name in site.services:
        eps = site.services[flow.target.name].endpoints
        return " ".join(sorted({one(e.proto, e.ports, e.icmp_types) for e in eps
                                if flow.endpoints is None or e.name in flow.endpoints}))
    return "any"


# --- network -------------------------------------------------------------------------------

def segments(site: Site) -> list[dict[str, Any]]:
    routed = set(routed_segments(site))
    out = []
    for seg in sorted(site.segments.values(), key=lambda s: s.name):
        gw4, gw6 = gateway(site, seg.name)
        owner = next((a.owner for a in _site_rows(site) if a.segment == seg.name
                      and gw4 is not None and a.address == gw4), None)
        out.append({"name": seg.name, "role": seg.role, "prefix": str(seg.prefix),
                    "prefix6": str(seg.prefix6) if seg.prefix6 else "", "vlan": seg.vlan,
                    "zone": seg.zone or "", "dhcp": seg.dhcp, "egress": seg.egress or "",
                    "gateway": gw4 or "", "gateway6": gw6 or "", "router": owner or "",
                    "routed": seg.name in routed})
    return out


def _site_rows(site: Site) -> list[Any]:
    return [a for h in sorted(site.hosts) for a in addresses(site, h)]


def _groups_with(site: Site, segment: str) -> set[str]:
    """The source groups the segment is a member of, through nested groups too."""
    found: set[str] = set()
    grown = True
    while grown:
        more = {g.name for g in site.groups.values() if g.name not in found
                and (segment in g.segments or set(g.groups) & found)}
        found |= more
        grown = bool(more)
    return found


def _names_segment(ref: Ref, segment: str, groups: set[str]) -> bool:
    if ref.kind in ("segment", "portal"):
        return ref.name == segment
    if ref.kind == "address":
        return ref.name.partition("/")[2] == segment
    return ref.kind == "group" and ref.name in groups


def segment_page(site: Site, name: str, link: Linker) -> dict[str, Any]:
    """One segment: its plan, the gateway and its router, the hosts with their addresses on
    it, the flows that name it (itself, an address on it, or a source group it is in), and
    the forwards and exposures entered on it."""
    seg = site.segments[name]
    plan = next(s for s in segments(site) if s["name"] == name)
    groups = _groups_with(site, name)
    flows = [f for f in all_flows(site)
             if _names_segment(f.source, name, groups) or _names_segment(f.target, name, groups)]
    gateway = plan["gateway"] or "-"
    if plan["router"]:
        gateway += f" on {link('host', plan['router'])}"
    return {
        "name": name, "note": seg.note, "role": seg.role, "prefix": plan["prefix"],
        "prefix6": plan["prefix6"], "vlan": seg.vlan, "zone": seg.zone or "",
        "gateway": gateway, "gateway6": plan["gateway6"], "dhcp": seg.dhcp,
        "pool": f"{seg.pool[0]}, indices {seg.pool[1]}-{seg.pool[2]}" if seg.pool else "",
        "egress": seg.egress or "", "routed": plan["routed"], "masquerade": seg.masquerade,
        "members": link("identity", seg.members) if seg.members else "",
        "groups": link.many("group", sorted(groups)),
        "hosts": [{"host": a.owner, "interface": a.interface or "", "address": a.cidr,
                   "address6": a.cidr6 or "", "label": a.label, "retired": a.retired}
                  for a in sorted((a for a in _site_rows(site) if a.segment == name),
                                  key=lambda a: a.index)],
        "flows": flow_rows(site, flows, link),
        "entries": [e for e in entries(site, link) if e["on"] == name],
    }


def segment_diagram(site: Site) -> str:
    """Segments with their prefixes and VLANs, each tied to the host that gateways it."""
    d = Diagram("LR")
    for seg in segments(site):
        lines = [seg["name"], f"{seg['role']}", seg["prefix"], seg["prefix6"],
                 f"VLAN {seg['vlan']}" if seg["vlan"] is not None else ""]
        sid = d.node("segment", seg["name"], *lines)
        if seg["router"]:
            kind = site.hosts[seg["router"]].kind
            rid = d.node("host", seg["router"], seg["router"], kind)
            d.edge(rid, sid, f".{site.segments[seg['name']].gateway}", "link")
    return d.render()


# Past this many providers a diagram node names the count; services.md lists them.
NODE_HOSTS = 3


def _flow_node(d: Diagram, site: Site, ref: Ref) -> str:
    if ref.kind == "service" and ref.name in site.services:
        svc = site.services[ref.name]
        hosts = providers(site, ref.name)
        where = (", ".join(hosts) if len(hosts) <= NODE_HOSTS else f"{len(hosts)} hosts") or "-"
        return d.node("service", ref.name, ref.name, f"{svc.type} on {where}")
    if ref.kind == "group":
        return d.node("group", ref.name, ref.name, "source group")
    if ref.kind in ("segment", "portal"):
        seg = site.segments.get(ref.name)
        return d.node("segment", ref.name, ref.name, str(seg.prefix) if seg else "",
                      css="segment")
    if ref.kind in ("host", "interface"):
        return d.node("host", ref.name, ref.name, ref.kind)
    return d.node("external", f"{ref.kind}-{ref.name}", ref.name, ref.kind, css="external")


# A flow category by its words; a category the site names itself is its name, capitalised.
FLOW_TITLES = {
    "dhcp": "DHCP", "pxe": "Network boot", "dns": "Name resolution", "ntp": "Time service",
    "gateway-echo": "Pings to the gateway", "scrape": "Metrics scraping",
    "command-account": "Command accounts", "proxy": "Reverse proxy upstreams",
    "idp-federation": "Identity provider to directory", "oidc": "Sign-in clients",
    "approval": "Approval services to the broker",
    "dns-zone": "DNS zones", "ca": "Certificate authority", "share": "File shares",
    "jump": "Jump hosts", "syslog": "Log shipping", "directory": "Directory clients",
    "license": "Licence service", "forward": "Port forwards",
    "forward-internet": "Port forwards open to the internet",
    "publication": "Published services", "listener": "VPN listeners",
    "cluster": "Cluster links", "pve-management": "Hypervisor management",
    "mail": "Mail relay", "egress": "Internet egress", "general": "Declared flows"}


def flow_title(name: str) -> str:
    return FLOW_TITLES.get(name) or name.replace("-", " ").capitalize()


def flow_kind_line(name: str) -> str:
    """One line on what a category holds: an implicit kind's, else the declared flows'."""
    return ADMITS.get(name) or ("Flows the site declares without a category."
                                if name == "general"
                                else f"Flows the site declares in the category {name}.")


def flow_categories(site: Site) -> dict[str, list[Flow]]:
    out: dict[str, list[Flow]] = defaultdict(list)
    for flow in rendered_flows(site):
        out[category(flow)].append(flow)
    return {k: out[k] for k in sorted(out)}


# Edges above this make a diagram nobody reads: a category this large is drawn per source.
MAX_EDGES = 20


def split_flows(flows: list[Flow]) -> list[tuple[str, list[Flow]]]:
    """The category whole, or one part per source where it is too large to read."""
    if len(flows) <= MAX_EDGES:
        return [("", flows)]
    parts: dict[str, list[Flow]] = defaultdict(list)
    for flow in flows:
        parts[f"From {ref_text(flow.source)}"].append(flow)
    return sorted(parts.items())


def flow_diagram(site: Site, flows: list[Flow]) -> str:
    d = Diagram("LR")
    for flow in flows:
        a, b = _flow_node(d, site, flow.source), _flow_node(d, site, flow.target)
        verb = "" if flow.action == "allow" else f"{flow.action.upper()} "
        d.edge(a, b, f"{verb}{flow.name}: {ports_text(site, flow)}", flow.action)
    return d.render()


# Past this many hosts the At column names the count; the firewall pages list them.
AT_HOSTS = 4


def enforced_text(at: dict[str, list[str]] | None, link: Linker) -> str:
    """Where a flow's rules are enforced, by `policy_lock.enforced_at`; `nowhere` where no
    written firewall that is on holds one, whatever the flow's `at` asks for."""
    routers, hosts = (at or {}).get("router", []), (at or {}).get("host", [])
    fenced = (at or {}).get("out", [])
    parts = [f"router {link.many('host', routers)}"] if routers else []
    if hosts:
        parts.append(f"host {link.many('host', hosts)}" if len(hosts) <= AT_HOSTS
                     else f"{len(hosts)} hosts")
    if fenced:
        parts.append(f"outbound {link.many('host', fenced)}" if len(fenced) <= AT_HOSTS
                     else f"outbound {len(fenced)} hosts")
    return "; ".join(parts) or "nowhere"


def flow_rows(site: Site, flows: list[Flow] | tuple[Flow, ...],
              link: Linker) -> list[dict[str, Any]]:
    """The flows as rows: the name, its ends (`Ref`s) and its note for the table to link;
    where it is enforced and its category's page linked from `link`'s page."""
    at = enforced_at(site)
    return [{"name": f.name, "source": f.source, "target": f.target,
             "action": f.action, "ports": ports_text(site, f), "order": f.order,
             "at": enforced_text(at.get(f.name), link),
             "category": link.page(f"{FLOWS}{slug(category(f))}.md", flow_title(category(f))),
             "derived": f.origin or "", "log": f.log, "description": f.description or "",
             "note": f.note} for f in flows]


def source_groups(site: Site) -> list[dict[str, Any]]:
    return [{"name": g.name, "segments": g.segments, "hosts": g.hosts, "groups": g.groups,
             "note": g.note} for g in sorted(site.groups.values(), key=lambda g: g.name)]


def unrendered(site: Site) -> list[Flow]:
    """Declared or derived flows that render nowhere: covered by another flow."""
    rendered = {f.name for f in rendered_flows(site)}
    return [f for f in all_flows(site) if f.name not in rendered]


def source_text(origin: str | None) -> str:
    """Where a rule comes from: a declared flow, or an implicit one of a kind."""
    return f"implicit {origin}" if origin else "explicit"


def _state_text(i: Any, link: Linker) -> str:
    if i.state == APPLIED:
        return f"applied, blocked by {link('flow', i.blocked)} in whole" if i.blocked \
            else "applied"
    if i.state == COVERED:
        return f"covered by {link('flow', i.by)}"
    if i.state == OFF:
        return "off (implicit_off)"
    return f"not applied ({i.mode})"


def _admits_internet(site: Site, flow: Flow) -> bool:
    return any(s.network.prefixlen == 0 for s in ref_sources(site, flow.source))


def implicit_rows(site: Site, link: Linker) -> dict[str, list[dict[str, Any]]]:
    """Every implicit flow with its kind, what it follows from, its kind's mode and state;
    apart, the ones whose source is every address."""
    rows = [{"name": i.flow.name, "kind": i.flow.origin, "source": i.flow.source,
             "target": i.flow.target, "ports": ports_text(site, i.flow),
             "statement": i.flow.description or "", "mode": i.mode,
             "state": _state_text(i, link),
             "internet": _admits_internet(site, i.flow)} for i in implicit_flows(site)]
    def places(h: Any, change: str) -> str:
        """`host <name>`, `appliance <name>`, `the DNAT of <name>`: the host linked."""
        return ", ".join(re.sub(r"^(host |.*appliance |the DNAT of )([a-z0-9-]+)$",
                                lambda m: m.group(1) + link("host", m.group(2)), p)
                         for p in h.places(change)) or "-"
    held = [{"row": h.row, "held": ", ".join(f"{link('flow', n)} ({k})" for n, k in h.held),
             "less": places(h, NARROWS), "more": places(h, WIDENS)} for h in held_rows(site)]
    return {"rows": rows, "internet": [r for r in rows if r["internet"]], "held": held}


def tunnel_diagram(site: Site) -> str | None:
    """The WireGuard stars and the IKEv2 pools: each hub with its peers, each terminating
    appliance with the pools it hands out."""
    d = Diagram("LR")
    for host in sorted(site.hosts.values(), key=lambda h: h.name):
        for iface in host.interfaces or ():
            if iface.type == "wireguard" and iface.peers:
                hub = d.node("host", host.name, host.name, f"{iface.name} :{iface.listen_port}"
                             if iface.listen_port else iface.name)
                for peer in wireguard_peers(site, host.name, iface.name):
                    pid = d.node("host", peer.host, peer.host, peer.interface)
                    d.edge(hub, pid, "wireguard " + " ".join(peer.allowed), "link")
        if host.kind == "appliance":
            for seg in ipsec_segments(site, host.name):
                hid = d.node("host", host.name, host.name, host.kind)
                pool = d.node("segment", seg, seg, str(site.segments[seg].prefix))
                d.edge(hid, pool, "IKEv2 pool", "link")
    for estate in sorted(site.cloud.estates.values(), key=lambda e: e.name):
        eid = d.node("external", f"estate-{estate.name}", estate.name,
                     f"{estate.provider} estate", css="external")
        seg = d.node("segment", estate.tunnel, estate.tunnel, "node tunnel")
        d.edge(eid, seg, "nodes", "link")
        anchor = site.services.get(estate.anchor)
        for host in providers(site, estate.anchor) if anchor else ():
            d.edge(d.node("host", host, host, "anchor"), seg, "anchor", "link")
    for host in sorted(site.hosts.values(), key=lambda h: h.name):
        if host.cloud is not None:
            d.edge(d.node("external", f"cloud-{host.cloud.provider}", host.cloud.provider,
                          "cloud provider", css="external"),
                   d.node("host", host.name, host.name, host.kind),
                   " or ".join(f"{r.instance_type} {r.location}" for r in host.cloud.rows), "link")
    return d.render() if d.nodes else None


def storage_diagram(site: Site) -> str | None:
    """Shares from their server to the clients they admit and the classes that mount them."""
    if not site.storage.shares:
        return None
    d = Diagram("LR")
    for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
        svc = site.services[share.service]
        sid = d.node("share", share.name, share.name, f"{svc.type} {share.export}")
        for host in providers(site, share.service):
            d.edge(d.node("host", host, host, "server"), sid, share.dataset or "", "link")
        d.edge(sid, _flow_node(d, site, share.clients), "admits", "allow")
        for cls in share.classes:
            d.edge(sid, d.node("group", f"class-{cls}", cls, "class"),
                   f"mounts {share.mount_path}" if share.mount_path else "mounts", "allow")
    return d.render()


def storage_rows(site: Site, link: Linker) -> dict[str, list[dict[str, Any]]]:
    st = site.storage
    return {
        "pools": [{"name": p.name, "host": p.host, "vdev": (p.layout or {}).get("vdev", ""),
                   "key": p.key, "snapshots": p.snapshots or ""}
                  for p in sorted(st.pools.values(), key=lambda p: p.name)],
        "datasets": [{"name": ds.name, "quota": ds.quota or "", "backup": ds.backup,
                      "snapshots": ds.snapshots or "",
                      "mounts": ", ".join(f"{link('host', m.host)}:{m.path}"
                                          for m in ds.mounts)}
                     for ds in sorted(st.datasets.values(), key=lambda d: d.name)],
        "shares": [{"name": s.name, "service": s.service, "export": s.export,
                    "clients": s.clients, "sec": s.sec or "",
                    "mount": s.mount_path or "", "classes": ", ".join(s.classes),
                    "hosts": share_clients(site, s)}
                   for s in sorted(st.shares.values(), key=lambda s: s.name)],
        "backups": [{"name": b.name, "host": b.host, "source": backup_from(b, link),
                     "target": backup_to(b), "schedule": b.schedule}
                    for b in sorted(site.backups.entries.values(), key=lambda b: b.name)],
    }


def backup_from(entry: Any, link: Linker | None = None) -> str:
    """What a backup entry saves, in words: ZFS datasets, a service, or paths."""
    kind, value = entry.source
    if kind == "service":
        return f"service {link('service', value) if link else value}"
    return f"{'ZFS datasets' if kind == 'zfs' else 'paths'} {', '.join(value)}"


def backup_to(entry: Any) -> str:
    kind, value = entry.target
    return f"restic repository {value}" if kind == "restic" else f"pool class {value}"


# --- hosts ---------------------------------------------------------------------------------

def _sources_host(site: Site, ref: Ref, host: str) -> bool:
    if ref.kind in ("host", "address"):
        return ref.name.partition("/")[0] == host
    if ref.kind == "group" and ref.name in site.groups:
        group = site.groups[ref.name]
        return host in group.hosts or any(
            _sources_host(site, Ref("group", g), host) for g in group.groups)
    return False


CHASSIS_UNITS = {"memory": " MiB", "swap": " MiB", "disk": " GiB"}


def chassis_text(chassis: dict[str, Any]) -> str:
    """A placement's sizes with their units (`model/README.md`: memory and swap MiB, disk GiB),
    the start order as words."""
    parts = []
    for key, value in sorted(chassis.items()):
        if value is None:
            continue
        if key == "startup" and isinstance(value, dict):
            delays = [f"{k} {v} s" for k, v in value.items() if k != "order" and v is not None]
            parts.append(", ".join([f"start order {value.get('order')}", *delays]))
        elif key == "vcpus":
            parts.append(f"{value} vcpu" if value == 1 else f"{value} vcpus")
        else:
            parts.append(f"{key} {value}{CHASSIS_UNITS.get(key, '')}")
    return ", ".join(parts)


def host_commands(site: Site, name: str, link: Linker) -> list[str]:
    """How an administrator reaches the host with the product's commands, or why no converge
    does; `<site-dir>` is the site directory (the operations page states the form), a part's
    host goes by the part's path."""
    h = site.hosts[name]
    where = "<site-dir>" if site.part is None else f"<site-dir>/{site.part.name}"
    ssh = f"`fundament ssh --site {where} {name}`"
    if h.parked:
        return ["parked: kept in the model, never converged or logged in to by the product"]
    if h.planned:
        return ["planned: not installed yet, so no run and no session reaches it; remove "
                "`planned` from its host file to install it"]
    if h.travelling:
        return [f"a travelling machine of site {site.part.site}: not converged here; its site "
                "converges it"]
    if h.kind == "appliance":
        return ["not converged: its policy comes from its own play, which "
                f"{link.handbook('operations.md', 'operations')} names"]
    if converged(site, name):
        return [f"`fundament converge --site {where} --limit {name}`", ssh]
    if h.login is not None:
        return ["not converged here: a play reaches it as its own user", ssh]
    return ["not converged here: a device, or a host without the `managed` class"]


def hand_keyed(site: Site) -> list[str]:
    """The converged hosts without the directory client: who is root there no page knows."""
    return [h for h in sorted(site.hosts)
            if converged(site, h) and without_directory_client(site, h)]


def ldap_client_text(site: Site, name: str) -> str:
    """Which client certificate the host presents to the hosted directory: the named client
    it shares, or its own; empty where the host reads no hosted directory."""
    if not (converged(site, name) and hosted_client(site, name)):
        return ""
    shared = shared_client(site, name)
    if shared is None:
        return f"its own, `host/{name}/ldap-client`"
    return (f"the shared client `{shared}`, `{shared_client_ref(shared)}`: one certificate for "
            "every host on it, so one that leaks it exposes the directory read for all of them")


def host_logins(site: Site, name: str) -> list[str]:
    """The identity groups whose members log in on the host: those the access entries admit
    on its classes; none on a host no converge sets up."""
    h = site.hosts[name]
    if not h.reached or h.travelling or not converged(site, name):
        return []
    return sorted(admitted(site, name))


def host_serves(site: Site, name: str, link: Linker) -> dict[str, list[dict[str, Any]]]:
    """The exports the host serves (shares of its services) and the datasets on its pools,
    each with how it is kept; both are listed on the storage page."""
    exports = [{"share": s.name, "protocol": site.services[s.service].type, "export": s.export,
                "admits": link.ref(s.clients), "mount": s.mount_path or "",
                "kept": kept(site, s.dataset)}
               for s in sorted(site.storage.shares.values(), key=lambda s: s.name)
               if s.service in site.services and name in providers(site, s.service)]
    datasets = [{"name": d.name, "quota": d.quota or "", "kept": kept(site, d.name)}
                for d in datasets_on(site, name)]
    return {"exports": exports, "datasets": datasets}


SMART_ROLE = "fundament.observability.smart_exporter"


def _smart_row(site: Site, name: str) -> str:
    """Which of the two things a SMART warning needs is missing; empty where smartd is off."""
    if smart_alerted(site, name):
        return ""
    return "no_receiver" if smart_scraped(site, name) else "unscraped"


def host_page(site: Site, name: str, link: Linker) -> dict[str, Any]:
    h = site.hosts[name]
    hw = site.catalogue.hardware.get(h.hardware or "")
    roles = role_list(site, name)
    mounts = {m.share: m for cls in sorted(classes_of(site, name))
              if cls in site.catalogue.classes for m in shares_for_class(site, cls)}
    inbound = sorted({r.flow for r in flows_to(site, name)}) if roles else []
    outbound = sorted({f.name for f in rendered_flows(site) if _sources_host(site, f.source,
                                                                              name)})
    placement = None
    if h.placement is not None:
        p = h.placement
        placement = {"parent": p.parent, "vmid": p.vmid, "storage": p.storage or "",
                     "image": p.image or "",
                     "chassis": chassis_text(p.chassis)}
    return {
        "name": name, "note": h.note, "kind": h.kind, "classes": sorted(h.classes),
        "implied": sorted(classes_of(site, name) - set(h.classes)), "os": h.os or "",
        "os_defaulted": h.os_defaulted,
        "parked": h.parked, "planned": h.planned, "disposable": h.disposable,
        "travelling": site.part.site if h.travelling else None,
        "twin": site.part.site if h.twin else None,
        "hardware": {"name": h.hardware, "manufacturer": hw.manufacturer, "model": hw.model,
                     "cpu": hw.cpu or "", "memory": hw.memory, "cores": hw.cores}
        if hw else None,
        "placement": placement,
        "cloud": {"provider": h.cloud.provider,
                  "rows": [{"type": r.instance_type, "location": r.location}
                           for r in h.cloud.rows]} if h.cloud else None,
        "roaming": {"kinds": [k for k in ("wired", "wireless") if getattr(h.roaming_uplink, k)],
                    "away": h.roaming_uplink.away} if h.roaming_uplink else None,
        "guests": [g.name for g in containers(site, name)],
        "interfaces": [{"name": i.name, "type": i.type, "mac": i.mac or "", "key": i.key or "",
                        "parent": i.parent or i.bridge or ", ".join(i.members),
                        "description": i.description or ""} for i in h.interfaces or ()],
        "addresses": [{"segment": a.segment, "interface": a.interface or "",
                       "address": a.cidr, "address6": a.cidr6 or "", "mac": a.mac or "",
                       "label": a.label, "retired": a.retired}
                      for a in addresses(site, name)]
        + [{"segment": "", "interface": iface, "address": _SOURCE_TEXT[how], "address6": "",
            "mac": "", "label": "", "retired": False}
           for iface, how in address_source(site, name).items()],
        "names": [{"fqdn": n.fqdn, "address": n.address, "public": n.public,
                   "retired": n.retired} for n in names(site, name)],
        "roles": [{"role": r.role, "phase": r.phase} for r in roles],
        "converged": converged(site, name) and h.reached,
        "services": services_on(site, name),
        "flows_in": inbound, "flows_out": outbound,
        "mounts": [{"share": m.share, "server": m.server, "export": m.export, "path": m.path,
                    "sec": m.sec} for m in sorted(mounts.values(), key=lambda m: m.path)],
        "backups": [{"name": b.name, "source": backup_from(b, link), "target": backup_to(b),
                     "schedule": b.schedule} for b in backups_on(site, name)],
        "firewall": name in (pages := firewall_hosts(site))[0] or name in pages[1],
        "fenced": host_outbound(site, name) == FENCED,
        "unenforced": firewall_state(site, name),
        "vulnerabilities": [{"scanner": s, "file": f} for s, f in findings_files(site, name)],
        "smart": _smart_row(site, name) if any(r.role == SMART_ROLE for r in roles) else "",
        "logins": host_logins(site, name), "commands": host_commands(site, name, link),
        "hand_keyed": name in hand_keyed(site),
        "ldap_client": ldap_client_text(site, name),
        "serves": host_serves(site, name, link),
    }


def host_rows(site: Site) -> list[dict[str, Any]]:
    out = []
    for name in sorted(site.hosts):
        h = site.hosts[name]
        out.append({"name": name, "kind": h.kind, "classes": sorted(h.classes),
                    "parent": h.placement.parent if h.placement else "",
                    "addresses": ", ".join(a.address for a in addresses(site, name)
                                           if not a.retired),
                    "parked": h.parked, "planned": h.planned})
    return out


# --- firewalls -----------------------------------------------------------------------------

def appliance_plan(site: Site, host: str, link: Linker) -> dict[str, Any]:
    """The appliance's items as its converge binding derives them: rules in sequence, the
    aliases they name, outbound and forward NAT; each rule's flow and each interface's
    segment linked from `link`'s page."""
    try:
        bound = bind_opnsense_converge(site, host)
    except ModelError as exc:
        return {"refusal": "; ".join(exc.problems)}
    items = bound["opnsense_converge_items"]
    if isinstance(items, Refusal):
        return {"refusal": items.why}
    keys = {k: f"{k} ({link('segment', s)})" for s, k in attached_segments(site, host).items()}
    origins = {f.name: f.origin for f in all_flows(site)}

    def readable(fields: dict[str, Any]) -> dict[str, Any]:
        out = dict(fields, interface=",".join(keys.get(k, k) for k in
                                              fields.get("interface", "").split(",")))
        # An item's description is "<tag> <flow> ...": the rule's flow names its source.
        words = fields.get("description", "").split()
        if len(words) > 1 and words[1] in origins:
            out["source"] = source_text(origins[words[1]])
            out["flow"] = words[1]
        for net, negated in (("source_net", "source_not"),
                             ("destination_net", "destination_not")):
            if out.get(negated) == "1":
                out[net] = f"not {out[net]}"
        out["log"] = "log" if out.get("log") == "1" else ""
        return out

    return {"refusal": None, "rules": [readable(i["fields"]) for i in items.get("rule", [])],
            "aliases": sorted(({"name": a["fields"]["name"], "type": a["fields"]["type"],
                                "content": ", ".join(a["fields"]["content"])}
                               for a in items.get("alias", [])), key=lambda a: a["name"]),
            "outbound": [readable(i["fields"]) for i in items.get("outbound", [])],
            "forward": [readable(i["fields"]) for i in items.get("forward", [])],
            "areas": sorted(k for k in items)}


def host_rules(site: Site, host: str) -> dict[str, Any]:
    """The host's inbound rule set as every host firewall renders it, and the NAT it does."""
    rules = [{"flow": r.flow, "action": r.action, "family": r.family, "proto": r.proto,
              "ports": str(r.ports) if r.ports else "", "interface": r.interface or "",
              "sources": ", ".join(r.sources), "destinations": ", ".join(r.destinations),
              "order": r.order, "source": source_text(r.origin)}
             for r in arriving_rules(site, host)]
    nats = [{"kind": n.kind, "segment": n.segment,
             "match": n.source if n.kind == "masquerade" else f"{n.address} {n.proto}/{n.port}",
             "to": n.out_interface or "" if n.kind == "masquerade"
             else f"{n.to_address}:{n.to_port}"
             + (f" as {n.translated}" if n.translated else "")} for n in nat(site, host)]
    return {"rules": rules, "nat": nats, "outbound": _outbound_rules(site, host)}


def _outbound_rules(site: Site, host: str) -> dict[str, Any] | None:
    """A fenced host's outbound set and why it is not enforced; None for an unfenced host."""
    if host_outbound(site, host) != FENCED:
        return None
    if egress_role(site, host) is None:
        state = "no role writes this host's outbound fence; `policy.lock` leaves these rules out"
    else:
        state = ("the node's firewall is short of the datacenter level, so the guest's file is "
                 "not live; `policy.lock` holds these rules and an `out` `firewall off` line"
                 if egress_off(site, host) is not None else "")
    return {"state": state, "rules": [
        {"flow": r.flow, "action": r.action, "family": r.family, "proto": r.proto,
         "ports": str(r.ports) if r.ports else "", "sources": ", ".join(r.sources),
         "destinations": "internet" if r.exclude else ", ".join(r.destinations),
         "order": r.order, "source": source_text(r.origin)} for r in flows_from(site, host)]}


def firewall_hosts(site: Site) -> tuple[list[str], list[str]]:
    """(appliances the converge configures, converged hosts with a host rule set)."""
    appliances, hosts = [], []
    for name in sorted(site.hosts):
        roles = {r.role for r in role_list(site, name)}
        if APPLIANCE_ROLE in roles:
            appliances.append(name)
        elif roles and any(AT_HOST in f.at for f in rendered_flows(site)) \
                and site.hosts[name].kind not in ("appliance", "device"):
            hosts.append(name)
    return appliances, hosts


def firewall_state(site: Site, host: str) -> str:
    """Why the host's rule set is not enforced; empty where a role writes it and it is on."""
    if site.hosts[host].kind in ("appliance", "device"):
        return ""
    if firewall_role(site, host) is None:
        return "no role writes this host's firewall"
    return "the firewall is off" if firewall_off(site, host) is not None else ""


# --- services and people -------------------------------------------------------------------

def _auth_text(site: Site, service: str, auth: tuple[str, Any], link: Linker) -> str:
    kind, value = auth
    if kind == "none":
        return "none"
    if kind == "oidc":
        value = gate_groups(site, service, value)
        return "oidc" + (f" ({', '.join(value)})" if value else "")
    if kind == "network":
        return "network " + ", ".join((*(link("segment", s) for s in value.segments),
                                       *value.foreign))
    return kind


def _endpoint_text(e: Any, link: Linker) -> str:
    return f"{e.name} {e.proto}" + (f"/{e.ports}" if e.ports else "") \
        + (f" on {','.join(link('segment', s) for s in e.segments)}" if e.segments else "")


def service_rows(site: Site, link: Linker) -> list[dict[str, Any]]:
    published: dict[str, list[dict[str, str]]] = defaultdict(list)
    for proxy in sorted(site.services):
        if is_proxy(site, site.services[proxy]):
            for p in publications(site, proxy):
                published[p.service].append({"names": ", ".join(p.names),
                                             "via": link("service", proxy),
                                             "auth": _auth_text(site, p.service, p.auth, link)})
    out = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        for pub in svc.publish:
            if pub.via == "self":
                published[svc.name].append({
                    "names": ", ".join(f"{n}.{site.info.base_domain}" for n in pub.names),
                    "via": "self", "auth": _auth_text(site, svc.name, pub.auth, link)})
        out.append({"name": svc.name, "type": svc.type, "note": svc.note,
                    "providers": providers(site, svc.name),
                    "endpoints": ", ".join(_endpoint_text(e, link) for e in svc.endpoints),
                    "tls": svc.tls, "publications": published.get(svc.name, [])})
    return out


def person_accounts(site: Site, link: Linker) -> str:
    """The services whose type gives every enabled person an account (an SMB passdb), each
    with how that account signs in: the generator of its per-person slot, a password."""
    cat = site.catalogue
    out = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        stype = cat.service_types.get(svc.type)
        if stype is None or not stype.persons or not providers(site, svc.name):
            continue
        how = sorted({cs.slot.generator for cs in stype.secrets
                      if cs.ns == "person" and cs.slot.generator})
        out.append(f"{link('service', svc.name)} ({', '.join([svc.type, *how])})")
    return ", ".join(out)


def effect_text(effect: Any) -> str:
    if effect.kind == "limits":
        return "limits " + ", ".join(f"{k} {v}" for k, v in effect.value.stated().items())
    return f"{effect.kind} {effect.value}"


def _named_groups(value: Any, groups: Any) -> list[str]:
    values = [value] if isinstance(value, str) else value if isinstance(value, list | tuple) \
        else []
    return [v for v in values if isinstance(v, str) and v in groups]


def group_uses(site: Site, link: Linker) -> dict[str, list[str]]:
    """Per identity group what names it: the access entries, sudo grants, VPN segments, portals,
    published names, service params (those the type states as rights, and any `*group` param),
    entitlements, certificate profiles, person profiles, accounts."""
    groups = site.identity.groups
    out: dict[str, list[str]] = defaultdict(list)
    classes: dict[str, list[str]] = defaultdict(list)
    for cls, admitted_groups in site.identity.access.items():
        for g in admitted_groups:
            if cls == "all":
                out[g].append("may log in on every host")
            else:
                classes[g].append(link("class", cls, f"`{cls}`"))
    for g, listed in classes.items():
        out[g].append(f"may log in on {'class' if len(listed) == 1 else 'classes'} "
                      + ", ".join(listed))
    sudo: dict[str, list[str]] = defaultdict(list)
    for grant in active_grants(site).values():
        if grant.group:
            sudo[grant.group].append(f"`{grant.name}`")
    for g, listed in sudo.items():
        out[g].append(f"sudo {'grant' if len(listed) == 1 else 'grants'} " + ", ".join(listed))
    for seg in site.segments.values():
        if seg.members:
            out[seg.members].append(f"VPN segment {link('segment', seg.name)}")
        for g in ((seg.portal or {}).get("sso") or {}).get("groups") or ():
            out[g].append(f"captive portal {link('segment', seg.name)}")
    for svc in site.services.values():
        for pub in svc.publish:
            kind, value = pub.auth
            if kind == "oidc":
                for g in gate_groups(site, svc.name, value):
                    out[g].append(f"sign-in to {link('service', svc.name)}'s published name")
        stype = site.catalogue.service_types.get(svc.type)
        rights = set(stype.user_rights) if stype is not None else set()
        for param, value in svc.params.items():
            if param in rights or param.endswith(("group", "groups")):
                for g in _named_groups(value, groups):
                    out[g].append(f"service {link('service', svc.name)}, input `{param}`")
    for ent in entitlements(site).values():
        out[ent.group].append(f"entitlement `{ent.name}`")
    for role, held in role_holds(site).items():
        for g in held:
            out[g].append(f"held by role {link('identity', role)}")
    realm = site.identity.realm
    for name, profile in (realm.cert_profiles if realm else {}).items():
        if profile.get("requires_group"):
            out[profile["requires_group"]].append(f"certificate profile `{name}`")
    for profile in site.people.profiles.values():
        for g in profile.groups:
            out[g].append(f"person profile `{profile.name}`")
    for acct in site.identity.accounts.values():
        for g in (*acct.groups, acct.known_by, acct.pubkeys_from_group):
            if g:
                out[g].append(f"account `{acct.name}`")
    return {g: list(dict.fromkeys(uses)) for g, uses in out.items() if g in groups}


def group_kind(site: Site, group: str) -> str:
    """What the group is: the one standing for an entitlement, or a group of that tier the
    site names itself."""
    for ent in entitlements(site).values():
        if ent.group == group:
            return f"{'site' if ent.origin is None else 'product'} entitlement {ent.name}"
    return "named by the site" if site.identity.groups[group].tier == "entitlement" else ""


def entitlement_rows(site: Site, link: Linker) -> list[dict[str, Any]]:
    return [{"name": e.name, "origin": "site" if e.origin is None else "product",
             "group": e.group, "brings": "; ".join(map(effect_text, e.brings)),
             "text": e.user_text or e.description,
             "roles": ", ".join(link("identity", r) for r in holding_roles(site, e.group or "")),
             "hosts": ", ".join(link("host", h) for h in entitlement_hosts(site, e))}
            for e in entitlements(site).values()]


def people(site: Site, link: Linker) -> dict[str, Any]:
    ident = site.identity
    hosted = hosted_ldap(site)
    uses = group_uses(site, link)
    accounts = person_accounts(site, link)
    root_where: dict[str, list[str]] = {}
    for name in sorted(site.hosts):
        if not role_list(site, name):
            continue
        holders = [f"{g.group or g.account} ({g.name})" for g in grants_on(site, name)
                   if g.runas in ("root", "ALL", "any")]
        if holders:
            root_where[name] = sorted(set(holders))
    return {
        "groups": [{"name": g.name, "tier": g.tier, "kind": group_kind(site, g.name),
                    "gid": g.gid or "", "watch": g.watch, "description": g.description,
                    "uses": "; ".join(uses.get(g.name, ()))}
                   for g in sorted(ident.groups.values(), key=lambda g: g.name)],
        "entitlements": entitlement_rows(site, link),
        "holds": [{"role": role,
                   "held": ", ".join(link("identity", g) for g in held),
                   "profiles": ", ".join(f"`{p.name}`" for p in site.people.profiles.values()
                                         if role in p.groups)}
                  for role, held in sorted(role_holds(site).items())],
        "derived": backend(site) == "local",
        "access": [{"where": k, "groups": v} for k, v in sorted(ident.access.items())],
        "hand_keyed": hand_keyed(site),
        "grants": [{"name": g.name, "runas": g.runas,
                    "who": link("identity", g.group) if g.group else g.account or "",
                    "commands": ", ".join(g.commands),
                    "hosts": ", ".join(g.hosts) if g.hosts is not None else "every host",
                    "origin": g.origin or "site"}
                   for g in sorted(active_grants(site).values(), key=lambda g: g.name)],
        "root": [p.login for p in persons(site) if p.root],
        "root_where": root_where,
        "accounts": accounts,
        "persons": [{"login": p.login, "display": p.display, "groups": p.groups or (),
                     "login_method": p.login_method,
                     "address": primary_mail(site, p.login) if hosted else None,
                     "accounts": accounts, "note": p.note} for p in persons(site)],
        "addressed": hosted is not None,
    }

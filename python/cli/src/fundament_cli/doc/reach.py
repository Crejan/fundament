"""How an administrator gets in, from the model alone: where the controller sits and what its
rules admit it to, the VPNs and what their pools reach, the entries from outside, the
appliance's console, and plainly what the model does not show.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from fundament_model import (
    ModelError,
    connection,
    names,
    providers,
    rendered_flows,
    services_on,
)
from fundament_model.derived import COMMAND_ORIGIN
from fundament_model.destinations import forward_prefixes
from fundament_model.entities import Endpoint, Forward, Ref, Site
from fundament_model.inventory import unreachable_targets
from fundament_model.masquerade import forward_arrivals, forwarded_as
from fundament_model.opnsense import public_names
from fundament_model.people import converged, vpn_identities
from fundament_model.query import endpoint_segments
from fundament_model.resolve import host_addresses, router, site_addresses
from fundament_model.servers import verdict
from fundament_model.sources import Source, ref_sources

from .links import Linker
from .places import shorten

UNREACHABLE = "model/findings.md#finding-unreachable-host"
# The ports a client dials per tunnel type of the terminating interface; WireGuard's is the
# interface's `listen_port`.
VPN_PORTS = {"ipsec": "udp/500, udp/4500"}


def forward_sources(fwd: Forward) -> tuple[Ref, ...]:
    """Who may come through a forward."""
    return fwd.sources


def _arrives_as(site: Site, service: str, fwd: Forward, ep: Endpoint | None) -> Any:
    """The address a forwarded connection reaches the provider with where the forwarding host
    translates it (`masquerade.forwarded_as`); None where the source is kept."""
    hosts = providers(site, service)
    if ep is None or not hosts:
        return None
    addrs = site_addresses(site)
    provider = hosts[0]
    segs = [fwd.segment] if provider == fwd.via else endpoint_segments(addrs, ep, provider)
    target = next((a.address for a in host_addresses(addrs, provider) if a.segment in segs),
                  None)
    return forwarded_as(site, fwd.via, target) if target else None


def _translated_on_the_way(site: Site, fwd: Forward) -> list[tuple[Ref, list[Any]]]:
    """Each entry of the forward's `from` that a NAT on the way to the forwarding host
    translates, with what it arrives there as beside its own prefixes
    (`masquerade.forward_arrivals`, what the DNAT rows take)."""
    out = []
    for ref, nets in forward_arrivals(site, fwd):
        own = set(forward_prefixes(site, (ref,)))
        if extra := [n for n in nets if n not in own]:
            out.append((ref, extra))
    return out


def _address(net: Any) -> str:
    return str(net.network_address) if net.num_addresses == 1 else str(net)


def ref_text(site: Site, ref: Ref, link: Linker) -> str:
    if ref.kind == "group" and ref.name in site.groups:
        g = site.groups[ref.name]
        parts = [*(f"segment {link('segment', s)}" for s in g.segments),
                 *(f"host {link('host', h)}" for h in g.hosts),
                 *(f"group {link('group', m)}" for m in g.groups)]
        name = link("group", ref.name)
        return f"source group {name} ({', '.join(parts)})" if parts else \
            f"source group {name}"
    if ref.kind == "group":
        return "anyone" if ref.name == "any" else f"source group {ref.name}"
    return link.ref(ref)


def _targets(site: Site) -> list[str]:
    return [h for h in sorted(site.hosts) if not site.hosts[h].parked
            and site.hosts[h].kind != "device"
            and (converged(site, h) or site.hosts[h].login is not None)]


def connections(site: Site, link: Linker) -> list[dict[str, Any]]:
    """The converge's way to each host it runs against, grouped by how."""
    refused = unreachable_targets(site)
    groups: dict[str, list[str]] = defaultdict(list)
    for host in _targets(site):
        if host in refused:
            groups["refused"].append(host)
            continue
        try:
            conn = connection(site, host)
        except ModelError:
            groups["refused"].append(host)
            continue
        if conn.method == "pct":
            how = f"`pct` on node {link('host', conn.via)}"
        elif conn.via is not None:
            how = f"ssh through {link('host', conn.via)}"
        else:
            how = "ssh, directly"
        groups[how].append(host)
    order = sorted(groups, key=lambda k: (k == "refused", k != "ssh, directly", k))
    return [{"how": "refused, see the finding" if k == "refused" else k,
             "hosts": shorten([link("host", h) for h in groups[k]], 12),
             "count": len(groups[k])} for k in order]


def admitted(site: Site, sources: list[Source], link: Linker) -> list[dict[str, Any]]:
    """What the rules admit from every one of these sources, per host and endpoint, grouped
    by the hosts' classes and the ports: the summary, not the rule set. IPv4, and as the
    controller's connection judges: a forced-command account's caller flow opens no session."""
    addrs = site_addresses(site)
    sources = [s for s in sources if s.segment is not None]
    flows = tuple(f for f in rendered_flows(site) if f.origin != COMMAND_ORIGIN)
    by_host: dict[str, set[str]] = {}
    for host in sorted(site.hosts):
        if site.hosts[host].parked:
            continue
        own = host_addresses(addrs, host)
        ports: set[str] = set()
        for name in services_on(site, host):
            for ep in site.services[name].endpoints:
                if ep.ports is None:
                    continue
                segs = endpoint_segments(addrs, ep, host)
                for rec in own:
                    if rec.segment not in segs:
                        continue
                    mine = [s for s in sources if s.network.version == 4]
                    if mine and all(verdict(site, s.network, s.segment, host, rec.address,
                                            rec.segment, ep.proto, ep.ports.first,
                                            flows) is None
                                    for s in mine):
                        ports.add(f"{ep.proto}/{ep.ports}")
                        break
        if ports:
            by_host[host] = ports
    groups: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    for host, ports in by_host.items():
        classes = ", ".join(sorted(site.hosts[host].classes)) or site.hosts[host].kind
        groups[(classes, tuple(sorted(ports, key=_port_key)))].append(host)
    return [{"classes": c, "hosts": shorten([link("host", h) for h in hosts]),
             "ports": ", ".join(p)} for (c, p), hosts in sorted(groups.items())]


def _port_key(text: str) -> tuple[int, str]:
    proto, _, port = text.partition("/")
    first = port.split("-")[0]
    return (int(first) if first.isdigit() else 0, proto)


def _addresses_on(site: Site, host: str, segment: str) -> list[str]:
    return [a.address for a in host_addresses(site_addresses(site), host)
            if a.segment == segment]


def _public_addresses(site: Site, host: str) -> list[str]:
    return [a.address for a in host_addresses(site_addresses(site), host)
            if site.segments[a.segment].role == "public"]


def _entry_at(site: Site, host: str, segment: str, link: Linker) -> str:
    """Where a client enters: on a public segment the host's public names, else its address
    on the segment."""
    public = public_names(site, host) if site.segments[segment].role == "public" else []
    return shorten(public, 3) if public else \
        ", ".join(_addresses_on(site, host, segment)) \
        or f"{link('host', host)} on {link('segment', segment)}"


def _vpn_port(kind: str, listen_port: int | None) -> str:
    if kind == "wireguard":
        return f"udp/{listen_port}" if listen_port else "udp, port not stated"
    return VPN_PORTS.get(kind, "")


def vpns(site: Site, link: Linker) -> list[dict[str, Any]]:
    """Every vpn segment: the host that terminates it and how, the name and port a client
    dials (its public names, else its public addresses), who may connect (the identity group,
    or a WireGuard interface's peers), what its clients may reach. The controller's own
    segment is marked, its reach being the controller's."""
    addrs = site_addresses(site)
    out = []
    for seg in sorted((s for s in site.segments.values() if s.role == "vpn"),
                      key=lambda s: s.name):
        rec = router(site, addrs, seg.name)
        row: dict[str, Any] = {"segment": seg.name, "members": seg.members or "",
                               "persons": "", "gateway": "", "tunnel": "", "dial": "",
                               "named": False, "port": "", "peers": "",
                               "controller": site.info.controller == Ref("segment", seg.name)}
        if rec is not None:
            iface = next((i for i in site.hosts[rec.owner].interfaces or ()
                          if i.name == rec.interface), None)
            kind = iface.type if iface is not None else ""
            named = public_names(site, rec.owner)
            row |= {"gateway": rec.owner, "tunnel": kind or "not stated", "named": bool(named),
                    "dial": shorten(named or _public_addresses(site, rec.owner), 3),
                    "port": _vpn_port(kind, iface.listen_port if iface else None),
                    "peers": shorten([link("host", h) for h in sorted({p.host
                                                                       for p in iface.peers})])
                    if iface is not None and iface.peers else ""}
        if seg.members is not None:
            group, persons = vpn_identities(site, seg.name)
            row["persons"] = shorten([link("person", p) for p in persons], 8) \
                if persons is not None \
                else f"the members of {group} in the directory"
        row["reach"] = [] if row["controller"] else \
            admitted(site, ref_sources(site, Ref("segment", seg.name)), link)
        out.append(row)
    return out


def meshes(site: Site, link: Linker) -> list[dict[str, Any]]:
    """Every mesh peer: its host, the mesh provider, the segments it routes for the mesh."""
    return [{"service": svc.name, "host": host, "provider": svc.params.get("provider") or "",
             "routes": link.many("segment", svc.params.get("routes") or ()),
             "exit": bool(svc.params.get("exit_node"))}
            for svc in sorted(site.services.values(), key=lambda s: s.name)
            if svc.type == "mesh-peer" for host in providers(site, svc.name)]


def entries(site: Site, link: Linker) -> list[dict[str, Any]]:
    """The services entered on another host's address (forwards) or on a public address of
    their own (exposures): what a client outside the service's segment dials; `on` the
    segment it is entered on."""
    addrs = site_addresses(site)
    out = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        eps = {e.name: e for e in svc.endpoints}
        for fwd in svc.forwards:
            ep = eps.get(fwd.endpoint)
            proto = ep.proto if ep is not None else ""
            via = link("host", fwd.via)
            who = ", ".join(ref_text(site, r, link) for r in forward_sources(fwd))
            who += "".join(f"; {link.ref(ref)} arrives at {via} translated, as "
                           f"{', '.join(_address(n) for n in nets)}"
                           for ref, nets in _translated_on_the_way(site, fwd))
            if (arrives := _arrives_as(site, svc.name, fwd, ep)) is not None:
                who += f"; arrives as {arrives.network_address}, {via} translates it"
            out.append({"service": svc.name, "endpoint": fwd.endpoint,
                        "port": f"{proto}/{fwd.port}",
                        "at": f"{via}: {_entry_at(site, fwd.via, fwd.segment, link)}",
                        "on": fwd.segment,
                        "segment": f"{link('segment', fwd.segment)} "
                                   f"({site.segments[fwd.segment].role})",
                        "who": who, "to": shorten([link("host", h)
                                                   for h in providers(site, svc.name)]),
                        "ssh": fwd.endpoint == "ssh"})
        if svc.exposure is not None:
            exp = svc.exposure
            rec = next((a for a in addrs if a.segment == exp.segment and a.index == exp.index),
                       None)
            out.append({"service": svc.name, "endpoint": ", ".join(eps),
                        "port": ", ".join(f"{e.proto}/{e.ports}" for e in svc.endpoints
                                          if e.ports is not None),
                        "at": f"{link('host', rec.owner)}: {rec.address}" if rec else "",
                        "on": exp.segment,
                        "segment": f"{link('segment', exp.segment)} "
                                   f"({site.segments[exp.segment].role})",
                        "who": "as the flows admit",
                        "to": shorten([link("host", h) for h in providers(site, svc.name)]),
                        "ssh": "ssh" in eps})
    return out


def consoles(site: Site, link: Linker) -> list[dict[str, Any]]:
    """Every `firewall-gui` service: its URL and the segments whose clients the rules admit."""
    addrs = site_addresses(site)
    out = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        if svc.type != "firewall-gui":
            continue
        ep = next((e for e in svc.endpoints if e.ports is not None), None)
        for host in providers(site, svc.name):
            segs = endpoint_segments(addrs, ep, host) if ep else []
            own = [a for a in host_addresses(addrs, host) if a.segment in segs]
            found = [n.fqdn for n in names(site, host) if n.suffix is None and not n.retired
                     and n.segment in segs]
            where = found[0] if found else (own[0].address if own else "")
            port = f":{ep.ports.first}" if ep and ep.ports.first != 443 else ""
            admitted_from = sorted({
                seg.name for seg in site.segments.values() for rec in own[:1]
                if ep and verdict(site, seg.prefix, seg.name, host, rec.address, rec.segment,
                                  ep.proto, ep.ports.first) is None})
            out.append({"host": host, "url": f"https://{where}{port}/" if where else "",
                        "from": link.many("segment", admitted_from) or "no segment"})
    return out


def gaps(site: Site, vpn: list[dict[str, Any]], mesh: list[dict[str, Any]],
         outside: list[dict[str, Any]], gui: list[dict[str, Any]],
         product: Callable[[str, str], str], link: Linker) -> list[str]:
    """What the model does not show, one plain line each."""
    out = []
    if site.info.controller is None:
        out.append("The model names no controller (`site.yml` `controller`): no converge "
                   "reaches any host.")
    out.append("One controller location is modelled, not a machine: which machine it is, "
               "where its state and the store key live, and a second administrator's "
               "controller are not in the model.")
    out += [f"No path from the controller to {finding.line} "
            f"({product(UNREACHABLE, 'the finding kind unreachable-host')})."
            for finding in unreachable_targets(site).values()]
    if not vpn and not mesh:
        out.append("No VPN is modelled: remote access to the site depends on something "
                   "outside the model.")
    if mesh:
        out.append("Who joins the mesh overlay, and with which address, is decided in the mesh "
                   "provider's own management, not in the model.")
    for v in vpn:
        pool, gateway = link("segment", v["segment"]), link("host", v["gateway"])
        if not v["gateway"]:
            out.append(f"VPN pool {pool}: no host holds its gateway address.")
        elif not v["dial"]:
            out.append(f"VPN pool {pool}: {gateway} has neither a public name nor "
                       "an address on a public segment; a client dials what the model does "
                       "not state.")
        elif not v["named"]:
            out.append(f"VPN pool {pool}: {gateway} has no public name; a client "
                       "dials its address.")
        if not v["members"] and not v["peers"]:
            out.append(f"VPN pool {pool} names no identity group and no peers: the "
                       "model does not say who may connect.")
        if not v["reach"] and not v["controller"]:
            out.append(f"VPN pool {pool}: no flow admits its clients to any service.")
    if not any(e["ssh"] for e in outside):
        out.append("No ssh entry from outside is modelled (no forward or exposure of an ssh "
                   "endpoint): from outside, an administrator comes in over a VPN or not at "
                   "all.")
    console_hosts = {c["host"] for c in gui}
    for host in sorted(h for h, v in site.hosts.items() if v.kind == "appliance"
                       and not v.parked and h not in console_hosts):
        out.append(f"The appliance {link('host', host)} has no management service in the model "
                   "(a `firewall-gui` service): where its console answers is not stated.")
    out += [f"No segment's clients reach the console of {link('host', c['host'])}." for c in gui
            if c["from"] == "no segment"]
    return out


def controller(site: Site, link: Linker) -> dict[str, Any] | None:
    ref = site.info.controller
    if ref is None:
        return None
    sources = ref_sources(site, ref)
    return {"where": ref_text(site, ref, link),
            "prefixes": ", ".join(str(s.network) for s in sources),
            "reach": admitted(site, sources, link)}


def reach(site: Site, product: Callable[[str, str], str], link: Linker) -> dict[str, Any]:
    """`product(page, text)`: a product page, linked where the tree carries it; `link` the
    site's entries from the page."""
    vpn, mesh = vpns(site, link), meshes(site, link)
    outside, gui = entries(site, link), consoles(site, link)
    return {"controller": controller(site, link), "connections": connections(site, link),
            "vpns": vpn, "meshes": mesh, "entries": outside, "consoles": gui,
            "gaps": gaps(site, vpn, mesh, outside, gui, product, link)}

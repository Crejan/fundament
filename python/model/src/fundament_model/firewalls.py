"""Which role writes a host's firewall, whether it is on, and what the load reports where the
rules the model renders are not enforced, or where a flow to a class opens a service port
wider than the service's own flows."""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from typing import Any

from .entities import Site
from .masquerade import host_rules
from .memo import per_site
from .profile_table import Param, level_values, role_list
from .query import expand_classes

UFW = "fundament.linux.ufw_base"
UFW_ENABLED = f"{UFW}.ufw_base_enabled"
# A host whose firewall its own role writes, and the roles that write a container's from its
# node.
HUB_WRITER = "fundament.cloud.cloud_hub_firewall"
HOST_WRITERS = (UFW, HUB_WRITER)
GUEST_WRITERS = ("fundament.virt.lxc_container", "fundament.virt.incus_container")
_NOT_HOSTS = ("appliance", "device")


@per_site
def firewall_role(site: Site, host: str) -> str | None:
    """The role that writes the host's inbound firewall: its own, or for a container the one
    its node runs; None where no role does."""
    h = site.hosts[host]
    if h.parked or h.kind in _NOT_HOSTS:
        return None
    roles = {r.role for r in role_list(site, host)}
    found = next((r for r in HOST_WRITERS if r in roles), None)
    if found is not None or h.kind != "container" or h.placement is None:
        return found
    node = {r.role for r in role_list(site, h.placement.parent)}
    return next((r for r in GUEST_WRITERS if r in node), None)


def firewall_off(site: Site, host: str) -> Param | None:
    """The level value that leaves the host's written firewall off, None where it is on."""
    if firewall_role(site, host) != UFW:
        return None
    found = level_values(site, host)[0].get(UFW_ENABLED)
    return found if found is not None and found.value is False else None


def _setter(site: Site, host: str, level: str) -> str:
    """Who sets the firewall off: the host, its hardware row, or the class whose value it is."""
    if level in ("host", "hardware", "cpu"):
        return f"host {host}" if level == "host" else f"the {level} row of {host}"
    cat = site.catalogue
    table = cat.site_class_params if level == "site-class" else cat.class_params
    cls = next(c for c in sorted(expand_classes(cat, site.hosts[host].classes))
               if UFW_ENABLED in table.get(c, {}))
    return f"class {cls}"


def firewall_findings(site: Site) -> list[str]:
    """One line per setter that leaves a written firewall off on hosts flows reach, and one per
    converged host flows reach that no role writes a firewall on (a hypervisor, whose
    firewall the product leaves to its cluster manager): the rules the model renders for
    them are not enforced."""
    off: dict[str, list[str]] = defaultdict(list)
    out = []
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.parked or h.kind in _NOT_HOSTS or not role_list(site, host) or not (
                rules := host_rules(site, host)):
            continue
        if firewall_role(site, host) is None:
            out.append(f"host {host}: no role writes its firewall; the {len(rules)} rules the "
                       "model renders for it are not enforced, and policy.lock leaves them out")
        elif (param := firewall_off(site, host)) is not None:
            off[_setter(site, host, param.level)].append(host)
    return [f"{who} sets the firewall off ({UFW_ENABLED} false): {len(hosts)} hosts "
            f"({', '.join(hosts)}), the rules the model renders for them are not enforced"
            for who, hosts in sorted(off.items())] + out


def _nets(values: Any) -> list[Any]:
    return [ipaddress.ip_network(v) for v in values]


def _within(net: Any, others: list[Any]) -> bool:
    return any(net.version == o.version and net.subnet_of(o) for o in others)


def class_port_surplus(site: Site) -> list[str]:
    """A declared allow to a class whose ports cover a service port of a host of the class
    admits there sources the service's own flows do not: one line per flow, service and port,
    with the hosts it holds on and the sources beyond."""
    classed ={f.name for f in site.flows if f.target.kind == "class" and f.action == "allow"}
    if not classed:
        return []
    found: dict[tuple[str, str, str], tuple[set[str], set[str], set[str]]] = {}
    for host in sorted(site.hosts):
        if firewall_role(site, host) is None:
            continue
        rules = host_rules(site, host)
        wide = [r for r in rules if r.flow in classed and r.action == "allow"]
        for svc in {r.service for r in rules if r.service and r.action == "allow"}:
            own = [r for r in rules if r.service == svc and r.action == "allow"]
            for port in {(r.proto, r.ports, r.family) for r in own if r.ports is not None}:
                proto, ports, family = port
                theirs = _nets(s for r in own if (r.proto, r.ports, r.family) == port
                               for s in r.sources)
                for r in wide:
                    if r.family != family or r.proto not in (proto, "any") or (
                            r.ports is not None and not (
                                r.ports.first <= ports.first and ports.last <= r.ports.last)):
                        continue
                    extra = [str(n) for n in _nets(r.sources) if not _within(n, theirs)]
                    if extra:
                        what = (f"{proto}/{ports.first}" if ports.first == ports.last
                                else f"{proto}/{ports.first}-{ports.last}")
                        hosts, beyond, held = found.setdefault(
                            (r.flow, svc, what), (set(), set(), set()))
                        hosts.add(host)
                        beyond.update(extra)
                        held.update(str(n) for n in theirs)
    return [f"flow {flow} admits {', '.join(sorted(beyond))} to service {svc} {what} on "
            f"{len(hosts)} hosts ({', '.join(sorted(hosts))}); the flows of {svc} admit "
            f"{', '.join(sorted(held)) or 'nothing'} there"
            for (flow, svc, what), (hosts, beyond, held) in sorted(found.items())]

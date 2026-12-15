"""Which role writes a host's firewall, whether it is on, and what the load reports where the
rules the model renders are not enforced, or where a flow to a class opens a service port
wider than the service's own flows."""

from __future__ import annotations

import ipaddress
import re
from collections import defaultdict
from typing import Any

from .derived import NODE_FIREWALL
from .entities import Site
from .masquerade import host_rules
from .memo import per_site
from .profile_table import Param, level_values, role_list
from .query import expand_classes, hypervisor

UFW = "fundament.linux.ufw_base"
UFW_ENABLED = f"{UFW}.ufw_base_enabled"
# A Proxmox node's: on only where the site switches the node level on and states the date of
# the recorded hand check beside it.
NODE_WRITER = NODE_FIREWALL
NODE_ENABLE = f"{NODE_WRITER}.proxmox_firewall_enable"
NODE_HAND_CHECK = f"{NODE_WRITER}.proxmox_firewall_hand_check"
NODE_ON = "node"
NODE_LEVELS_ON = ("datacenter", NODE_ON)
HAND_CHECK_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# A host whose firewall its own role writes, and the roles that write a container's from its
# node.
HUB_WRITER = "fundament.cloud.cloud_hub_firewall"
HOST_WRITERS = (UFW, HUB_WRITER, NODE_WRITER)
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


def _off(site: Site, host: str) -> tuple[str, Param] | None:
    """The option and level value that leave the host's written firewall off: ufw_base's
    switch false; a node's switch short of the node level, or no hand check date beside it."""
    role = firewall_role(site, host)
    values = level_values(site, host)[0]
    if role == UFW:
        found = values.get(UFW_ENABLED)
        return (UFW_ENABLED, found) if found is not None and found.value is False else None
    if role != NODE_WRITER:
        return None
    found = values.get(NODE_ENABLE)
    if found is not None and found.value != NODE_ON:
        return NODE_ENABLE, found
    date = values.get(NODE_HAND_CHECK)
    if date is not None and not HAND_CHECK_DATE.fullmatch(str(date.value)):
        return NODE_HAND_CHECK, date
    return None


def _undated_switch(site: Site, host: str) -> str | None:
    """The level a node's switch is on at where `proxmox_firewall_hand_check` states no date:
    the role refuses it at converge, whichever level."""
    if firewall_role(site, host) != NODE_WRITER:
        return None
    values = level_values(site, host)[0]
    level = values.get(NODE_ENABLE)
    date = values.get(NODE_HAND_CHECK)
    if level is None or level.value not in NODE_LEVELS_ON:
        return None
    return str(level.value) if date is None or not HAND_CHECK_DATE.fullmatch(
        str(date.value)) else None


def firewall_off(site: Site, host: str) -> Param | None:
    """The level value that leaves the host's written firewall off, None where it is on."""
    found = _off(site, host)
    return found[1] if found is not None else None


def _setter(site: Site, host: str, level: str, key: str) -> str:
    """Who sets the firewall off: the host, its hardware row, the class whose value it is, or
    the role's default."""
    if level in ("host", "hardware", "cpu"):
        return f"host {host}" if level == "host" else f"the {level} row of {host}"
    if level == "default":
        return f"the default of {key.rpartition('.')[0]}"
    cat = site.catalogue
    table = {"site-class": cat.site_class_params,
             "part-class": cat.part_class_params}.get(level, cat.class_params)
    cls = next(c for c in sorted(expand_classes(cat, site.hosts[host].classes))
               if key in table.get(c, {}))
    return f"class {cls}"


def firewall_findings(site: Site) -> list[str]:
    """One line per setter that leaves a written firewall off on hosts flows reach, one per
    node whose switch is on without the date of the recorded hand check, and one per
    converged host flows reach that no role writes a firewall on (an Incus host): the rules
    the model renders for them are not enforced."""
    off: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    out = []
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.parked or h.kind in _NOT_HOSTS or not role_list(site, host):
            continue
        if (level := _undated_switch(site, host)) is not None:
            out.append(f"{host}: {NODE_ENABLE} is {level} but {NODE_HAND_CHECK} holds no "
                       "date: the converge refuses it; record this node's read-only check of "
                       "doc/virt.md (localnet, firewall files, guest flags, pvecm, "
                       "pveversion), after the product-wide reading of its two open "
                       "points, and state its date")
            continue
        if not (rules := host_rules(site, host)):
            continue
        if firewall_role(site, host) is None:
            out.append(f"host {host}: no role writes its firewall; the {len(rules)} rules the "
                       "model renders for it are not enforced, and policy.lock leaves them out")
            continue
        found = _off(site, host)
        if found is None:
            continue
        key, param = found
        value = "false" if param.value is False else str(param.value)
        off[(_setter(site, host, param.level, key), key, value)].append(host)
    return [f"{who} sets the firewall off ({key} {value}): {len(hosts)} hosts "
            f"({', '.join(hosts)}), the rules the model renders for them are not enforced"
            for (who, key, value), hosts in sorted(off.items())] + out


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


def check_cloud_hypervisors(site: Site) -> list[str]:
    """What a rented VM that carries guests must be: the tunnel hub, whose firewall stands
    before Proxmox is installed, on the provider's network, with Proxmox's own firewall off.
    The host has no console; each of these turns into a host to delete and order again."""
    out = []
    for name in sorted(site.hosts):
        h = site.hosts[name]
        if h.kind != "cloud_vm" or h.parked or not hypervisor(site, name):
            continue
        roles = {r.role for r in role_list(site, name)}
        where = f"cloud_vm {name}"
        if HUB_WRITER not in roles:
            out.append(f"{where}: carries guests on Proxmox but runs no {HUB_WRITER}: a rented "
                       "host with no console takes the class cloud-hub, whose firewall stands "
                       "before Proxmox is installed")
        if h.network_managed:
            out.append(f"{where}: network_managed is the provider's to keep on a cloud VM; "
                       "the product writes no interfaces file there, and a wrong one is a host "
                       "to order again")
        level = level_values(site, name)[0].get(NODE_ENABLE)
        if level is not None and level.value != "none":
            out.append(f"{where}: {NODE_ENABLE} is {level.value}, but its firewall is "
                       f"{HUB_WRITER}'s (raw iptables, default drop last, a door that opens "
                       "when the tunnel is lost); Proxmox's own stays none")
    return out

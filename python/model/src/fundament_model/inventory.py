"""The inventory projection and the hub index: what the inventory plugin renders, as data.

`inventory(site)` is `inventory/projection.md` 3.2-3.5: every model host but devices as
an inventory host named like the model host, its variables plain values (a secret is a
lazy lookup expression, never a value), and computed groups `<axis>_<name>`. The plugin
is a thin wrapper that adds the site directory (`fundament_site_dir`) and the run's SSH
identity. `hubs_of(site, host)` names the hosts whose derived data includes a host, the
targets a one-host converge refreshes (decision 37).
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from .approvals import (
    approvals_serve_nobody,
    host_key_missing,
    key_exchange_release_findings,
    mac_backup_release_findings,
    tls_crl_release_findings,
)
from .backup_plan import offsite_findings
from .bindings import Lookup, Refusal
from .datasets import pools_on
from .derived import implicit_findings
from .domain import redundant_findings
from .entities import HOST_KINDS, MANAGED, Site, public_file, site_option
from .entitlements import entitlement_findings
from .errors import ModelError
from .firewalls import class_port_surplus, firewall_findings
from .guests import CONTAINER_MANAGERS, connection, operator_run
from .holds import unheld_entitlements
from .hosted import unprivileged_client_findings
from .hostnet import rented_vm_attachment_findings
from .load_storage import open_nfs_shares
from .mac_backup import mac_backup_findings
from .mail_relay import foreign_relay_findings
from .masquerade import tunnel_nat_surplus, tunnel_nat_unconfigured
from .operations import tier_of
from .pack import created_targets
from .params import SECRET_PLUGIN
from .part import part_findings
from .people import converged, directory_services, full_root, passwordless_grants, realm_member
from .planned import planned_findings
from .policy import idle_peer_routes, routed_segments, unadmitted_forwards
from .profile_table import (
    CARRIER_KEY,
    carried_targets,
    input_refusals,
    params_for,
    profiles,
    role_list,
)

# Every name this module writes for a host is in PROJECTED, which no role option may take.
from .projected import PROJECTED as PROJECTED
from .query import (
    expand_classes,
    os_of,
    providers,
    require_host,
    scrape_targets,
    services_on,
    serving,
)
from .resolve import host_addresses, router, site_addresses
from .slot_reads import unkeyed_appliances, unread_slots
from .unchecked import unchecked_fetches
from .vulns import unpulled_findings

# The remote connection that runs a guest's tasks through `pct` on its node, and the
# variable naming the guest; the plugin's documented names, not exercised by a run here.
PCT_CONNECTION = "community.proxmox.proxmox_pct_remote"
PCT_VMID = "proxmox_vmid"
SECRET_LOOKUP = SECRET_PLUGIN
PARKED = "parked"
PLANNED = "planned"
# Ansible's own groups and the projection's fixed ones: a host of one of these names
# would match a pattern meant for the group.
FIXED_GROUPS = ("all", "ungrouped", MANAGED, PARKED, PLANNED)
# Names Ansible resolves to its implicit localhost (C.LOCALHOST, a core test holds the
# superset) and the loopback names of /etc/hosts: an inventory host so named takes over
# every `localhost` pattern and delegation, reached over ssh at the site's address
# (decision 48, ruling 2). The dotted ones are for the plugin; NAME refuses dots.
RESERVED_HOSTS = frozenset({
    "localhost", "localhost.localdomain", "localhost4", "localhost4.localdomain4",
    "localhost6", "localhost6.localdomain6", "ip6-localhost", "ip6-loopback",
    "127.0.0.1", "::1"})
_GROUP = re.compile(r"[^A-Za-z0-9_]")


@dataclass(frozen=True)
class Hub:
    host: str
    reasons: tuple[str, ...]  # scrape, dns, dhcp, router, identity, backup


@dataclass(frozen=True)
class Finding:
    """Decision 43: a managed host or play target no connection derives for."""
    host: str
    # The host whose connection failed on the way: a play target's carrier, a container's
    # node; None where the host's own ssh is denied.
    via: str | None
    rule: str  # what denied it: the failing connection's reason, naming the rule or none
    line: str  # the check finding as the load reports it (Site.findings)


@dataclass(frozen=True)
class Inventory:
    hosts: dict[str, dict[str, Any]]  # host -> its variables, keys sorted
    groups: dict[str, tuple[str, ...]]  # group -> members, sorted; empty groups kept
    all_vars: dict[str, Any]
    # A managed host or a play target -> why no connection derives (it has no ansible_host).
    unreachable: dict[str, str]
    # host -> {variable: ref, or login -> ref}: the variables the projection itself wrote as
    # a secret lookup (lookup_value(refs)); the plugin trusts exactly these as templates.
    lookups: dict[str, dict[str, str | dict[str, str]]] = field(default_factory=dict)


def lookup_expression(ref: str) -> str:
    """The one formatter of a lazy secret lookup: the projection writes it, the plugin
    compares a recorded lookup's value with it byte for byte."""
    return f"{{{{ lookup('{SECRET_LOOKUP}', '{ref}') }}}}"


def lookup_value(refs: str | dict[str, str]) -> str | dict[str, str]:
    """What the projection writes for a recorded lookup: the expression of one ref, or
    login -> expression for a per-person map."""
    if isinstance(refs, str):
        return lookup_expression(refs)
    return {login: lookup_expression(ref) for login, ref in refs.items()}


def hubs_of(site: Site, host: str) -> tuple[Hub, ...]:
    """The hosts whose derived data includes `host`: its scraper, the resolvers and DHCP
    servers serving its segments, the routers of its routed segments, the directory if
    it is a realm member, the hosts running backup entries whose source is on it."""
    h = require_host(site, host)
    if not h.reached:
        return ()
    addrs = site_addresses(site)
    segments = {a.segment for a in host_addresses(addrs, host)}
    found: dict[str, set[str]] = {}

    def add(hub: str, reason: str) -> None:
        if hub != host and not site.hosts[hub].parked:
            found.setdefault(hub, set()).add(reason)

    if any(t.host == host for t in scrape_targets(site)):
        for svc in site.services.values():
            if svc.type == "prometheus":
                for scraper in providers(site, svc.name):
                    add(scraper, "scrape")
    for reason, kind in (("dns", lambda t: t.resolver), ("dhcp", lambda t: t.leases)):
        for seg in sorted(segments):
            for _, rec in serving(site, addrs, seg, kind):
                add(rec.owner, reason)
    for seg in routed_segments(site):
        rec = router(site, addrs, seg)
        if seg in segments and rec is not None:
            add(rec.owner, "router")
    if realm_member(site, host):
        for svc in directory_services(site):
            for server in providers(site, svc):
                add(server, "identity")
    pools = {p.name for p in pools_on(site, host)}
    provided = {s for s in site.services if host in providers(site, s)}
    for entry in site.backups.entries.values():
        kind, value = entry.source
        if (kind == "zfs" and any(r.split("/")[0] in pools for r in value)) or (
                kind == "service" and value in provided):
            add(entry.host, "backup")
    return tuple(Hub(hub, tuple(sorted(reasons))) for hub, reasons in sorted(found.items()))


def group_name(axis: str, name: str) -> str:
    return f"{axis}_{_GROUP.sub('_', name)}"


def _groups(site: Site) -> tuple[dict[str, list[str]], list[str]]:
    """Every computed group, empty ones included, and the names two model names share."""
    cat = site.catalogue
    names: dict[str, str] = {}
    problems: list[str] = []
    out: dict[str, list[str]] = {}

    def declare(axis: str, name: str) -> str:
        group = group_name(axis, name) if axis else name
        other = names.setdefault(group, f"{axis or 'group'} {name}")
        if other != f"{axis or 'group'} {name}":
            problems.append(f"inventory group {group}: {other} and {axis} {name} map to it")
        out.setdefault(group, [])
        return group

    for kind in sorted(HOST_KINDS - {"device"}):
        declare("kind", kind)
    for cls in sorted(cat.classes):
        declare("class", cls)
    for profile in cat.profiles:
        declare("profile", profile)
    for row in sorted(cat.hardware):
        declare("hw", row)
    for name in sorted(cat.service_types):
        declare("type", name)
    for host in sorted(site.hosts):
        parent = site.hosts[host]
        if any(cat.classes[c].guests for c in expand_classes(cat, parent.classes)
               if c in cat.classes) or any(
                h.placement and h.placement.parent == host for h in site.hosts.values()):
            declare("parent", host)
    declare("", MANAGED)
    declare("", PARKED)
    declare("", PLANNED)
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "device":
            continue
        if h.parked or h.planned:
            out[PARKED if h.parked else PLANNED].append(host)
            continue
        classes = expand_classes(cat, h.classes)
        member = [group_name("kind", h.kind)]
        member += [group_name("class", c) for c in classes]
        member += [group_name("profile", p) for p in profiles(site, host)]
        if h.hardware:
            member.append(group_name("hw", h.hardware))
        if h.placement is not None:
            member.append(group_name("parent", h.placement.parent))
        if MANAGED in classes:
            member.append(MANAGED)
        member += [group_name("type", t) for t in sorted(
            {site.services[s].type for s in services_on(site, host)})]
        for group in member:
            out.setdefault(group, []).append(host)
    return out, problems


def _own_finding(site: Site, host: str, line: str) -> Finding:
    """A host whose own connection failed: through its node if it is a container whose
    node is unreachable, else its own ssh."""
    h = site.hosts[host]
    if h.kind == "container" and h.placement is not None:
        try:
            connection(site, h.placement.parent)
        except ModelError as exc:
            return Finding(host, h.placement.parent, exc.problems[0], line)
    return Finding(host, None, line.removeprefix(f"{host}: "), line)


def _transport(site: Site, host: str
               ) -> tuple[dict[str, Any], dict[str, str], Finding | None]:
    """The host's connection variables, those of them that are secret lookups (variable to
    ref), or why none derives."""
    lookups: dict[str, str] = {}
    try:
        conn = connection(site, host)
    except ModelError as exc:
        return {}, lookups, _own_finding(site, host, exc.problems[0])
    out: dict[str, Any] = {"ansible_host": conn.address, "ansible_user": conn.user}
    if conn.method == "pct":
        out["ansible_connection"] = PCT_CONNECTION
        out[PCT_VMID] = site.hosts[host].placement.vmid
    elif conn.via is not None:
        try:
            jump = connection(site, conn.via)
        except ModelError as exc:
            return {}, lookups, Finding(host, conn.via, exc.problems[0],
                               f"{host}: carrier {conn.via} has no connection: "
                               f"{exc.problems[0]}")
        if jump.method == "pct":  # no ssh hop: a ProxyCommand would land on the node as root
            rule = f"{conn.via} is reached by pct through its node {jump.via}, no ssh hop"
            return {}, lookups, Finding(host, conn.via, rule,
                               f"{host}: carrier {conn.via} reached by pct through its node "
                               f"{jump.via}; name a carrier the controller reaches by ssh")
        if jump.via is not None:  # A jump has one hop
            rule = f"{conn.via} is reached through {jump.via} itself, and a jump has one hop"
            return {}, lookups, Finding(host, conn.via, rule,
                               f"{host}: carrier {conn.via} is reached through {jump.via}; name "
                               "a carrier the controller reaches directly")
        # The plugin writes the ProxyCommand naming the run's automation identity.
        out["fundament_jump"] = {"host": conn.via, "address": jump.address, "user": jump.user}
    if conn.public is not None:
        out["fundament_public"] = conn.public
    if conn.behind is not None:
        try:
            gateway = connection(site, conn.behind)
        except ModelError:
            gateway = None  # the gateway's own finding says why
        if gateway is not None and gateway.method == "ssh" and gateway.via is None:
            out["fundament_behind"] = {"host": conn.behind, "address": gateway.address,
                                       "user": gateway.user}
    login = site.hosts[host].login
    if login is not None:
        out["ansible_become"] = login["become"] != "none"
        if login["become"] != "none":
            out["ansible_become_method"] = "sudo"
        if login["become"] == "sudo-password":
            lookups["ansible_become_password"] = f"host/{host}/become-password"
    out.update({k: lookup_expression(ref) for k, ref in lookups.items()})
    return out, lookups, None


def _host_vars(site: Site, host: str
               ) -> tuple[dict[str, Any], dict[str, Any], Finding | None]:
    h = site.hosts[host]
    out, lookups, unreachable = _transport(site, host)
    if h.kind == "appliance":
        # network collection: pinned, never discovered; discovery on a FreeBSD image without
        # Python hangs instead of failing, and OPNsense ships its interpreter here.
        out["ansible_python_interpreter"] = "/usr/local/bin/python3"
    out.update({
        "fundament_host": host, "fundament_kind": h.kind,
        "fundament_classes": sorted(expand_classes(site.catalogue, h.classes)),
        "fundament_profiles": list(profiles(site, host)),
        "fundament_tier": tier_of(site, host),
        # A play target's site rows run on its carrier by `fundament play linux.site_roles`;
        # none reaches converge.yml's row loop, a --limit naming the target included.
        "fundament_roles": [{"role": e.role, "phase": e.phase, "tags": list(e.tags)}
                            for e in role_list(site, host) if h.login is None
                            or not site.catalogue.roles[e.role].site]})
    if h.hardware:
        out["fundament_hardware"] = h.hardware
    definition = os_of(site, host)
    if definition is not None and converged(site, host):  # the gate's one input
        out["fundament_os"] = {
            "name": definition.name, "family": definition.family, "release": definition.release,
            "distributions": list(site.catalogue.os_families[definition.family].distributions)}
    if h.placement is not None:
        out["fundament_parent"] = h.placement.parent
        if (state := _operator_run(site, host)) is not None:
            out["fundament_operator_run"] = state
    params = params_for(site, host)
    # A secret input carries its ref, never the expression: fundament_params is data.
    out["fundament_params"] = {k: _param_entry(p) for k, p in params.items()}
    for key, param in params.items():
        role, _, option = key.rpartition(".")
        if option in PROJECTED:  # the catalogue refuses a projected name as an option first
            raise ModelError([f"host {host}: param {key} would replace the projected "
                              f"variable {option}"])
        if isinstance(param.value, Refusal):  # no value: the role and pre-flight refuse
            continue
        if secret_refs(param.value) is not None:
            # A site role's secret, flat or per person, is the host's: the runner writes its
            # ref beside the role's params and `site_params` resolves it there after the gate,
            # so the inventory carries the ref form of fundament_params and nothing else.
            if site.catalogue.roles[role].site:
                continue
            refs = secret_refs(param.value)  # a binding's secret input: a recorded lookup
            lookups[option] = refs
            out[option] = lookup_value(refs)
            continue
        out[option] = param.value  # the role's input, under its own name
    for key, value in sorted(out.items()):
        try:
            out[key] = _plain(value)
        except TypeError as exc:
            raise ModelError([f"host {host}: {key} carries a {exc}, which no inventory holds; "
                              "a projection defect, the plugin never sees it"]) from None
    return dict(sorted(out.items())), lookups, unreachable


def _operator_run(site: Site, host: str) -> dict[str, Any] | None:
    """A container whose run state is the operator's: its node, the tool that holds it
    there and its id in that tool; read by the converge (a stopped one is left out) and by
    `fundament.virt.guest_state`. None for any other host, or where no role of its node
    creates containers."""
    h = site.hosts[host]
    if not operator_run(site, h):
        return None
    node = h.placement.parent
    manager = next((CONTAINER_MANAGERS[e.role].tool for e in role_list(site, node)
                    if e.role in CONTAINER_MANAGERS), None)
    if manager is None:
        return None
    return {"node": node, "manager": manager,
            "id": host if manager == "incus" else str(h.placement.vmid)}


def secret_refs(value: Any) -> str | dict[str, str] | None:
    """The ref form of a secret param value: a `Lookup`'s ref, or login -> ref for a site
    role's `persons:` option (login -> `Lookup`); None for a plain value."""
    if isinstance(value, Lookup):
        return value.ref
    if isinstance(value, dict) and value and all(isinstance(v, Lookup) for v in value.values()):
        return {login: v.ref for login, v in value.items()}
    return None


def _param_entry(param) -> dict[str, Any]:
    if isinstance(param.value, Refusal):
        return {"refused": param.value.why, "level": param.level}
    if (refs := secret_refs(param.value)) is not None:
        return {"secret": refs, "level": param.level}
    return {"value": param.value, "level": param.level}


def _plain(value: Any) -> Any:
    """`value` as the plain data Ansible's variable storage holds, which takes a type and no
    subclass of it: a subclass of str, int or float (a `Ref`) becomes its base value, in a
    key too. TypeError, naming the type, for anything else."""
    if value is None or type(value) in (str, int, float, bool):
        return value
    if isinstance(value, str):
        return str.__str__(value)
    if isinstance(value, int):
        return int.__int__(value)
    if isinstance(value, float):
        return float.__float__(value)
    if isinstance(value, dict):
        return {_plain(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    raise TypeError(type(value).__name__)


def inventory(site: Site) -> Inventory:
    """The projection: sorted hosts, sorted groups, sorted keys, the same for the same
    files. A managed host or a play target no connection derives for (its carrier's
    included) is listed in `unreachable` and projected without `ansible_host`."""
    groups, problems = _groups(site)
    if problems:
        raise ModelError(problems)
    hosts: dict[str, dict[str, Any]] = {}
    unreachable: dict[str, str] = {}
    lookups: dict[str, dict[str, Any]] = {}
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "device":
            continue
        if not h.reached:
            hosts[host] = {"fundament_host": host, "fundament_kind": h.kind}
            continue
        hosts[host], mine, why = _host_vars(site, host)
        if mine:
            lookups[host] = mine
        if why is not None and _target(site, host):
            unreachable[host] = why.line
    all_vars = {"ansible_python_interpreter": "auto_silent", "ansible_ssh_pipelining": True,
                "ansible_ssh_common_args": "-o IdentitiesOnly=yes"}
    return Inventory(hosts, {g: tuple(sorted(m)) for g, m in sorted(groups.items())},
                     all_vars, unreachable, lookups)


def rerouted(inv: Inventory, ways: Mapping[str, Mapping[str, Any]]) -> Inventory:
    """The projection on the ways a run chose, the runner's and the plugin's one reading of
    them. `{address: A}`: the host is dialled at A, and so is every hop and `pct` guest that
    goes through it. `{through: true}`: its tunnel address, through the gateway of its
    `fundament_behind`. A way that fits no host is a ValueError."""
    hosts = {h: dict(v) for h, v in inv.hosts.items()}
    for name, way in sorted(ways.items()):
        address = way.get("address")
        if name not in hosts or (address is None) == (way.get("through") is not True):
            raise ValueError(f"way {name}: {dict(way)!r} is no way to a host of the site")
        if address is None:
            continue
        if (why := address_refusal(address)) is not None:
            raise ValueError(f"way {name}: {why}")
        hosts[name]["ansible_host"] = address
        for variables in hosts.values():
            for key in ("fundament_jump", "fundament_behind"):
                if (hop := variables.get(key)) and hop["host"] == name:
                    variables[key] = {**hop, "address": address}
            if variables.get("ansible_connection") == PCT_CONNECTION \
                    and variables.get("fundament_parent") == name:
                variables["ansible_host"] = address
    for name, way in sorted(ways.items()):
        if way.get("through") is True:
            if "fundament_behind" not in hosts[name]:
                raise ValueError(f"way {name}: no gateway to go through")
            hosts[name]["fundament_jump"] = dict(hosts[name]["fundament_behind"])
    return replace(inv, hosts=hosts)


def _target(site: Site, host: str) -> bool:
    """A host a converge or a play runs against: managed, or a play target."""
    h = site.hosts[host]
    return h.kind != "device" and h.reached and (
        h.login is not None or MANAGED in expand_classes(site.catalogue, h.classes))


def address_refusal(value: Any) -> str | None:
    """Why a projected connection address may not reach Ansible, or None: not an address,
    or one that is the controller itself or no unicast host."""
    try:
        ip = ipaddress.ip_address(value if isinstance(value, str) else "")
    except ValueError:
        return f"{value!r} is not an IP address"
    if ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast:
        return f"{ip} is a loopback, unspecified, link-local or multicast address"
    return None


def check_inventory(site: Site) -> list[str]:
    """Group names two model names share, hosts named like a fixed group or a loopback
    name, connection addresses that are no remote host; run once by the loader."""
    out = _groups(site)[1] + [
        f"host {host}: named like the inventory group {host}; rename the host"
        for host in sorted(set(site.hosts) & set(FIXED_GROUPS))] + [
        f"host {host}: {host} is a name Ansible reads as the controller itself; rename the "
        "host" for host in sorted(set(site.hosts) & RESERVED_HOSTS)]
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "device" or not h.reached:
            continue
        found = _transport(site, host)[0]
        for key, value in (("ansible_host", found.get("ansible_host")), *(
                (k, (found.get(k) or {}).get("address"))
                for k in ("fundament_jump", "fundament_behind"))):
            if value is not None and (why := address_refusal(str(value))) is not None:
                out.append(f"host {host}: {key} {why}; a site host is never the controller")
    return out


def unreachable_targets(site: Site) -> dict[str, Finding]:
    """Decision 43, the one home: every managed host and play target no connection
    derives for, its carrier's or node's included, with what denied it. The site loads;
    the runner's pre-flight refuses a run whose targets hold one."""
    return {host: why for host in sorted(site.hosts) if _target(site, host)
            and (why := _transport(site, host)[2]) is not None}


def refused_inputs(site: Site) -> dict[str, dict[str, str]]:
    """Every converged host's inputs without a value (`input_refusals`): host -> {key: why}.
    The site loads; the pre-flight refuses such a host as a target (decision 51)."""
    out = {}
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind != "device" and h.reached and (found := input_refusals(site, host)):
            out[host] = found
    return out


def check_findings(site: Site) -> tuple[str, ...]:
    """The load's check findings: the text lines of `unreachable_targets` and of
    `refused_inputs`, the grants of every command (`people.full_root`) and the plain
    `sec=sys` shares (`load_storage.open_nfs_shares`), the limited forwards no flow
    admits (`policy.unadmitted_forwards`), the peer routes no flow uses
    (`policy.idle_peer_routes`), the host ports a source NAT into a tunnel opens to
    senders no flow gives them (`masquerade.tunnel_nat_surplus`), the carriers without
    their key's public half (`carrier_key_findings`) and the policy modes'
    (`derived.implicit_findings`), the managed hosts without their host key's public half
    (`host_key_findings`), the appliances whose tunnel source NAT nothing configures
    (`masquerade.tunnel_nat_unconfigured`), the rights in force that admit nobody
    (`entitlements.entitlement_findings`), the entitlements no role holds and nobody is known to
    (`holds.unheld_entitlements`), the hosts whose rendered rules no firewall enforces
    (`firewalls.firewall_findings`), the service ports a flow to a class opens wider than the
    service's flows (`firewalls.class_port_surplus`), the grants that ask a key-only person
    for a password (`people.passwordless_grants`), a broker that would admit nobody
    (`approvals.approvals_serve_nobody`), what a part's load says of the part against its
    site (`part.part_findings`), the datasets a part's converge creates though a pack is to
    (`pack.created_targets`), the hosts a vulnerability scanner does not
    pull (`vulns.unpulled_findings`), the slots nothing on the site reads
    (`slot_reads.unread_slots`) and the delivered appliances without business firmware
    (`slot_reads.unkeyed_appliances`) and what the planned hosts leave out of a site that goes
    live in steps (`planned.planned_findings`) and the Macs whose bound key is not in the
    model yet (`mac_backup.mac_backup_findings`) and the off-site repositories
    without their host key or the provider's host (`backup_plan.offsite_findings`) and the
    pinned `pledge`
    release where a bundle names a Mac's backup (`approvals.mac_backup_release_findings`)
    and the one that is not stated to read the bundle's key exchange where the responder
    offers the hybrid (`approvals.key_exchange_release_findings`)
    and the one that is not stated to read the broker's list of revoked host certificates
    where the site has revoked one (`approvals.tls_crl_release_findings`)
    and the stated values the base domain derives (`domain.redundant_findings`)
    and the unprivileged containers that run the hosted directory's client
    (`hosted.unprivileged_client_findings`)
    and the rented VMs that hold an attachment on a public segment
    (`hostnet.rented_vm_attachment_findings`)
    and the artifacts fetched with no checksum to hold them against (`unchecked.unchecked_fetches`)
    and a mail relay with no login outside the site's networks
    (`mail_relay.foreign_relay_findings`).
    One fact a role refuses several of its inputs for, or a binding refuses with a finding's
    own text, is one line. The sources are `FINDING_SOURCES`, in that order."""
    return tuple(dict.fromkeys(line for source in FINDING_SOURCES
                               for line in finding_lines(source(site))))


def finding_lines(found: Any) -> tuple[str, ...]:
    """A source's text lines: a line, a `Finding`, or a mapping or sequence of them."""
    if isinstance(found, str):
        return (found,)
    if isinstance(found, Finding):
        return (found.line,)
    if isinstance(found, dict):
        found = found.values()
    return tuple(line for f in found for line in finding_lines(f))


def carrier_key_findings(site: Site) -> dict[str, str]:
    """Carrier -> why `fundament play linux.site_roles` refuses its targets: its key's public
    half, which the operator installs on each target's login, is not in the site yet."""
    out = {}
    for host in sorted(site.hosts):
        targets = carried_targets(site, host)
        if targets and site.hosts[host].reached and host not in site.carrier_keys:
            rel = public_file(site, f"host/{host}/{CARRIER_KEY}")
            out[host] = (f"host {host}: {rel} is missing; `fundament secret init"
                         f"{site_option(site)} host/{host}/{CARRIER_KEY}` writes it; commit it "
                         f"and add its line to the authorized_keys of the login of "
                         f"{', '.join(targets)}")
    return out


def host_key_findings(site: Site) -> dict[str, str]:
    """Managed, converged hosts a run reaches and whose generated host key has no
    public half in the site: `ssh_host_key` does not run there (its row's predicate), so the
    host keeps a key nothing pins until the half is committed."""
    from .secret_slots import host_keys

    keys = host_keys(site)
    return {h: host_key_missing(site, h) for h in sorted(site.hosts)
            if converged(site, h) and site.hosts[h].reached and h in keys
            and keys[h].public and h not in site.host_key_public}


# What `check_findings` composes, in order; `fundament doc` names each source's page.
FINDING_SOURCES = (unreachable_targets, refused_inputs, full_root, open_nfs_shares,
                   unadmitted_forwards, idle_peer_routes, tunnel_nat_surplus,
                   carrier_key_findings, implicit_findings, host_key_findings,
                   tunnel_nat_unconfigured, entitlement_findings, unheld_entitlements,
                   firewall_findings,
                   class_port_surplus, passwordless_grants, approvals_serve_nobody,
                   part_findings, created_targets, unpulled_findings, unread_slots,
                   unkeyed_appliances, planned_findings, mac_backup_findings,
                   offsite_findings, mac_backup_release_findings,
                   key_exchange_release_findings, tls_crl_release_findings,
                   redundant_findings, unprivileged_client_findings,
                   rented_vm_attachment_findings, unchecked_fetches,
                   foreign_relay_findings)

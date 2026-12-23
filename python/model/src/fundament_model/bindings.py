"""Bindings: `bind_<name>(site, host) -> {input: value}`, one per profile row's `bind`.

A binding turns model queries into a role's typed inputs, under the role's own input
names (`profile-table.md` 3.4); the profile row names it and the loader refuses a row
whose binding does not exist here. It returns exactly the options its role declares
`bound` in `meta/fundament.yml`, and no level may set those (design note base-roles 1.1):
`profile_table.bound_values` runs it, checks the keys, the types, the slot scope of every
`Lookup` and refuses a control character in any string but a PEM certificate. A binding is
pure and raises ModelError on a site value it cannot emit.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, urlsplit

from . import backup_plan, opnsense
from ._check import DOTTED, ref_entity
from .approvals import (
    APPROVAL_BROKER,
    APPROVAL_CA,
    BROKER_KEY,
    CERTIFIED,
    PORTER,
    agent_services,
    agent_url,
    approval_broker,
    approval_directory,
    approval_principals,
    approval_reader,
    approval_signers,
    approval_tls_units,
    approval_view,
    broker_endpoint,
    client_release,
    host_key_missing,
    release_pin,
)
from .cloud import estate_templates, node_tunnel, provider_credential, tunnel_destinations
from .datasets import (
    backups_on,
    cold_restores_on,
    dataset_properties,
    datasets_on,
    export_options,
    pools_on,
    prompt_guests,
    replicas,
    runs_sanoid,
    scratch_datasets_on,
    scratch_shares_on,
    share_protocol,
    shares_on,
    size_bytes,
    volumes_on,
    zfs_dataset,
)
from .derived import NODE_FIREWALL, PVE_MANAGEMENT
from .dns_zone import forwards as zone_forwards
from .dns_zone import token_ref as zone_token_ref
from .dns_zone import zones as dns_zones
from .edge import (
    CERT_MOUNT,
    SITE_CA,
    certificates,
    https_port,
    is_proxy,
    network_allow,
    node_run,
    publications,
)
from .entities import (
    ACCESS_ALL,
    ACME_AGREEMENT,
    BACKUP_KEEP,
    BIND_KIND,
    BMC_INTERFACE,
    KERBEROS_SEC,
    KEYTAB_AUTH,
    PVE_ID_BASE,
    SSH_FORWARDING_CLOSED,
    SSH_FORWARDING_OPEN,
    BackupEntry,
    Site,
    is_resolver,
    public_file,
    site_option,
)
from .entitlements import gate_groups, group_limits, held_on, right_group
from .errors import ModelError
from .guests import (
    GuestSpec,
    Nic,
    backup_nodes,
    cluster_of,
    guest,
    guest_mounts,
    reach_hop,
)
from .homes import (
    derived_mounts,
    homes,
    homes_on_pools,
    homes_parents,
    served_homes,
)
from .homes import mountpoint as homes_mountpoint
from .homes import zfs_name as homes_zfs_name
from .hosted import HOSTED_LDAP, external_issuer, group_mail, hosted_ldap
from .hostnet import (
    accept_ra,
    default_of,
    default_route,
    released_port,
    roaming_uplink,
    routes,
    uplink_of,
    wireguard_peers,
)
from .idp import (
    client_id_ref,
    idp_clients,
    idp_federation,
    idp_issuer,
    idp_noninteractive,
    idp_service,
)
from .machine import boot_line, carries_guests, isolated_cpus, kernel_row
from .mail_relay import mail_relay
from .masquerade import host_rules, ssh_arrivals
from .netconfig import netplan, pins, uplink_egress
from .operations import install_layout, presence
from .people import (
    active_accounts,
    active_grants,
    admitted,
    backend,
    converged,
    directory_services,
    estate_persons,
    grants_on,
    hbac,
    infopipe_readers,
    leavers,
    local_grant,
    local_passwords,
    local_users,
    person_profile,
    persons,
    pubkey_only,
    realm,
    realm_ca,
    realm_member,
    recovery_group,
    root_keys,
    standing_groups,
    unrendered_grants,
    watched_groups,
    without_directory_client,
)
from .policy import (
    admin_sources,
    flows_from,
    flows_to,
    group_prefixes,
    nat,
    peer_routed_addresses,
    peer_routed_segments,
)
from .query import (
    ResolverChoice,
    alert_receiver,
    classes_of,
    endpoint_segments,
    exports_on,
    fqdn,
    fqdn_attachment,
    gateway,
    home_mounts,
    hosts_with_class,
    hub_guest_bridge,
    hub_tunnel_attachment,
    hypervisor,
    incus_bridge,
    live_names,
    names,
    names_attachment,
    os_like,
    place_seats,
    providers,
    public_names,
    realm_name,
    require_host,
    resolver_choice,
    resolver_owner,
    services_on,
    share_server,
    shares_for_class,
)
from .resolve import host_addresses, router, site_addresses, site_names
from .servers import resolvers, search_list, segment_resolvers, service_reached, time_servers
from .sources import mesh_prefixes, ref_sources
from .split_dns import node_resolvers, split_dns
from .vulns import (
    INVENTORY_ACCOUNT,
    INVENTORY_ROLE,
    acknowledgement_rows,
    active_pins,
    inventory_hosts,
    pull_arrivals,
    pull_path,
    pull_why,
    scanners,
)


@dataclass(frozen=True)
class Lookup:
    """A secret input: the slot ref the projection writes as a lazy lookup, never a value."""
    ref: str


@dataclass(frozen=True)
class Refusal:
    """An input the binding refuses to render for this host: the site loads (a finding),
    the projection writes no value, the pre-flight refuses the host as a target and the
    role, missing a required input or holding an empty one, refuses too (decision 51)."""
    why: str


# A zone name under /usr/share/zoneinfo: no `.`, so no `..`, and no leading `-` or `/`.
_TIMEZONE = re.compile(r"[A-Za-z0-9_+][A-Za-z0-9_+-]*(/[A-Za-z0-9_+][A-Za-z0-9_+-]*)*")
_LOCALE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*")
# A serial console as the kernel's console= takes it: a tty device, an optional speed.
_CONSOLE = re.compile(r"tty[A-Za-z0-9]+(,[0-9]+[a-z0-9]*)?")
_DAY = r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
# The subset of systemd's calendar grammar a window takes: days, then a daily time.
_WINDOW = re.compile(rf"(?:(?P<days>{_DAY}(?:,{_DAY})*) )?(?:\*-\*-\* )?"
                     r"(?P<h>[0-9]{2}):(?P<m>[0-9]{2})(?::(?P<s>[0-9]{2}))?")
_JITTER = re.compile(r"(?P<n>[0-9]+)(?P<unit>s|min|m|h)")
_UNIT_SECONDS = {"s": 1, "m": 60, "min": 60, "h": 3600}
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_SERIES = re.compile(r"[0-9]+(\.[0-9]+)*")
# The windows the updates role reads; maintenance.yml also declares `apply`, the reboot
# window, checked here and bound with the actions.
BOUND_WINDOWS = ("refresh", "install", "jitter")
UPDATES_ROLE = "fundament.linux.unattended_updates"
HOST_KIT = "fundament.linux.host_kit"
DISK_PASSPHRASE_KEY = "disk-passphrase"
# The slot whose public half the loader reads (loader.AUTOMATION_KEY).
AUTOMATION_KEY = "site/automation-key"
# The realm CA's public certificates (decision 55): .pem, so the store's walk of its .pub
# halves never takes it for an orphan, and top-level, beside no namespace directory.
REALM_CA = "public/realm-ca.pem"
JOIN_PASSWORD_KEY = "join-password"
# The home's security flavours a shared ticket copy may travel over: plain krb5
# authenticates the mount but not the data, so anyone on the path could plant the copy
# (decision 58).
SHARE_SEC = frozenset({"krb5i", "krb5p"})
# The durations the loader admits for the realm's ticket windows (load_identity).
_DURATION = re.compile(r"(?P<n>[0-9]+)(?P<unit>[smhdw])")
_DURATION_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 7 * 86400}


def _hardware(site: Site, host: str) -> Any:
    return site.catalogue.hardware.get(site.hosts[host].hardware or "")


def _checked(value: str, pattern: re.Pattern[str], where: str) -> str:
    if not pattern.fullmatch(value):
        raise ModelError([f"{where}: {value!r} does not match {pattern.pattern}"])
    return value


def _host_name(value: str) -> bool:
    if DOTTED.fullmatch(value):
        return True
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def _named(endpoint: str) -> bool:
    """Whether a peer's `host:port` is dialled by a name rather than an address."""
    try:
        ipaddress.ip_address(endpoint.rsplit(":", 1)[0].strip("[]"))
    except ValueError:
        return True
    return False


def _level_value(site: Site, host: str, key: str) -> Any:
    """A resolved non-bound option of a role the host runs (a binding never reads a bound
    one: their order would be a second table)."""
    from .profile_table import level_values  # profile_table imports the catalogue, which imports us

    values, _ = level_values(site, host)
    if key not in values:
        raise ModelError([f"host {host}: {key} is not resolved; the host does not run "
                          f"{key.rpartition('.')[0]}"])
    return values[key].value


def hosts_address(site: Site, host: str) -> str | Refusal:
    """The address a host's names map to where the class keeps no loopback line (decision
    51, D2): its attachment on its cluster's link segment, else, outside a cluster, the
    FQDN's attachment; taken from the model, never from facts. None of them: a refusal,
    never 127.0.1.1."""
    cluster = cluster_of(site, host)
    rec = names_attachment(site, host)
    where = (f"its cluster {cluster.name}'s link segment {cluster.link}" if cluster is not None
             else "a zoned segment (it is in no cluster)")
    if rec is None:
        return Refusal(f"host {host}: base_hosts_loopback is false and the host holds no "
                       f"attachment on {where}; its names map to no address, never to "
                       "127.0.1.1")
    return rec.address


def host_name_fqdn(site: Site, host: str) -> str:
    """The name a host answers to as itself: a realm member's or a directory server's realm
    name (the server's install takes it as its hostname), else its FQDN; empty without one.
    base writes it, or the node gives it to an LXC guest."""
    in_realm = realm_member(site, host) or host in realm(site).servers
    return (realm_name(site, host) if in_realm else fqdn(site, host)) or ""


def names_by_node(site: Site, host: str) -> bool:
    """The host is a container of a node that runs lxc_container. `pct` rewrites its
    /etc/hostname and its section of /etc/hosts from the config's `hostname` at every start,
    so the node owns the name and base leaves both files alone."""
    from .profile_table import role_list  # profile_table imports the catalogue, which imports us

    h = require_host(site, host)
    if h.kind != "container" or h.placement is None:
        return False
    return any(e.role == "fundament.virt.lxc_container"
               for e in role_list(site, h.placement.parent))


def bind_base(site: Site, host: str) -> dict[str, Any]:
    """Name, mirrors, time and locale, chrony's servers, whether the host is a container
    guest, and the address of the hosts line where the class keeps no loopback line."""
    h = require_host(site, host)
    where = f"host {host} base"
    loopback = _level_value(site, host, "fundament.linux.base.base_hosts_loopback")
    addrs = site_addresses(site)
    own = {a.address for a in host_addresses(addrs, host)} | {
        a.address6 for a in host_addresses(addrs, host) if a.address6}
    upstream: list[str] = []
    allow: list[str] = []
    for svc in site.services.values():
        if svc.type != "ntp" or host not in providers(site, svc.name):
            continue
        for name in svc.params.get("upstream", []):
            if not _host_name(name):
                raise ModelError([f"{where}: ntp service {svc.name} upstream {name!r} is "
                                  "neither a lowercase DNS name nor an IP address"])
            if name not in upstream:
                upstream.append(name)
        for ep in svc.endpoints:
            for segment in endpoint_segments(addrs, ep, host):
                seg = site.segments[segment]
                for prefix in (seg.prefix, seg.prefix6):
                    if prefix is not None and str(prefix) not in allow:
                        allow.append(str(prefix))
    machine = h.kind == "machine"
    return {
        "base_host_name": host,
        # A member's hostname is its realm name: the directory's install and restore compare
        # the two, and its role would otherwise fight this one over /etc/hostname.
        "base_fqdn": host_name_fqdn(site, host),
        # A member is renamed only where its keytab holds no other principal.
        "base_realm": realm(site).name if realm_member(site, host) else "",
        "base_reenrol": h.reenrol,
        "base_hosts_address": "" if loopback else hosts_address(site, host),
        "base_mirror_debian": site.info.mirrors.get("debian", ""),
        "base_mirror_rhel": site.info.mirrors.get("rhel", ""),
        "base_timezone": _checked(site.info.timezone, _TIMEZONE, f"{where} timezone"),
        "base_locale": _checked(site.info.locale, _LOCALE, f"{where} locale"),
        # A provider follows its upstream, never itself.
        "base_time_servers": [a for a in time_servers(site, host) if a not in own],
        "base_time_upstream": upstream,
        "base_time_allow": allow,
        "base_machine": machine,
        "base_names_by_node": names_by_node(site, host),
        # A container, LXC or Incus, shares its node's kernel clock and cannot set it: the
        # node disciplines it.
        "base_container_guest": h.kind == "container",
    }


def bind_admin_keys(site: Site, host: str) -> dict[str, Any]:
    """Root's key file: the automation key's public half, then the break-glass persons; and
    the host's sudo grants where no identity role renders them (`unrendered_grants`). A host
    without the directory client takes no person's key, and its home fallback stays: root's
    keys, placed there by hand, lie in /root/.ssh/authorized_keys."""
    require_host(site, host)
    client_less = without_directory_client(site, host)
    shared_home = bool(home_mounts(site, host))
    where = site_option(site)
    # Never an authorized_keys file without the key the runner logs in with (decision 51).
    key = site.automation_public or Refusal(
        f"host {host}: {public_file(site, AUTOMATION_KEY)} is missing; admin_keys writes root's "
        f"key file only with the automation key: import it (`fundament secret put{where} "
        "site/automation-key`, adding --from-file and the private key's file; or create one "
        "with `fundament secret "
        f"init{where} site/automation-key`), which writes that file, then commit the file "
        "to the site")
    return {
        "admin_keys_automation_key": key,
        "admin_keys_root_persons": list(root_keys(site, host)),
        "admin_keys_cluster_keys": cluster_keys(site, host),
        # A login whose home is a share cannot read its keys when the share is down.
        "admin_keys_home_fallback": client_less or not shared_home,
        "admin_keys_no_directory_client": client_less,
        "admin_keys_grants": [_directory_grant(site, g) for g in unrendered_grants(site, host)],
    }


def _directory_grant(site: Site, grant: Any) -> dict[str, Any]:
    """A grant as a sudoers drop-in of a directory or hosted directory site renders it: the
    groups it names, the roles that hold its group beside it (`standing_groups`)."""
    return {"name": grant.name,
            "groups": standing_groups(site, grant.group) if grant.group else [],
            "account": grant.account or "", "commands": list(grant.commands),
            "runas": grant.runas, "options": list(grant.options)}


def cluster_keys(site: Site, host: str) -> list[str]:
    """The cluster keys root trusts on a cluster member and on a quorum device:
    every member's of that cluster, the public halves the store has written. A missing half
    is left out here; the member's own cluster role refuses without it."""
    clusters = [c for c in site.virt.clusters.values()
                if host in c.members or c.quorum_device == host]
    return [key for c in clusters for m in c.members if (key := site.cluster_keys.get(m))]


def bind_fail2ban(site: Site, host: str) -> dict[str, Any]:
    """The jail's ignore list: the site's admin sources."""
    require_host(site, host)
    return {"fail2ban_ignore": admin_sources(site)}


def _window(value: str, where: str) -> tuple[frozenset[str], int]:
    """(the days a window runs, its second of the day); every day when it names none."""
    found = _WINDOW.fullmatch(value)
    if not found or int(found["h"]) > 23 or int(found["m"]) > 59 or int(found["s"] or 0) > 59:
        raise ModelError([f"{where}: {value!r} is not a window ([days ][*-*-* ]HH:MM[:SS], "
                          "days Mon..Sun comma-separated)"])
    days = frozenset(found["days"].split(",")) if found["days"] else frozenset(_DAYS)
    return days, int(found["h"]) * 3600 + int(found["m"]) * 60 + int(found["s"] or 0)


def _jitter(value: str, where: str) -> int:
    found = _JITTER.fullmatch(value)
    if not found:
        raise ModelError([f"{where}: {value!r} is not a delay (<n>s, <n>m, <n>min, <n>h)"])
    return int(found["n"]) * _UNIT_SECONDS[found["unit"]]


_WEEK = 7 * 86400


def check_windows(windows: dict[str, str], where: str) -> None:
    """The grammar of each window, and on a weekly timeline no install start inside a
    refresh's run, its start plus the jitter (updates trap 6): a refresh that crosses
    midnight is held against the next day's install, and a refresh whose end comes before
    the install the same night is fine."""
    refresh_days, refresh = _window(windows["refresh"], f"{where} refresh")
    install_days, install = _window(windows["install"], f"{where} install")
    _window(windows["apply"], f"{where} apply")
    jitter = _jitter(windows["jitter"], f"{where} jitter")
    for rday in sorted(refresh_days, key=_DAYS.index):
        start = _DAYS.index(rday) * 86400 + refresh
        for iday in sorted(install_days, key=_DAYS.index):
            opens = _DAYS.index(iday) * 86400 + install
            if (opens - start) % _WEEK < jitter:
                raise ModelError([f"{where}: the refresh window {windows['refresh']} plus the "
                                  f"jitter {windows['jitter']} does not close before the "
                                  f"install window {windows['install']} opens ({rday} "
                                  f"refresh, {iday} install)"])


def bind_unattended_updates(site: Site, host: str) -> dict[str, Any]:
    """The windows (maintenance.yml, else the role's defaults), the kernel hold and the
    kit's prefix. The apply window is checked here and bound by the reboot actions that
    read it (base-actions), not by a role that would not."""
    h = require_host(site, host)
    where = f"host {host} maintenance windows"
    specs = site.catalogue.roles[UPDATES_ROLE].params
    declared = site.maintenance.windows if site.maintenance is not None else {}
    windows = {k: str(declared.get(k, specs[f"unattended_updates_{k}"].default))
               for k in BOUND_WINDOWS}
    windows["apply"] = str(declared.get("apply", windows["install"]))
    check_windows(windows, where)
    hold = {"series": "", "reason": ""}
    if h.kernel_hold is not None:
        hold = {"series": _checked(h.kernel_hold["series"], _SERIES,
                                   f"host {host} kernel_hold series"),
                "reason": h.kernel_hold["reason"]}
        if not hold["reason"].strip():
            raise ModelError([f"host {host} kernel_hold: the reason is empty"])
    return {
        **{f"unattended_updates_{k}": windows[k] for k in BOUND_WINDOWS},
        "unattended_updates_kernel_hold": hold,
        "unattended_updates_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
    }


def install_passphrase(site: Site, host: str) -> Lookup | str:
    """The passphrase a machine's install was given, in its scope as the boot service's client;
    empty on a site without one."""
    pxe = next((s for s in site.services.values() if s.type == "pxe"), None)
    if pxe is None or site.hosts[host].kind != "machine":
        return ""
    return Lookup(f"service/{pxe.name}/install-passphrase")


def bind_disk_encryption(site: Site, host: str) -> dict[str, Any]:
    """The host's own passphrase slot (the store follows a pointer), the hardware row's TPM,
    the kit's prefix and textfile directory."""
    require_host(site, host)
    hw = _hardware(site, host)
    return {
        "disk_encryption_passphrase": Lookup(f"host/{host}/{DISK_PASSPHRASE_KEY}"),
        "disk_encryption_install_passphrase": install_passphrase(site, host),
        "disk_encryption_tpm": bool(hw is not None and hw.tpm),
        "disk_encryption_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "disk_encryption_textfile_dir": _level_value(
            site, host, f"{HOST_KIT}.host_kit_textfile_dir"),
    }


def _seconds(value: str | None, where: str) -> int:
    """A realm duration (`18h`, `7d`) in seconds: one conversion, so SSSD, krb5 and the
    login gate carry one number."""
    found = _DURATION.fullmatch(value or "")
    if not found or int(found["n"]) == 0:
        raise ModelError([f"{where}: {value!r} is no positive duration (<n>s|m|h|d|w)"])
    return int(found["n"]) * _DURATION_SECONDS[found["unit"]]


def _realm_ca_or_refusal(site: Site, host: str) -> list[str] | Refusal:
    found = realm_ca(site)
    if found is None:
        return Refusal(f"host {host}: {REALM_CA} is missing; copy the realm CA certificate "
                       "(/etc/ipa/ca.crt on a directory server) into the site's public/ and "
                       "commit it")
    return list(found)


def _fqdn_or_refusal(site: Site, host: str, what: str) -> str | Refusal:
    name = realm_name(site, host)
    if name is None:
        return Refusal(f"host {host}: {what} has no realm name: the realm reaches it on no "
                       "zoned segment and states no domain; a realm principal is never guessed")
    return name


def own_addresses(site: Site, host: str) -> list[str]:
    """The host's own addresses (no BMC, none retired), IPv4 then IPv6 of each attachment,
    each once: the sources sshd's effective configuration is checked from."""
    out: list[str] = []
    for rec in host_addresses(site_addresses(site), host):
        for addr in (rec.address, rec.address6):
            if addr and addr not in out:
                out.append(addr)
    return out


def bind_identity_client(site: Site, host: str) -> dict[str, Any]:
    """The realm, its servers, the host's FQDN and join slot, the realm CA, the renew
    window, the canonical domains, the InfoPipe readers, and whether /home is local."""
    require_host(site, host)
    info = realm(site)
    where = f"host {host} identity_client"
    servers: list[str] | Refusal = []
    for server in info.servers:
        name = realm_name(site, server)
        if name is None:
            servers = Refusal(f"host {host}: the directory server {server} has no realm name "
                              "to join against: no zoned segment reaches it and the realm "
                              "states no domain")
            break
        if name not in servers:
            servers.append(name)
    own = _fqdn_or_refusal(site, host, "the host")
    rec = fqdn_attachment(site, host)
    # The canonical domains: the search list of the FQDN's segment; a member joined by its
    # realm name alone (no zoned attachment) has the realm's domain as its one.
    domains: list[str] | Refusal
    if isinstance(own, Refusal):
        domains = own
    elif rec is not None:
        domains = list(search_list(site, rec.segment))
    else:
        domains = [info.domain]
    return {
        "identity_client_realm": info.name,
        "identity_client_domain": info.domain,
        "identity_client_base_domain": site.info.base_domain,
        "identity_client_servers": servers,
        "identity_client_fqdn": own,
        "identity_client_reenrol": site.hosts[host].reenrol,
        # The ref, not a lookup: argument validation templates every option at role entry,
        # so only the join block resolves it (decision 58).
        "identity_client_join_slot": f"host/{host}/{JOIN_PASSWORD_KEY}",
        "identity_client_ca": _realm_ca_or_refusal(site, host),
        "identity_client_renew_lifetime": _seconds(info.max_renew, f"{where} max_renew"),
        "identity_client_canonical_domains": domains,
        "identity_client_ifp_uids": ["root", *infopipe_readers(site, host)],
        "identity_client_mkhomedir": not home_mounts(site, host),
        "identity_client_addresses": own_addresses(site, host),
    }


def bind_login_gate(site: Site, host: str) -> dict[str, Any]:
    """The realm, the gate's age and renew window in seconds, the logins that authenticate
    by key alone, the kit's prefix."""
    require_host(site, host)
    info = realm(site)
    where = f"host {host} login_gate"
    return {
        "login_gate_realm": info.name,
        "login_gate_max_authtime_age": _seconds(info.reauth_after, f"{where} reauth_after"),
        "login_gate_renewable_lifetime": _seconds(info.max_renew, f"{where} max_renew"),
        "login_gate_pubkey_only": list(pubkey_only(site, host)),
        "login_gate_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "login_gate_addresses": own_addresses(site, host),
    }


def bind_ticket_sync(site: Site, host: str) -> dict[str, Any]:
    """The realm, the first uid of its range, whether /home is a krb5 share, the kit's
    prefix."""
    require_host(site, host)
    info = realm(site)
    if info.id_range is None:
        raise ModelError([f"host {host} ticket_sync: the realm declares no id_range"])
    return {
        "ticket_sync_realm": info.name,
        "ticket_sync_min_uid": info.id_range[0],
        "ticket_sync_share": any(m.sec in SHARE_SEC for m in home_mounts(site, host)),
        "ticket_sync_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
    }


def bind_ca_trust(site: Site, host: str) -> dict[str, Any]:
    """The realm CA's certificates, and the units of the host's services whose type reads
    it, in service-table order, each once."""
    require_host(site, host)
    cat = site.catalogue
    units: list[str] = []
    for svc in site.services.values():
        kind = cat.service_types.get(svc.type)
        if kind is None or kind.realm_ca is None or host not in providers(site, svc.name):
            continue
        units += [u for u in kind.realm_ca if u not in units]
    return {"ca_trust_certificates": _realm_ca_or_refusal(site, host),
            "ca_trust_restart_units": units}


# fundament.linux: sshd policy, host firewall, jobs, app updates, DKMS signing.
BASTION_CLASS = "bastion"
DKMS_KEY = "dkms-mok-key"
DKMS_CERT = "dkms-mok-cert"
_ICMP = frozenset({"icmp", "icmpv6"})


def bind_ssh_server(site: Site, host: str) -> dict[str, Any]:
    """The jump hosts' addresses, pinned to one session because every session through one
    carries its address, and negated out of the sources that keep remote forwarding."""
    require_host(site, host)
    jump = list(dict.fromkeys(a for b in hosts_with_class(site, BASTION_CLASS)
                              for a in own_addresses(site, b)))
    return {
        "ssh_server_boundary_sources": jump,
        "ssh_server_forwarding_open_sources": group_prefixes(site, SSH_FORWARDING_OPEN),
        "ssh_server_forwarding_open_excludes": list(dict.fromkeys(
            jump + group_prefixes(site, SSH_FORWARDING_CLOSED))),
    }


def bind_ufw_base(site: Site, host: str) -> dict[str, Any]:
    """The host's flows as ufw rows, a source an appliance masquerades into a tunnel toward
    the host as the appliance's tunnel address. ICMP stays with ufw's own before.rules, which
    no rule command reaches; a rule holds on every address of the host, as ufw_base's do."""
    require_host(site, host)
    rows: list[dict[str, Any]] = []
    for rule in host_rules(site, host):
        if rule.proto in _ICMP:
            continue
        row: dict[str, Any] = {"rule": rule.action, "proto": rule.proto,
                               "from": list(rule.sources)}
        if rule.ports is not None:
            first, last = rule.ports.first, rule.ports.last
            row["port"] = str(first) if first == last else f"{first}:{last}"
        if rule.interface is not None:
            row["interface"] = rule.interface
        rows.append(row)
    return {"ufw_base_rules": rows}


def _job_row(job: Any) -> dict[str, Any]:
    """A job as monitored_job reads it; an unset optional field stays absent."""
    def schedule(s: Any) -> dict[str, Any]:
        out = {"on_calendar": s.on_calendar}
        if s.timeout is not None:
            out["timeout"] = s.timeout
        if s.mode is not None:
            out["mode"] = s.mode
        return out
    row = {"name": job.name, "description": job.description, "command": job.command,
           "schedules": [schedule(s) for s in job.schedules], "after": list(job.after),
           "idle": job.idle}
    if job.stop_timeout is not None:
        row["stop_timeout"] = job.stop_timeout
    return row


def bind_monitored_job(site: Site, host: str) -> dict[str, Any]:
    """The host's jobs of jobs.yml, the kit's prefix and textfile directory."""
    require_host(site, host)
    return {
        "monitored_job_jobs": [_job_row(j) for j in site.jobs.values() if j.host == host],
        "monitored_job_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "monitored_job_textfile_dir": _level_value(
            site, host, f"{HOST_KIT}.host_kit_textfile_dir"),
    }


def bind_app_updates(site: Site, host: str) -> dict[str, Any]:
    """The kit's textfile directory, for the last-run metric."""
    require_host(site, host)
    return {"app_updates_textfile_dir": _level_value(
        site, host, f"{HOST_KIT}.host_kit_textfile_dir")}


def bind_developer(site: Site, host: str) -> dict[str, Any]:
    """The kit's uv, which the role links at the system path."""
    require_host(site, host)
    return {"developer_uv_bin": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_bin")}


def bind_dkms_signing(site: Site, host: str) -> dict[str, Any]:
    """The host's own MOK slots; a site points them at one key with shared_slots."""
    require_host(site, host)
    return {"dkms_signing_key_ref": f"host/{host}/{DKMS_KEY}",
            "dkms_signing_certificate_ref": f"host/{host}/{DKMS_CERT}"}


def _client_id(site: Site, service: str) -> str | Lookup:
    """The id a gate or sso service signs in with: its name, or the stored one an external
    issuer assigned."""
    ref = client_id_ref(site, service)
    return Lookup(ref) if ref else service


# site-roles: the chat server.
def _restore_point_entries(site: Site, host: str, service: str, role: str) -> dict[str, Any]:
    """The entries of the service the role restores at its restore point: the kit's by name,
    preserve's by name and repository, and the wait for a repository's lock."""
    mine = [e for e in backups_on(site, host)
            if e.source[0] == "service" and e.source[1] == service]
    return {
        f"{role}_restore_kit": sorted(e.name for e in mine if not backup_plan.is_preserve(e)),
        f"{role}_restore_preserve": {e.name: site.backups.repositories[e.target[1]].name
                                     for e in mine if backup_plan.is_preserve(e)},
        f"{role}_restore_lock_wait": backup_plan.seconds(
            backup_plan.defaults_of(site)["read_lock_wait"], "backups.yml read_lock_wait"),
    }


def bind_zulip(site: Site, host: str) -> dict[str, Any]:
    """The server's name (its first `via: self` publication, else the host's), the host's one
    LUKS volume with its slot, the sign-in at the site's issuer where it has one, and the bots
    whose slots its converge writes."""
    from .idp import _fqdn, has_issuer
    from .secret_slots import written_slots

    require_host(site, host)
    svc = _service_on(site, host, "zulip")
    own = [p for p in svc.publish if p.via == "self"]
    name = _fqdn(site, own[0].names[0]) if own else fqdn(site, host)
    vols = volumes_on(site, host)
    vol = vols[0] if len(vols) == 1 else None
    no_vol = Refusal(f"service {svc.name}: host {host} keeps the chat's data on exactly one "
                     f"volume (storage.yml volumes), it has {len(vols)}")
    idp = has_issuer(site)
    relay = mail_relay(site)
    return {
        "zulip_email_host": relay.host if relay else "",
        "zulip_email_port": relay.port if relay else 0,
        "zulip_email_tls": relay.tls if relay else "starttls",
        "zulip_email_user": (relay.user or "") if relay else "",
        "zulip_email_password": Lookup(relay.password_ref) if relay and relay.user else "",
        "zulip_noreply_domain": site.info.base_domain if relay else "",
        "zulip_hostname": name or Refusal(
            f"service {svc.name}: host {host} has no name on a zoned segment and the service no "
            "publication via self; the installer registers the name"),
        "zulip_data_device": (vol.device or "") if vol else no_vol,
        "zulip_data_size": vol.size if vol else no_vol,
        "zulip_data_mount": vol.mount if vol else no_vol,
        "zulip_luks_mapper_name": vol.name if vol else no_vol,
        "zulip_luks_key": Lookup(f"host/{host}/luks-{vol.name}") if vol else no_vol,
        "zulip_oidc_issuer": idp_issuer(site).url if idp else "",
        "zulip_oidc_client_id": _client_id(site, svc.name) if idp else "",
        "zulip_oidc_secret": Lookup(f"service/{svc.name}/oidc-client-secret") if idp else "",
        "zulip_bots": [{"ref": w.ref, "name": w.bot, "full_name": w.title}
                       for w in written_slots(site) if w.host == host],
        **_restore_point_entries(site, host, svc.name, "zulip"),
    }


# site-roles: the out-of-tree modules the board needs.
def bind_dkms_module(site: Site, host: str) -> dict[str, Any]:
    """The hardware row's `modules`; their packages are the row's params. A module without
    a package row is refused here, not by the role's assert at converge."""
    require_host(site, host)
    hw = _hardware(site, host)
    modules = list(hw.modules) if hw else []
    packages = _level_value(site, host, "fundament.linux.dkms_module.dkms_module_packages")
    missing = [m for m in modules if m not in (packages or {})]
    return {"dkms_module_modules": Refusal(
        f"host {host}: hardware {site.hosts[host].hardware} lists the module(s) "
        f"{', '.join(missing)}; fundament.linux.dkms_module.dkms_module_packages has no "
        "row for it") if missing else modules}


# --- fundament.virt ---------------------------------------------------------------------


def guests_on(site: Site, node: str, kind: str) -> list[str]:
    """The guests of that kind placed on the node, in vmid order."""
    # A router VM is an appliance by kind and a VM to its node.
    kinds = (kind, "appliance") if kind == "vm" else (kind,)
    found = [h for h in site.hosts.values()
             if h.kind in kinds and h.placement and h.placement.parent == node]
    return [h.name for h in sorted(found, key=lambda h: h.placement.vmid)]


def _bridge_row(iface: Any, ports: list[str], mac: str | None, rec: Any,
                gw: tuple[str | None, str | None], extra_routes: list[dict[str, str]],
                ra: bool, linkdown: bool) -> dict[str, Any]:
    return {"name": iface.name, "ports": ports, "mac": (mac or "").lower(),
            "mtu": iface.mtu or 0, "cidr": rec.cidr if rec else "",
            "cidr6": (rec.cidr6 or "") if rec else "", "gateway": gw[0] or "",
            "gateway6": gw[1] or "", "routes": extra_routes, "accept_ra": ra,
            "linkdown": linkdown}


def proxmox_network(site: Site, host: str) -> dict[str, Any]:
    """The rows /etc/network/interfaces is rendered from: ports, bonds, vlans, bridges and
    the leasing ports, each in declared order. A radio gets none: on a node with a roaming
    uplink iwd joins it. There the default route's bridge is `linkdown`: its routes are
    ignored without carrier, so the uplink's default route takes over; `away`, the bridge's
    port is left out, so networkd leases on it."""
    h = require_host(site, host)
    released = released_port(site, host)
    addrs = {a.interface: a for a in reversed(host_addresses(site_addresses(site), host))}
    default = default_route(site, host)
    ra = accept_ra(site, host)
    ifaces = h.interfaces or ()
    declared = [(r.prefix, r.gateway) for r in routes(site, host)]

    def routed(rec: Any) -> list[dict[str, str]]:
        if rec is None:
            return []
        net = ipaddress.ip_interface(rec.cidr).network
        return [{"prefix": p, "gateway": g} for p, g in declared
                if ipaddress.ip_address(g) in net]

    def gw(name: str) -> tuple[str | None, str | None]:
        if default is None or default.interface != name:
            return None, None
        return gateway(site, default.segment)

    plain = [i for i in ifaces if i.type == "ethernet" and i.name != BMC_INTERFACE
             and not (i.match or {}).get("wireless") and i.name != released]
    by_name = {i.name: i for i in ifaces}

    def bridge_mac(iface: Any) -> str | None:
        # `mac_from` pins the bridge to a port beneath it (the load checked it).
        return by_name[iface.mac_from].mac if iface.mac_from else iface.mac

    return {
        "ports": [{"name": i.name, "mtu": i.mtu or 0,
                   "cidr": addrs[i.name].cidr if i.name in addrs else ""}
                  for i in plain if not i.dhcp],
        "leases": [i.name for i in plain if i.dhcp],
        "bonds": [{"name": i.name, "members": list(i.members), "mode": i.mode or "",
                   "primary": i.primary or ""} for i in ifaces if i.type == "bond"],
        "vlans": [{"name": i.name, "raw": i.parent or ""} for i in ifaces if i.type == "vlan"],
        "bridges": [_bridge_row(i, [p.name for p in ifaces
                                    if p.bridge == i.name and p.name != released],
                                bridge_mac(i), addrs.get(i.name), gw(i.name),
                                routed(addrs.get(i.name)), i.name in ra,
                                h.roaming_uplink is not None and default is not None
                                and default.interface == i.name)
                    for i in ifaces if i.type == "bridge"],
    }


def _node_nat(site: Site, host: str) -> dict[str, list[dict[str, Any]]]:
    """Masquerades and forwards of the node, each forward with whether the node translates it
    (`masquerade.forwarded_as`). A masquerade without a default route leaves by whatever is
    not its own bridge."""
    own = {a.segment: a.interface for a in host_addresses(site_addresses(site), host)}
    masquerade, forwards = [], []
    for row in nat(site, host):
        if row.kind == "masquerade":
            masquerade.append({"source": row.source,
                               "out_interface": row.out_interface or f"!{own[row.segment]}",
                               "comment": f"fundament egress {row.segment}"})
        else:
            # One rule per source; none: from anywhere.
            forwards += [{"source": source, "address": row.address, "proto": row.proto,
                          "port": row.port, "to_address": row.to_address,
                          "to_port": row.to_port, "comment": f"fundament forward {row.service}",
                          "translate": row.translated is not None}
                         for source in row.sources or ("",)]
    return {"masquerade": masquerade, "forwards": forwards}


def _node_resolver(site: Site, host: str) -> dict[str, Any]:
    """The node's resolver file: its servers, search list and owner. The servers are those of
    `node_resolvers` (the site's own resolver first where the node serves or is handed one, then
    the network's), on a rented VM too: the provider's resolver does not know the site's names.
    A list that holds loopback alone is refused: Unbound starts in phase service and the phases
    before it need a resolver that answers."""
    rec = fqdn_attachment(site, host)
    servers = list(node_resolvers(site, host))
    return {
        "proxmox_dns_servers": Refusal(
            f"host {host}: the node's resolver file would name only loopback, and Unbound is not "
            "running before phase service; the host's network hands out no resolver of the site "
            "or of the world (the `upstreams` of its dns service)")
        if servers and all(ipaddress.ip_address(s).is_loopback for s in servers) else servers,
        "proxmox_resolver_owner": resolver_owner(site, host),
        "proxmox_dns_search": list(search_list(site, rec.segment)) if rec else [],
    }


def _hub_node(site: Site, host: str) -> bool:
    """Whether the Proxmox node is a cloud hub, whose firewall is the hub's raw iptables."""
    from .profile_table import runs_row  # profile_table imports the catalogue, which imports us

    return runs_row(site, host, HUB_FIREWALL)


def _hub_bridge(site: Site, host: str) -> dict[str, str] | Refusal:
    """The bridge a cloud hub's guests sit on where the node's interfaces file is not the
    role's (a provider VM's network is its provider's): a drop-in carries it. Empty where the
    role renders the whole file, which holds the bridge; refused where a hub has none."""
    if not _hub_node(site, host):
        return {}
    found = hub_guest_bridge(site, host)
    if found is None:
        return Refusal(f"host {host}: a cloud hub that is a Proxmox node holds a bridge on a "
                       "segment of role backend, its guests' only way out")
    return {} if site.hosts[host].network_managed else {"name": found.interface,
                                                          "cidr": found.cidr}


def bind_proxmox(site: Site, host: str) -> dict[str, Any]:
    """The node's network rows, resolver, passthrough devices, pool properties, NAT, the
    guests a hand starts after unlocking a pool, HA, the kit's prefix, the nfs-server mask."""
    h = require_host(site, host)
    cluster = next((c for c in site.virt.clusters.values() if host in c.members), None)
    late = prompt_guests(site, host)
    guests = guests_on(site, host, "container") + guests_on(site, host, "vm")
    # home-fix-a2: the MAC `pvenode wakeonlan` sends to: the port boot sets wake-on-LAN on.
    port, _ = wol_port(site, host)
    mac = next((i.mac for i in h.interfaces or () if i.name == port and i.mac), "")
    return {
        "proxmox_network_managed": h.network_managed,
        "proxmox_wakeonlan_mac": mac.lower(),
        "proxmox_network": proxmox_network(site, host),
        **_node_resolver(site, host),
        "proxmox_ha_off": cluster is None or not cluster.ha,
        "proxmox_passthrough": list(h.passthrough),
        "proxmox_pool_properties": {p.zpool: dict(p.properties) for p in pools_on(site, host)
                                    if p.properties},
        "proxmox_nat": _node_nat(site, host),
        "proxmox_nat_persist_whole": _hub_node(site, host),
        "proxmox_guest_bridge": _hub_bridge(site, host),
        "proxmox_unlock": {
            "pools": [p.zpool for p in pools_on(site, host) if p.key == "prompt"],
            "containers": [site.hosts[g].placement.vmid for g in late
                           if site.hosts[g].kind == "container"],
            "vms": [site.hosts[g].placement.vmid for g in late if site.hosts[g].kind == "vm"]},
        # A kernel nfsd in a guest shares the node's kernel: the node's must not bind :2049.
        "proxmox_mask_nfs_server": any(shares_on(site, g, "nfs") for g in guests),
        "proxmox_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        # The key of a node that states a subscription; none: the free repositories.
        "proxmox_subscription_key": Lookup(f"host/{host}/proxmox-subscription")
                                    if h.subscription else "",
    }


def bind_proxmox_install(site: Site, host: str) -> dict[str, Any]:
    """The node's name, which is the host's own: Proxmox names a node by its hostname, and the
    hosts line mapping that name to the model's address is base's (`base_hosts_loopback` is
    false on a hypervisor). A subscription leaves the repository to the baseline, which holds
    the enterprise one. The address of that line is bound too, as base binds it: a dry run of a
    fresh host cannot read it from the host, where base's line is only simulated."""
    h = require_host(site, host)
    loopback = _level_value(site, host, "fundament.linux.base.base_hosts_loopback")
    return {"proxmox_install_node_name": host, "proxmox_install_subscription": h.subscription,
            "proxmox_install_hosts_address": "" if loopback else hosts_address(site, host)}


def bind_container_state_datasets(site: Site, host: str) -> dict[str, Any]:
    """The node's datasets, parents first, and the Proxmox storages it is a node of. A home's
    stated row is the homes role's to create, which sets its refquota with it; a received one
    stays here."""
    require_host(site, host)
    made = {h.dataset for h in homes(site) if not h.received}
    return {
        "container_state_datasets_entries": {
            zfs_dataset(site, d.name).name: {"properties": dataset_properties(site, d.name),
                                             "received": d.received}
            for d in datasets_on(site, host) if d.name not in made},
        "container_state_datasets_storages": {
            s.name: {"type": s.type, "backing": s.backing, "nodes": list(s.nodes)}
            for s in site.virt.storages.values() if host in s.nodes},
    }


def _link_address(site: Site, host: str, segment: str) -> str:
    rec = next((a for a in host_addresses(site_addresses(site), host) if a.segment == segment),
               None)
    if rec is None:
        raise ModelError([f"host {host}: no address on segment {segment}"])
    return rec.address


def _host_key_line(site: Site, host: str) -> str | Refusal:
    """The `<type> <key>` of a host's SSH host key, for a known_hosts line."""
    line = site.host_key_public.get(host)
    if line is None:
        return Refusal(host_key_missing(site, host))
    return " ".join(line.split()[:2])


def _slot_key(site: Site, host: str) -> str | None:
    """The `ssh-ed25519 <key>` of the host's ssh-host-key slot, the one key
    `ssh_host_key` makes it present; None where the site holds no such half."""
    half = _host_key_line(site, host)
    if isinstance(half, Refusal) or not half.startswith("ssh-ed25519 "):
        return None
    return half


def bind_proxmox_cluster(site: Site, host: str) -> dict[str, Any]:
    """The cluster the node is a member of: its name, whether this node creates
    it (the master) or joins the master at its link address, every member's link address
    (the names must resolve to them), root's cluster identity (private half a lookup, public
    half from the site), the host keys the join and the quorum setup trust, the quorum
    device's link address on the master, and the HA switch."""
    require_host(site, host)
    cluster = cluster_of(site, host)
    if cluster is None:
        raise ModelError([f"host {host}: member of no cluster of virt.yml"])
    create = host == cluster.master
    members = {m: _link_address(site, m, cluster.link) for m in cluster.members}
    public = site.cluster_keys.get(host) or Refusal(
        f"host {host}: {public_file(site, f'host/{host}/cluster-key')} is missing; "
        f"`fundament secret init{site_option(site)} host/{host}/cluster-key` writes it; commit "
        "the file")
    known: dict[str, Any] = {}
    quorum = ("" if cluster.quorum_device is None
              else _link_address(site, cluster.quorum_device, cluster.link))
    if not create:
        known[members[cluster.master]] = _host_key_line(site, cluster.master)
    elif quorum:
        known[quorum] = _host_key_line(site, cluster.quorum_device)
    refused = next((v for v in known.values() if isinstance(v, Refusal)), None)
    return {
        "proxmox_cluster_name": cluster.cluster_name or cluster.name,
        "proxmox_cluster_create": create,
        "proxmox_cluster_link_address": members[host],
        "proxmox_cluster_master_address": members[cluster.master],
        "proxmox_cluster_members": members,
        "proxmox_cluster_key_ref": f"host/{host}/cluster-key",
        "proxmox_cluster_key_public": public,
        "proxmox_cluster_known_hosts": refused if refused is not None else known,
        "proxmox_cluster_quorum_device": quorum,  # every member installs the client
        "proxmox_cluster_ha": cluster.ha,
    }


NODE_ENABLE = f"{NODE_FIREWALL}.proxmox_firewall_enable"
_PVE_ACTIONS = {"allow": "ACCEPT", "deny": "DROP", "reject": "REJECT"}
_PVE_PROTOS = {"icmpv6": "ipv6-icmp"}  # /etc/protocols, which pve-firewall checks against
_PVE_SOURCE_MAX = 512  # pve-firewall's longest -source value


def _source_lists(sources: tuple[str, ...]) -> list[str]:
    """The sources as comma lists no longer than pve-firewall takes, in order."""
    out: list[str] = []
    for source in sources:
        if out and len(out[-1]) + 1 + len(source) <= _PVE_SOURCE_MAX:
            out[-1] += f",{source}"
        else:
            out.append(source)
    return out


def node_firewall_rules(site: Site, host: str) -> list[dict[str, Any]]:
    """The node's inbound rules as host.fw lines take them, in the order of `host_rules`
    (deny before allow): one per rule, so one per address family, and one per ICMP type; the
    sources as a comma list (split where it grows past pve-firewall's limit). Every rule
    holds on every address of the node, as ufw_base's do; ICMP renders, since pve-firewall,
    unlike ufw, admits no echo by itself."""
    require_host(site, host)
    out = []
    for rule in host_rules(site, host):
        dport = "" if rule.ports is None else str(rule.ports).replace("-", ":")
        for source in _source_lists(rule.sources):
            for kind in rule.icmp_types or ("",):
                out.append({"action": _PVE_ACTIONS[rule.action], "iface": rule.interface or "",
                            "source": source, "dport": dport, "icmp_type": kind,
                            "proto": "" if rule.proto == "any" else _PVE_PROTOS.get(
                                rule.proto, rule.proto),
                            "log": rule.log, "flow": rule.flow})
    return out


def _guest_rows(rule: Any, action: str, dests: tuple[str, ...], log: bool) -> list[dict[str, Any]]:
    dport = "" if rule.ports is None else str(rule.ports).replace("-", ":")
    return [{"action": action, "source": source, "dest": dest, "dport": dport,
             "proto": "" if rule.proto == "any" else _PVE_PROTOS.get(rule.proto, rule.proto),
             "icmp_type": kind, "log": log, "flow": rule.flow}
            for source in _source_lists(rule.sources) for dest in _source_lists(dests) or [""]
            for kind in rule.icmp_types or ("",)]


def guest_fence_rows(site: Site, guest: str) -> list[dict[str, Any]] | Refusal:
    """The OUT rows of a fenced guest's file, one per rule of `flows_from` (per address family,
    per ICMP type, the lists cut where pve-firewall stops taking them). pve-firewall takes the
    first rule that matches, so a rule that excludes the site's prefixes (an internet allow) is
    two: a DROP of those prefixes on the same protocol and ports, then the allow without a
    destination, and it comes after every rule that names its own destinations, else the DROP
    would shadow a flow to a site host on the same port. A deny toward the internet has no
    form: the file's policy drops it already, and a DROP of "everything but the site" cannot be
    said."""
    plain, wide = [], []
    for rule in flows_from(site, guest):
        if rule.exclude and rule.action != "allow":
            return Refusal(
                f"host {guest}: flow {rule.flow} denies the internet; a fenced guest's file has "
                "no form for it (its policy already drops what no flow allows): delete the flow "
                "or narrow the allow it was meant to cut")
        (wide if rule.exclude else plain).append(rule)
    out = [r for rule in plain
           for r in _guest_rows(rule, _PVE_ACTIONS[rule.action], rule.destinations, rule.log)]
    for rule in wide:
        out += _guest_rows(rule, "DROP", rule.exclude, False)
        out += _guest_rows(rule, "ACCEPT", (), rule.log)
    return out


def _fenced_guests(site: Site, node: str) -> tuple[list[dict[str, Any]], list[str]]:
    """The guests of the node whose file it writes (vmid, name, OUT rows), and the vmids of its
    other guests: a file of the product's for one of those is a fence taken off, which the role
    removes."""
    from .firewalls import fenced_guest  # firewalls imports the profile table, which imports us

    fenced, rest = [], []
    for name in (*guests_on(site, node, "container"), *guests_on(site, node, "vm")):
        vmid = guest(site, name).vmid
        if fenced_guest(site, name):
            fenced.append({"name": name, "vmid": vmid, "rules": guest_fence_rows(site, name)})
        else:
            rest.append(str(vmid))
    return sorted(fenced, key=lambda g: g["vmid"]), sorted(rest)


def _datacenter(site: Site, host: str) -> bool | Refusal:
    """Whether the node's switch reaches the datacenter level; cluster.fw is one file for every
    member, so a cluster whose members' switches disagree on it is refused."""
    from .profile_table import level_values  # profile_table imports the catalogue, which imports us

    cluster = cluster_of(site, host)
    on: dict[str, bool] = {}
    for node in cluster.members if cluster is not None else (host,):
        found = level_values(site, node)[0].get(NODE_ENABLE)
        if found is not None:
            on[node] = found.value != "none"
    if len(set(on.values())) > 1:
        return Refusal(
            f"host {host}: cluster {cluster.name} has one datacenter firewall (cluster.fw) and "
            f"{NODE_ENABLE} switches it on at {', '.join(n for n in sorted(on) if on[n])} and "
            f"leaves it off at {', '.join(n for n in sorted(on) if not on[n])}; give every "
            "member datacenter or node, or every member none")
    return on.get(host, False)


def bind_proxmox_firewall(site: Site, host: str) -> dict[str, Any]:
    """The node's rules (`node_firewall_rules`), the management IP set (the controller's and
    the admin sources' prefixes), the network Proxmox should detect as the node's
    local_network (the segment its names resolve on: `names_attachment`), whether the
    datacenter firewall is on (`_datacenter`), and the guests whose outbound fence it writes
    (`_fenced_guests`)."""
    from .profile_table import level_values  # profile_table imports the catalogue, which imports us

    require_host(site, host)
    rec = names_attachment(site, host)
    controller = [str(s.network) for s in (ref_sources(site, site.info.controller)
                                           if site.info.controller is not None else ())]
    level = level_values(site, host)[0].get(NODE_ENABLE)
    hub = _hub_node(site, host) and level is not None and level.value != "none"
    fenced, unfenced = _fenced_guests(site, host)
    # A Refusal inside a guest's rows would reach the projection as a defect with no reason: the
    # first one is the value of the option, so it is a finding.
    refused = next((g["rules"] for g in fenced if isinstance(g["rules"], Refusal)), None)
    return {
        "proxmox_firewall_rules": Refusal(
            f"host {host}: a cloud hub's firewall is the hub's raw iptables, which stands before "
            f"Proxmox's packages and has the IPsec policy match, and {NODE_ENABLE} is "
            f"{level.value}; leave it at none") if hub else node_firewall_rules(site, host),
        "proxmox_firewall_management": list(dict.fromkeys(controller + admin_sources(site))),
        "proxmox_firewall_local_network": str(site.segments[rec.segment].prefix)
        if rec is not None else Refusal(
            f"host {host}: no attachment on the segment its names resolve on (its cluster's "
            "link, else a zoned one); Proxmox takes its local_network from there"),
        "proxmox_firewall_datacenter": _datacenter(site, host),
        "proxmox_firewall_guests": refused if refused is not None else fenced,
        "proxmox_firewall_unfenced": unfenced,
    }


def bind_proxmox_backup_job(site: Site, host: str) -> dict[str, Any]:
    """The vzdump jobs this node holds (the datacenter's, on a cluster's master)
    and the NFS storages they dump to, as the tool's own configuration takes them: the
    share's server on a segment the nodes reach, its export, the content, the nodes, and
    the retention as prune-backups; per job the guest selection as vmids."""
    require_host(site, host)
    addrs = site_addresses(site)
    jobs: dict[str, Any] = {}
    storages: dict[str, Any] = {}
    for job in site.virt.guest_backups.values():
        if job.host != host:
            continue
        nodes = list(backup_nodes(site, job.name))
        guests = {h.name: h.placement.vmid for h in site.hosts.values()
                  if h.placement is not None and h.placement.parent in nodes}
        prune = ",".join(f"keep-{k}={job.keep[k]}" for k in BACKUP_KEEP if k in job.keep)
        if job.guests == "all":
            vmids, exclude = [], sorted({guests[g] for g in job.exclude} | set(job.exclude_ids))
        else:
            wanted = set(job.hosts) | {g for g in guests
                                       if classes_of(site, g) & set(job.classes)}
            vmids, exclude = sorted(guests[g] for g in wanted if g in guests), []
        share = site.storage.shares.get(job.storage)
        if share is not None:
            svc = site.services[share.service]
            server = svc.provider_host or ""
            held = {a.segment for a in host_addresses(addrs, server)}
            # The segment every node shares with the server, the first in the service's order.
            segment = next((seg for seg in endpoint_segments(addrs, svc.endpoints[0], server)
                            if seg in held and all(
                                any(a.segment == seg for a in host_addresses(addrs, n))
                                for n in nodes)), None)
            if segment is None:
                raise ModelError([f"guest backup {job.name}: no segment both {server} and "
                                  f"every node holds"])
            # The address, never the name: PVE takes a storage as mounted only when the
            # mount table's source is `<server>:<export>`, and an NFSv4 mount records the
            # address, so a named server stays inactive while mounted.
            storages[job.storage] = {
                "server": _link_address(site, server, segment),
                "export": share.export, "content": list(job.content), "nodes": nodes,
                "prune": prune}
        jobs[job.name] = {
            "storage": job.storage, "schedule": job.schedule, "mode": job.mode,
            "compress": job.compress, "prune": prune, "all": job.guests == "all",
            "vmids": vmids, "exclude": exclude, "mailto": job.mail or "",
            "bwlimit": job.bandwidth or 0}
    return {"proxmox_backup_job_jobs": jobs, "proxmox_backup_job_storages": storages}


def _mac(nic: Nic) -> str:
    """The interface's MAC; where none is pinned one derived from the address, so a rebuilt
    guest keeps its reservation: locally administered, then the IPv4 octets."""
    if nic.mac:
        return nic.mac.lower()
    octets = nic.cidr.split("/")[0].split(".")
    return "02:00:" + ":".join(f"{int(o):02x}" for o in octets)


# The node's kernel modules per tunnel type a container dials. IPsec in a container
# is nobody's use yet: it names no module and the container's own stack is on its own.
TUNNEL_MODULES = {"wireguard": ("wireguard",)}


def _nics(site: Site, spec: GuestSpec) -> list[dict[str, Any]]:
    """One row per interface in declared order; only the default route's carries a gateway."""
    default = default_route(site, spec.name)
    rows: dict[str, dict[str, Any]] = {}
    for nic in spec.nics:
        carries = default is not None and default.segment == nic.segment
        rows.setdefault(nic.interface, {
            "interface": nic.interface, "bridge": nic.bridge, "cidr": nic.cidr,
            "cidr6": nic.cidr6 or "", "gateway": (nic.gateway or "") if carries else "",
            "gateway6": (gateway(site, nic.segment)[1] or "") if carries else "",
            "mac": _mac(nic)})
    return list(rows.values())


def _guest_common(site: Site, name: str, spec: GuestSpec) -> dict[str, Any]:
    from .firewalls import fenced_guest  # firewalls imports the profile table, which imports us

    rec = fqdn_attachment(site, name)
    search = list(search_list(site, rec.segment)) if rec else []
    fenced = fenced_guest(site, name)
    return {
        "name": name, "vmid": spec.vmid, "memory": spec.memory or 0, "vcpus": spec.vcpus or 0,
        "disk": spec.disk or 0, "swap": spec.swap, "onboot": spec.onboot,
        "startup": spec.startup or {}, "storage": spec.storage or "",
        # Every NIC of a fenced guest carries the flag: one without it bypasses the guest file.
        "fenced": fenced, "nics": [{**n, "firewall": fenced} for n in _nics(site, spec)],
        "nameservers": list(resolvers(site, name)), "search": search,
        "resolver_owner": resolver_owner(site, name),
    }


def _image(spec: GuestSpec) -> dict[str, Any]:
    image = spec.image
    if image is None:
        return {}
    return {"name": image.name, "kind": image.kind, "source": image.source,
            "sha256": image.sha256 or "", "cloud_init": image.cloud_init,
            "ostype": image.ostype or "", "os": image.os or ""}


def _ufw_rules(site: Site, host: str) -> list[dict[str, Any]]:
    """The guest's inbound rule set, one row per source; ICMP is ufw's own before.rules."""
    out = []
    for rule in host_rules(site, host):
        if rule.proto in ("icmp", "icmpv6") or rule.broadcast:
            continue
        port = "" if rule.ports is None else str(rule.ports.first) \
            if rule.ports.first == rule.ports.last else f"{rule.ports.first}:{rule.ports.last}"
        out += [{"rule": rule.action, "from": src, "port": port,
                 "proto": "" if rule.proto == "any" else rule.proto,
                 "interface": rule.interface or ""} for src in rule.sources]
    return out


def _automation_key(site: Site, host: str, role: str) -> Any:
    return site.automation_public or Refusal(
        f"host {host}: {public_file(site, AUTOMATION_KEY)} is missing; {role} bootstraps its "
        "guests with the "
        "automation key's public half")


def _mount_rows(spec: GuestSpec) -> list[dict[str, Any]]:
    rows = []
    for m in spec.mounts:
        src = f"{m.host_path}/{m.subdir}" if m.subdir else m.host_path
        rows.append({"src": src, "dest": m.path, "ro": m.ro, "shift": m.shift,
                     # A dataset's own mountpoint must be the dataset: a directory made here
                     # would hide a missing one. Any other source no dataset owns.
                     "ensure": bool(m.subdir) or not m.source.startswith("dataset "),
                     # The number is the role's to keep from the live config; a row
                     # carries one only where the site pins it.
                     **({"slot": m.slot} if m.slot is not None else {}),
                     **({"home": True} if m.home else {})})
    return rows


def _root_host_uid(spec: GuestSpec) -> int:
    """The host uid the guest's root is: LXC maps container uid 0 to the base of the range, or
    through the idmap row that covers it where the site states the map."""
    for kind, inside, outside, count in spec.options["idmap"]:
        if kind.startswith("u") and inside <= 0 < inside + count:
            return outside - inside
    return PVE_ID_BASE


def _volume_owners(spec: GuestSpec, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A directory of a LUKS volume handed to an unprivileged container as `shift` is owned by
    the guest's root on the node: a bind mount shifts nothing under `pct` (Incus' `shift=true`
    does), so the guest's own root would find it owned by nobody."""
    if not spec.options["unprivileged"]:
        return rows
    volume_dests = {m.path for m in spec.mounts if m.source.startswith("volume ")}
    uid = _root_host_uid(spec)
    return [{**r, "owner": uid} if r["shift"] and r["dest"] in volume_dests else r for r in rows]


def _birth_keys(site: Site, node: str) -> dict[str, dict[str, str]]:
    """ws-8ug: per container the node creates, the ref (a pointer resolved) and the committed
    Ed25519 half of its ssh-host-key slot, which the node places at the guest's birth. None for
    a guest whose half the site does not hold: it is born with its own key and takes the
    slot's at its own converge (`ssh_host_key`)."""
    from .secret_slots import guest_host_keys

    out = {}
    for name, key in guest_host_keys(site, node).items():
        if half := _slot_key(site, name):
            out[name] = {"ref": key.ref, "public": half}
    return out


# Where Proxmox's own `local` storage keeps its templates, and the directory under a dir
# storage's path that holds them (pve-storage, Plugin.pm: vztmpl => 'template/cache').
LOCAL_TEMPLATE_DIR = "/var/lib/vz/template/cache"
TEMPLATE_SUBDIR = "template/cache"


def _template_dir(site: Site, host: str) -> str | Refusal:
    """The directory `pveam` caches templates in on the storage the level names: the node's
    `local` where virt.yml states no such storage, else a dir storage's path. Any other storage
    is one the model cannot place."""
    name = _level_value(site, host, "fundament.virt.lxc_container.lxc_container_template_storage")
    store = site.virt.storages.get(name)
    if store is None:
        return LOCAL_TEMPLATE_DIR if name == "local" else Refusal(
            f"host {host}: lxc_container_template_storage {name} is no storage of virt.yml; "
            "state it there as a dir storage, or leave the default `local`")
    if store.type != "dir" or host not in store.nodes:
        return Refusal(f"host {host}: lxc_container_template_storage {name} is "
                       + ("not a node of it" if store.type == "dir" else f"a {store.type} storage")
                       + "; templates are cached on a dir storage of this node (`pveam` needs "
                       "the template content)")
    return f"{store.backing.rstrip('/')}/{TEMPLATE_SUBDIR}"


def _imageless(site: Site, host: str) -> Refusal | None:
    """The node's containers that state no image and get none from their OS: a site whose later
    hosts are not finished loads, and the role would fail in its template task on them."""
    names = [n for n in guests_on(site, host, "container") if guest(site, n).image is None]
    if not names:
        return None
    return Refusal(f"host {host}: container {', '.join(names)} has no image; state one of "
                   "virt.yml's images in its placement (`image:`), or give the host an os and "
                   "a managed class so the one image of that os is taken")


def bind_lxc_container(site: Site, host: str) -> dict[str, Any]:
    """The node's containers as `pct` creates them, each with the host key it is born with
    where the site holds its half, the automation key, and the kernel modules their tunnels
    need: a container may create a tunnel interface but not load a module (sys_module is
    dropped), so the node holds it."""
    require_host(site, host)
    born = _birth_keys(site, host)
    guests = {}
    modules: set[str] = set()
    for name in guests_on(site, host, "container"):
        spec = guest(site, name)
        modules.update(m for t in spec.tunnels for m in TUNNEL_MODULES.get(t, ()))
        guests[name] = {
            **_guest_common(site, name, spec),
            # The config's hostname, dotted where the model has an FQDN: pct writes
            # its first label to /etc/hostname and `<net0 address> <fqdn> <label>` into its
            # section of /etc/hosts at every start (pve-container Setup/Base.pm).
            "hostname": host_name_fqdn(site, name) or name,
            "image": _image(spec),
            "os_family": os_like(site, name) or "debian",
            "unprivileged": spec.options["unprivileged"],
            # A bare feature is pct's boolean; none is the source's nesting, which systemd
            # in a guest needs.
            "features": [f if "=" in f else f"{f}=1" for f in spec.options["features"]]
            or ["nesting=1"],
            "devices": list(spec.options["devices"]),
            "idmap": [{"type": t, "inside": i, "outside": o, "count": n}
                      for t, i, o, n in spec.options["idmap"]],
            "mounts": _volume_owners(spec, _mount_rows(spec)),
            "received": sorted(
                {zfs_dataset(site, d.name).name for d in site.storage.datasets.values()
                 if d.received and any(r.host == name for r in d.mounts)}
                | {homes_zfs_name(site, h) for h, r in derived_mounts(site)
                   if h.received and r.host == name}),
            "firewall": _ufw_rules(site, name),
            # The node starts it only when it creates it, and never stops it.
            "operator_run": spec.operator_run,
            "host_key": born.get(name, {}),
        }
    return {"lxc_container_guests": _imageless(site, host) or guests,
            "lxc_container_automation_key": _automation_key(site, host, "lxc_container"),
            "lxc_container_modules": sorted(modules),
            "lxc_container_template_dir": _template_dir(site, host)}


def bind_proxmox_vm(site: Site, host: str) -> dict[str, Any]:
    """The node's VMs as `qm` creates them, the automation key for their seeds."""
    require_host(site, host)
    guests = {}
    for name in guests_on(site, host, "vm"):
        spec = guest(site, name)
        vm = spec.options
        guests[name] = {
            **_guest_common(site, name, spec),
            "image": _image(spec),
            "efi_storage": spec.efi_storage or spec.storage or "",
            "bios": "ovmf" if vm["firmware"] == "efi" else "seabios",
            "secure_boot": vm["secure_boot"], "machine": vm["machine"], "cpu": vm["cpu"],
            "cpu_affinity": vm["cpu_affinity"] or "", "balloon": vm["balloon"],
            "agent": vm["agent"], "serial": vm["serial"], "pci": list(vm["pci"]),
            "pci_primary": vm["pci_primary"] or "", "usb": list(vm["usb"]),
            # FreeBSD's root group: the seed's key file is owned by it.
            "root_group": "wheel" if os_like(site, name) == "freebsd" else "root",
        }
    return {"proxmox_vm_guests": guests,
            "proxmox_vm_automation_key": _automation_key(site, host, "proxmox_vm")}


def bind_incus_host(site: Site, host: str) -> dict[str, Any]:
    """The bridge its guests sit on (the host-only segment it gateways, IPv4 and NAT), and the
    forwards through it that admit only some sources, each with its IPv4 prefixes."""
    require_host(site, host)
    found = incus_bridge(site, host)
    bridge: Any = {"name": found.interface, "ipv4": found.cidr} if found else \
        Refusal(f"host {host}: an Incus host holds a bridge on a segment of role backend, its "
                "guests' only way out")
    return {
        "incus_host_bridge": bridge,
        "incus_host_forward_limits": [
            {"address": r.address, "proto": r.proto, "port": r.port, "sources": list(r.sources)}
            for r in nat(site, host) if r.kind == "dnat" and r.sources],
    }


def _volume_units(site: Site, host: str) -> dict[str, list[str]]:
    """The systemd unit that starts a guest, to the volume mounts it binds. A Proxmox node starts
    each container as its own unit, so one guest waits for its volume and the rest do not; Incus
    starts every instance from its one daemon, so the daemon waits."""
    incus = "incus-host" in site.hosts[host].classes
    units: dict[str, set[str]] = {}
    for name in guests_on(site, host, "container"):
        spec = guest(site, name)
        mounts = {m.host_path for m in spec.mounts if m.source.startswith("volume ")}
        if mounts:
            unit = "incus.service" if incus else f"pve-container@{spec.vmid}.service"
            units.setdefault(unit, set()).update(mounts)
    return {unit: sorted(mounts) for unit, mounts in units.items()}


def bind_guest_volumes(site: Site, host: str) -> dict[str, Any]:
    """The host's LUKS volumes with their slots (refs: only the volume block resolves them) and
    the directories each hands to guests: one binding for the Proxmox node and the Incus host.
    Also the units that start the guests, each with the mounts it must not start without."""
    require_host(site, host)
    return {"guest_volumes_volumes": {
        v.name: {"mount": v.mount, "size": v.size, "device": v.device or "",
                 "slot": f"host/{host}/luks-{v.name}",
                 "subdirs": sorted({r.subdir for r in v.mounts if r.subdir})}
        for v in volumes_on(site, host)},
        "guest_volumes_units": _volume_units(site, host)}


def bind_incus_container(site: Site, host: str) -> dict[str, Any]:
    """The host's containers as `incus` creates them, each with the host key it is born with
    where the site holds its half; a forward through the host is a proxy device with nat=true,
    so the guest sees the client's own address."""
    require_host(site, host)
    born = _birth_keys(site, host)
    forwards = [r for r in nat(site, host) if r.kind == "dnat"]
    guests = {}
    for name in guests_on(site, host, "container"):
        spec = guest(site, name)
        nics = _nics(site, spec)
        own = {r.address for r in host_addresses(site_addresses(site), name)}
        guests[name] = {
            **_guest_common(site, name, spec),
            "image": _image(spec),
            "os_family": os_like(site, name) or "debian",
            "unprivileged": spec.options["unprivileged"],
            "bridge": nics[0]["bridge"] if nics else "",
            "mac": nics[0]["mac"] if nics else "",
            "address": nics[0]["cidr"].split("/")[0] if nics else "",
            "mounts": _mount_rows(spec),
            "proxies": [{"listen_address": r.address, "listen_port": r.port, "proto": r.proto,
                         "connect_port": r.to_port} for r in forwards if r.to_address in own],
            "firewall": _ufw_rules(site, name),
            "operator_run": spec.operator_run,  # As in bind_lxc_container
            "host_key": born.get(name, {}),
        }
    return {"incus_container_guests": _imageless(site, host) or guests,
            "incus_container_automation_key": _automation_key(site, host, "incus_container")}
# identity
BUILTIN_GROUP = "builtin"
_HOSTGROUP = "{}-hosts"
_HBAC_RULE = "{}-login"


def _provided(site: Site, host: str, names: list[str], what: str) -> str:
    """The service among `names` that the host provides, for a binding that needs one."""
    for name in names:
        if host in providers(site, name):
            return name
    raise ModelError([f"host {host}: provides no {what} service"])


def _members(site: Site, cls: str | None) -> list[str]:
    """The FQDNs of the realm's members: of one class, or every one."""
    hosts = site.hosts if cls is None else hosts_with_class(site, cls)
    return sorted({name for h in hosts if realm_member(site, h) and (name := realm_name(site, h))})


def _flow_sources(site: Site, host: str, service: str, endpoint: str) -> list[str]:
    """The prefixes the model's flows admit to one endpoint of a service on the host."""
    port = next(e.ports.first for e in site.services[service].endpoints if e.name == endpoint)
    found = {s for r in host_rules(site, host) if r.action == "allow" and r.service == service
             and r.ports is not None and r.ports.first <= port <= r.ports.last
             for s in r.sources}
    return sorted(found)


def _account_row(acct: Any) -> dict[str, Any]:
    """An identity account as the server creates it. Directory users need a first and a
    last name; an account has neither."""
    words = (acct.display or acct.name).split(None, 1)
    return {
        "first": words[0], "last": words[1] if len(words) > 1 else "service account",
        "description": acct.description or acct.display or acct.name, "shell": acct.shell,
        "groups": list(acct.groups), "rbac_role": acct.rbac_role or "",
        "pubkey": acct.pubkey or "",
        "password_ref": f"account/{ref_entity(acct.name)}/password"
        if "password" in acct.auth else "",
        "keytab_ref": f"account/{ref_entity(acct.name)}/keytab" if "keytab" in acct.auth else "",
    }


def _directory_host_keys(site: Site, host: str, own: str | Refusal) -> dict[str, str]:
    """The SSH key each host entry of the directory holds: the realm's members and the
    server itself, whose install published its keys like a join, each by FQDN. A host
    without a slot half is left out: nothing gives its entry another key."""
    named = {name: h for h in sorted(site.hosts)
             if realm_member(site, h) and (name := realm_name(site, h))}
    if not isinstance(own, Refusal):
        named[own] = host
    return {name: key for name, h in sorted(named.items()) if (key := _slot_key(site, h))}


def bind_freeipa_server(site: Site, host: str) -> dict[str, Any]:
    """The realm, the host's name, the policy tables the directory converges, and whether
    this server carries a restored copy, which one attribute decides whole."""
    require_host(site, host)
    info = realm(site)
    name = _provided(site, host, directory_services(site), "directory")
    svc = site.services[name]
    cat = site.catalogue
    where = f"host {host} freeipa_server"
    classes = [c for c in site.identity.access if c != ACCESS_ALL]
    # A grant to a local command account is admin_keys' (unrendered_grants): IPA holds no
    # such user, and a rule naming one fails to bind.
    grants = {n: g for n, g in active_grants(site).items() if not local_grant(site, g)}
    for grant in grants.values():
        classes += [c for c in grant.hosts or () if c not in classes]
    own = _fqdn_or_refusal(site, host, "the directory server")
    return {
        "freeipa_server_realm": info.name,
        "freeipa_server_domain": info.domain,
        "freeipa_server_hostname": own,
        "freeipa_server_names_by_node": names_by_node(site, host),
        "freeipa_server_admin_password": Lookup(f"service/{name}/admin-password"),
        "freeipa_server_dirman_password": Lookup(
            f"service/{name}/directory-manager-password"),
        "freeipa_server_ticket_maxlife": _seconds(info.max_life, f"{where} max_life"),
        "freeipa_server_ticket_maxrenew": _seconds(info.max_renew, f"{where} max_renew"),
        "freeipa_server_auth_types": list(info.auth_types),
        "freeipa_server_default_shell": info.default_shell or "",
        "freeipa_server_restored_copy": bool(svc.params.get("restored_copy")),
        "freeipa_server_hbac_enforced": info.hbac == "enforced",
        "freeipa_server_acme_cert": svc.tls == "acme",
        "freeipa_server_ldaps_sources": _flow_sources(site, host, name, "ldaps")
        and sorted({*_flow_sources(site, host, name, "ldaps"), *own_addresses(site, host)}),
        "freeipa_server_groups": {
            g.name: g.description for g in site.identity.groups.values()
            if g.tier != BUILTIN_GROUP},
        "freeipa_server_cert_profiles": {
            p["id"]: {"description": p["description"],
                      "display_name": p.get("display_name") or p["description"],
                      "eku": str(p["eku"]),
                      "acl": p.get("acl") or f"users_{p['id']}"}
            for p in info.cert_profiles.values()},
        "freeipa_server_members": {
            m: f"host/{h}/{JOIN_PASSWORD_KEY}" for h in sorted(site.hosts)
            if realm_member(site, h) and (m := realm_name(site, h))},
        "freeipa_server_host_keys": _directory_host_keys(site, host, own),
        "freeipa_server_hostgroups": {
            _HOSTGROUP.format(c): {"description": f"The hosts of class {c}",
                                   "hosts": _members(site, c)} for c in classes},
        "freeipa_server_hbac_rules": {
            _HBAC_RULE.format(r.name): {
                "description": f"Who may log in on {r.name}", "groups": list(r.groups),
                "hostgroup": "" if r.hosts is None else _HOSTGROUP.format(r.name)}
            for r in hbac(site)},
        "freeipa_server_grants": {
            g.name: _directory_grant(site, g) | {
                "description": g.description,
                "hostgroups": [_HOSTGROUP.format(c) for c in g.hosts or ()]}
            for g in grants.values()},
        "freeipa_server_role_groups": sorted(
            g.name for g in site.identity.groups.values() if g.tier == "role"),
        "freeipa_server_rbac_roles": sorted(
            (cat.service_types[svc.type].directory or {}).get("roles", ())),
        "freeipa_server_accounts": {
            a.name: _account_row(a) for a in active_accounts(site).values()},
    }


def bind_ipa_group_pubkeys(site: Site, host: str) -> dict[str, Any]:
    """The realm, and each account whose key set is its group's."""
    require_host(site, host)
    info = realm(site)
    name = _provided(site, host, directory_services(site), "directory")
    return {
        "ipa_group_pubkeys_realm": info.name,
        "ipa_group_pubkeys_domain": info.domain,
        "ipa_group_pubkeys_admin_password": Lookup(f"service/{name}/admin-password"),
        "ipa_group_pubkeys_accounts": {
            a.name: standing_groups(site, a.pubkeys_from_group)
            for a in active_accounts(site).values() if a.pubkeys_from_group},
    }


def bind_directory_person(site: Site, host: str) -> dict[str, Any]:
    """The enabled persons as the identity.onboard play creates them in the directory: names,
    mail, uid pin, keys, the profile's groups and the ref of the first password, never its
    value; whether this server carries a restored copy, and the IdP's recovery group."""
    require_host(site, host)
    name = _provided(site, host, directory_services(site), "directory")
    return {
        "directory_person_admin_password": Lookup(f"service/{name}/admin-password"),
        "directory_person_restored_copy": bool(site.services[name].params.get("restored_copy")),
        "directory_person_recovery_group": recovery_group(site) or "",
        "directory_person_persons": {
            p.login: {"first": p.given, "last": p.family, "gecos": p.gecos,
                      "mail": p.mail or f"{p.login}@{site.info.base_domain}",
                      "uid": p.uid or 0, "keys": list(p.keys),
                      "groups": list(person_profile(site, p.login).groups),
                      "password_ref": f"person/{ref_entity(p.login)}/initial-password"}
            for p in persons(site)},
    }


def bind_ipa_cert(site: Site, host: str) -> dict[str, Any]:
    """The server certificates the CA issues; a restored copy issues none."""
    require_host(site, host)
    info = realm(site)
    name = _provided(site, host, directory_services(site), "directory")
    profiles = [p for p in info.cert_profiles.values()]
    restored = bool(site.services[name].params.get("restored_copy"))
    return {
        "ipa_cert_admin_password": Lookup(f"service/{name}/admin-password"),
        "ipa_cert_user_profile": profiles[0]["id"] if profiles else "",
        "ipa_cert_user_eku": str(profiles[0]["eku"]) if profiles else "",
        "ipa_cert_required_groups": standing_groups(site, need)
        if profiles and (need := profiles[0].get("requires_group")) else [],
        "ipa_cert_certificates": {} if restored else {
            c.name: {"cn": c.cn, "ref": f"site/certificate/{c.name}"}
            for c in site.identity.certificates.values()},
    }


def bind_ipa_access_exporter(site: Site, host: str) -> dict[str, Any]:
    """Where the exporter binds, who may scrape it, the groups it watches."""
    require_host(site, host)
    info = realm(site)
    name = _provided(site, host, directory_services(site), "directory")
    stype = site.catalogue.service_types[site.services[name].type]
    bind = next(a.name for a in stype.accounts.values() if a.kind == BIND_KIND)
    base = ",".join(f"dc={label}" for label in info.domain.split("."))
    return {
        "ipa_access_exporter_hostname": _fqdn_or_refusal(site, host, "the directory server"),
        "ipa_access_exporter_base_dn": base,
        "ipa_access_exporter_bind_dn": f"uid={bind},{(stype.directory or {})['users']},{base}",
        "ipa_access_exporter_bind_slot": f"account/{ref_entity(bind)}/password",
        "ipa_access_exporter_groups": watched_groups(site),
        "ipa_access_exporter_allow_from": _flow_sources(site, host, name, "access-metrics"),
        "ipa_access_exporter_kit_prefix": _level_value(
            site, host, f"{HOST_KIT}.host_kit_prefix"),
    }


def _client_row(client: Any) -> dict[str, Any]:
    return {"kind": client.kind, "protocol": client.protocol,
            "confidential": client.confidential, "secret_ref": client.secret_ref or "",
            "redirect_uris": list(client.redirect_uris),
            "web_origins": list(client.web_origins),
            "post_logout_uris": list(client.post_logout_uris),
            "root_url": client.root_url or "", "groups_claim": client.groups_claim,
            "service_account_roles": list(client.service_account_roles),
            "attributes": dict(client.attributes), "saml": client.saml or {}}


def bind_keycloak(site: Site, host: str) -> dict[str, Any]:
    """The issuer's names, the realm's policy from the idp binding, the federation, the
    derived clients and the accounts that never log in through a browser."""
    require_host(site, host)
    svc = idp_service(site)
    if svc is None or host not in providers(site, svc.name):
        raise ModelError([f"host {host}: provides no idp service"])
    params, name = svc.params, svc.name
    where = f"host {host} keycloak"
    issuer, fed = idp_issuer(site), idp_federation(site)
    webauthn = params.get("webauthn") or {}
    brute = params.get("brute_force") or {}
    federation = params.get("federation") or {}
    sessions = params.get("sessions") or {}
    admin = next((p for p in svc.publish if p.listen is not None), None)
    return {
        "keycloak_hostname": urlsplit(issuer.url).hostname,
        "keycloak_hostname_admin": f"https://{admin.names[0]}.{site.info.base_domain}"
        + (f":{admin.port}" if admin.port else "") if admin is not None else "",
        "keycloak_realm": issuer.realm,
        "keycloak_db_password": Lookup(f"service/{name}/db-password"),
        "keycloak_admin_password": Lookup(f"service/{name}/admin-password"),
        "keycloak_bootstrap_admin_password": Lookup(f"service/{name}/bootstrap-password"),
        "keycloak_browser_flow": params["browser_flow"],
        "keycloak_recovery_group": params.get("recovery_group") or "",
        "keycloak_passkey_rp_id": webauthn.get("rp_id") or "",
        "keycloak_passkey_rp_entity_name": webauthn.get("display_name") or issuer.realm,
        "keycloak_passkey_signature_algorithms": list(webauthn.get("algorithms") or ()),
        "keycloak_passkey_user_verification": webauthn.get("user_verification") or "required",
        "keycloak_passkey_attestation_conveyance": webauthn.get("attestation") or "none",
        "keycloak_passkey_resident_key": webauthn.get("resident_key") or "required",
        "keycloak_passkey_attachment": webauthn.get("attachment") or "any",
        "keycloak_sso_session_max_seconds": _seconds(sessions.get("max"), f"{where} max"),
        "keycloak_sso_session_idle_seconds": _seconds(sessions.get("idle"), f"{where} idle"),
        "keycloak_offline_session_max_lifespan_seconds": _seconds(
            params.get("offline_max"), f"{where} offline_max"),
        "keycloak_brute_force_failure_factor": brute.get("max_failures", 10),
        "keycloak_brute_force_permanent_lockout": bool(brute.get("permanent", False)),
        "keycloak_brute_force_wait_increment_seconds": brute.get("wait_increment", 30),
        "keycloak_brute_force_max_failure_wait_seconds": brute.get("max_wait", 300),
        "keycloak_password_policy": params.get("password_policy") or "",
        "keycloak_events_expiration_seconds": (params.get("events") or {}).get(
            "expiry_days", 14) * 86400,
        "keycloak_federation_connection_url": fed.url,
        "keycloak_federation_tls_host": urlsplit(fed.url).hostname,
        "keycloak_federation_tls_port": urlsplit(fed.url).port,
        "keycloak_federation_bind_dn": f"uid={fed.bind_account},{fed.users_dn}",
        "keycloak_federation_bind_credential": Lookup(fed.bind_ref),
        "keycloak_federation_users_dn": fed.users_dn,
        "keycloak_federation_groups_dn": fed.groups_dn,
        "keycloak_federation_full_sync_period": federation.get("full_sync", 60),
        "keycloak_federation_cache_lifespan": federation.get("cache_lifespan", 3600),
        "keycloak_federation_connection_timeout": federation.get("connect_timeout", 5),
        "keycloak_federation_read_timeout": federation.get("read_timeout", 10),
        "keycloak_groups": list(fed.groups),
        "keycloak_clients": {c.id: _client_row(c) for c in idp_clients(site)},
        "keycloak_noninteractive": list(idp_noninteractive(site)),
    }


# fundament.cloud: the tunnel hub's firewall, the node image.
HUB_FIREWALL = "fundament.cloud.cloud_hub_firewall"
FALLBACK_DOOR = "fundament.network.wg_fallback_ssh"


def _hub_estate(site: Site, host: str) -> Any:
    return next((e for e in site.cloud.estates.values()
                 if (a := site.services.get(e.anchor)) is not None and a.provider_host == host),
                None)


def _hub_forwards(site: Site, host: str, tunnel: Any) -> list[dict[str, Any]]:
    """The paths through the hub: the node pool to its destinations; and, on a bridge the hub
    gateways that an appliance's WireGuard peer routes (whole, or one address of it), each
    such guest address from the site's sources its flows admit, as they arrive there
    (`host_rules`). Tunnel to bridge only: the bridge's own prefix is never a source, and the
    reply rides the established rule."""
    paths: dict[str, list[str]] = {
        d: [tunnel.prefix] for d in (tunnel.destinations if tunnel is not None else ())}
    addrs = site_addresses(site)
    own = {f"{a.address}/32" for a in host_addresses(addrs, host) if a.address}
    site4 = [s.prefix for s in site.segments.values() if s.prefix is not None]
    whole = peer_routed_segments(site)
    one = peer_routed_addresses(site)  # a `{host, segment}` entry: that address alone
    ones = {a.segment for a in addrs if a.address and ipaddress.ip_network(a.address) in one}
    for seg in [*whole, *sorted(ones - set(whole))]:
        gate = router(site, addrs, seg)
        if gate is None or gate.owner != host:
            continue
        bridge = site.segments[seg].prefix
        for member in sorted({a.owner for a in addrs if a.segment == seg and a.owner != host}):
            for rule in host_rules(site, member):
                if rule.family != 4 or rule.action != "allow":
                    continue
                sources = [s for s in rule.sources if s not in own and (
                    n := ipaddress.ip_network(s)).version == 4 and not n.overlaps(bridge)
                    and any(n.subnet_of(p) for p in site4 if p.version == 4)]
                for d in rule.destinations:
                    if sources and ipaddress.ip_network(d).subnet_of(bridge) and (
                            seg in whole or ipaddress.ip_network(d) in one):
                        paths.setdefault(d, []).extend(
                            s for s in sources if s not in paths.get(d, ()))
    return [{"dest": d.removesuffix("/32"), "from": paths[d]}
            for d in sorted(paths, key=ipaddress.ip_network)]


def hub_forward_paths(site: Site, host: str) -> list[dict[str, Any]]:
    """The hub's forward chain as its binding renders it (`_hub_forwards`), with the node
    tunnel of the estate it anchors."""
    estate = _hub_estate(site, host)
    return _hub_forwards(site, host, node_tunnel(site, estate.name) if estate else None)


IKEV2_TYPE = "ikev2"


def _listeners(site: Site, host: str, kind: str) -> list[dict[str, Any]]:
    """The IPv4 listeners of the services of a type the host provides, as the flows to them
    state them: protocol, port (none for ESP) and the prefixes that may reach it."""
    mine = {s for s in services_on(site, host) if site.services[s].type == kind}
    rows: dict[tuple[str, str], set[str]] = {}
    for r in host_rules(site, host):
        if r.service in mine and r.action == "allow" and r.family == 4:
            port = "" if r.ports is None else (
                str(r.ports.first) if r.ports.first == r.ports.last
                else f"{r.ports.first}:{r.ports.last}")
            rows.setdefault((r.proto, port), set()).update(r.sources)
    return [{"proto": proto, **({"port": port} if port else {}),
             "from": sorted(sources, key=ipaddress.ip_network)}
            for (proto, port), sources in sorted(rows.items())]


def _resolver_rows(site: Site, host: str) -> list[dict[str, Any]]:
    """Who the flows let ask the host's `dns` services from outside a pool: per address of the
    host (and the interface it is on, which the query arrives by), protocol and port. A pool's
    queries are `responder.pool_flows`', and the address in a pool is theirs alone."""
    from . import responder

    h = site.hosts[host]
    mine = {s for s in services_on(site, host) if is_resolver(site, site.services[s])}
    pools = responder.pools(site, host)
    tunnels = {i.name for i in h.interfaces or () if i.type == "ipsec"}
    on = {f"{a.address}/32": a.interface for a in host_addresses(site_addresses(site), host)
          if a.interface not in tunnels}
    rows: dict[tuple[str, str, str, str], set[str]] = {}
    for r in host_rules(site, host):
        if r.service not in mine or r.action != "allow" or r.family != 4 or r.ports is None:
            continue
        sources = {s for s in r.sources if not responder.in_pool(s, pools)}
        for to in r.destinations:
            if sources and on.get(to):
                port = (str(r.ports.first) if r.ports.first == r.ports.last
                        else f"{r.ports.first}:{r.ports.last}")
                rows.setdefault((on[to], to, r.proto, port), set()).update(sources)
    return [{"interface": interface, "to": to, "proto": proto, "port": port,
             "from": sorted(sources, key=ipaddress.ip_network)}
            for (interface, to, proto, port), sources in sorted(rows.items())]


def _guest_egress(site: Site, host: str) -> list[dict[str, str]] | Refusal:
    """The prefix of the bridge the guests of a Proxmox hub sit on, with the interface the
    host's NAT takes it out by: the only way a guest leaves. An Incus host's own table holds
    that for its bridge; none for a host without guests of its own."""
    bridge = hub_guest_bridge(site, host)
    if bridge is None:
        return []
    rows = [n for n in nat(site, host) if n.kind == "masquerade" and n.segment == bridge.segment]
    if not rows or rows[0].out_interface is None:
        return Refusal(f"host {host}: its guests' segment {bridge.segment} is not masqueraded out "
                       "of a default route; the guests would have no way out")
    return [{"source": rows[0].source, "out_interface": rows[0].out_interface}]


def _management(site: Site, host: str) -> list[dict[str, Any]]:
    """The management ports the model's `pve-management` flows let sources reach on the host:
    protocol, port and the prefixes that may, as `host_rules` states them (IPv4: iptables)."""
    rows: dict[tuple[str, int], set[str]] = {}
    for r in host_rules(site, host):
        if r.origin == PVE_MANAGEMENT and r.action == "allow" and r.family == 4 \
                and r.ports is not None:
            for port in range(r.ports.first, r.ports.last + 1):
                rows.setdefault((r.proto, port), set()).update(r.sources)
    return [{"proto": proto, "port": str(port), "from": sorted(sources, key=ipaddress.ip_network)}
            for (proto, port), sources in sorted(rows.items())]


def bind_cloud_hub_firewall(site: Site, host: str) -> dict[str, Any]:
    """The host's WireGuard listen ports, the interface on its backbone segment, the node pool
    of the estate it anchors, the admin sources, the paths nodes may take through it (the
    tunnel's destinations), who may scrape it, who may ask its resolver, the bridge of its Incus
    guests and what a pool the host terminates reaches on it, and the comment of the fallback door's
    rule, which the role leaves where it stands.
    IPv4 alone: every row is an IPv4 one. The role drops IPv6 whole, as no flow of the model names
    an IPv6 source or destination for the hub: one that did would need the rows below (the
    listeners, the ssh and the resolver's, the forwards) in both families, and the bindings
    that skip a prefix with a colon would bind it."""
    h = require_host(site, host)
    wireguard = [i for i in h.interfaces or () if i.type == "wireguard"]
    ports = [str(i.listen_port) for i in wireguard if i.listen_port]
    # The WireGuard interfaces: a pool the host terminates IKEv2 for is on an `ipsec` interface,
    # which carries none of its traffic; what is decrypted is `responder.pool_flows`'.
    backbone = hub_tunnel_attachment(site, host)
    estate = _hub_estate(site, host)
    tunnel = node_tunnel(site, estate.name) if estate is not None else None
    port = _level_value(site, host, f"{HUB_FIREWALL}.cloud_hub_firewall_metrics_port")
    from . import responder

    pools = responder.pools(site, host)
    sources = {s for r in host_rules(site, host) if r.action == "allow" and r.ports is not None
               and r.proto == "tcp" and r.ports.first <= port <= r.ports.last
               for s in r.sources}
    bridge = incus_bridge(site, host)
    from .profile_table import level_values  # profile_table imports the catalogue, which imports us

    # The rule the fallback door keeps in INPUT is the one thing of the old form that stays where
    # the hub's own chains stand; a host without the door has none.
    door = level_values(site, host)[0].get(f"{FALLBACK_DOOR}.wg_fallback_ssh_comment")
    return {
        "cloud_hub_firewall_door_comment": door.value if door is not None else "",
        "cloud_hub_firewall_resolver": _resolver_rows(site, host),
        "cloud_hub_firewall_guest_egress": _guest_egress(site, host),
        "cloud_hub_firewall_guest_bridge": bridge.interface if bridge else "",
        # Proxmox's firewall service sets the legacy tables at every start, so a host that is to
        # carry Proxmox has them from the first rule on: one ruleset, and the file saved from it.
        "cloud_hub_firewall_legacy_tables": "hypervisor" in classes_of(site, host),
        "cloud_hub_firewall_wg_ports": ports or Refusal(
            f"host {host}: no WireGuard interface with a listen_port; the hub's tunnel has no "
            "public listener to admit"),
        "cloud_hub_firewall_ssh_interface": backbone.interface if backbone is not None else
        Refusal(f"host {host}: no attachment on a tunnel segment; SSH is admitted on the tunnel "
                "only, so a hub without one locks the operator out"),
        "cloud_hub_firewall_spoke_subnet": tunnel.prefix if tunnel is not None else Refusal(
            f"host {host}: no estate anchors on this host; the node pool has no prefix"),
        "cloud_hub_firewall_admin_sources": [p for p in admin_sources(site) if ":" not in p],
        "cloud_hub_firewall_forward_allow": hub_forward_paths(site, host),
        "cloud_hub_firewall_listeners": _listeners(site, host, IKEV2_TYPE),
        "cloud_hub_firewall_management": _management(site, host),
        # A pool's scrape is a pool flow: its address in clear on the public interface is no scrape.
        "cloud_hub_firewall_metrics_sources": sorted(
            p for p in sources if ":" not in p and not responder.in_pool(p, pools)),
        "cloud_hub_firewall_pool_flows": responder.pool_flows(site, host),
    }


def bind_proxmox_listeners(site: Site, host: str) -> dict[str, Any]:
    """The address a hub's Proxmox management binds to (its own on the tunnel), the unit that
    brings that address up, and whether rpcbind goes: it does unless the host serves NFS, which
    a hub does not (a guest does)."""
    require_host(site, host)
    rec = hub_tunnel_attachment(site, host)
    if rec is None:
        refusal = Refusal(f"host {host}: no attachment on a WireGuard interface of a tunnel "
                          "segment; the management would have no address to listen on but "
                          "the public one")
        return {"proxmox_listeners_address": refusal, "proxmox_listeners_tunnel_unit": refusal,
                "proxmox_listeners_mask_rpcbind": True}
    return {
        "proxmox_listeners_address": rec.address,
        "proxmox_listeners_tunnel_unit": f"wg-quick@{rec.interface}.service",
        "proxmox_listeners_mask_rpcbind": True if not shares_on(site, host, "nfs") else Refusal(
            f"host {host}: serves an NFS share, so rpcbind listens on every address; a cloud "
            "hub's management stays on the tunnel, serve the share from a guest"),
    }


def _public_ports(site: Site, host: str) -> list[str]:
    """What the model lets listen on a hub's public side: its WireGuard ports, the IKEv2
    responder's endpoints, the ports a flow from the internet names, and ssh while the site
    keeps its door public (the fallback door; the daemon is always on the wildcard)."""
    out = [f"udp/{i.listen_port}" for i in site.hosts[host].interfaces or ()
           if i.type == "wireguard" and i.listen_port]
    out += [f"{row['proto']}/{row['port'].replace(':', '-')}"
            for row in _listeners(site, host, IKEV2_TYPE) if "port" in row]
    for r in host_rules(site, host):
        if r.action == "allow" and r.family == 4 and r.ports is not None and any(
                ipaddress.ip_network(s).prefixlen == 0 for s in r.sources) and r.proto in (
                    "tcp", "udp"):
            first, last = r.ports.first, r.ports.last
            out.append(f"{r.proto}/{first}" if first == last else f"{r.proto}/{first}-{last}")
    out.append("tcp/22")
    return sorted(set(out))


def bind_cloud_hub_listener_check(site: Site, host: str) -> dict[str, Any]:
    """The public set (`_public_ports`) and the host's addresses that are not public: those on
    a segment of any role but `public`, in both families."""
    require_host(site, host)
    private = sorted({ip for a in host_addresses(site_addresses(site), host)
                      if site.segments[a.segment].role != "public"
                      for ip in (a.address, a.address6) if ip})
    return {"cloud_hub_listener_check_public": _public_ports(site, host),
            "cloud_hub_listener_check_private": private,
            "cloud_hub_listener_check_kit_prefix": _level_value(
                site, host, f"{HOST_KIT}.host_kit_prefix")}


def bind_cloud_node_image(site: Site, host: str) -> dict[str, Any]:
    """The root keys every clone keeps (the automation key, the login key of the estate booking
    this node class) and the estate's group, which the image grants sudo."""
    h = require_host(site, host)
    estate = next((e for e in site.cloud.estates.values() if e.node_class in h.classes), None)
    if estate is None:
        refusal = Refusal(f"host {host}: no estate books its node class; the image has no "
                          "booking key to bake and no group to grant")
        return {"cloud_node_image_admin_keys": refusal, "cloud_node_image_sudo_group": refusal}
    node_key = site.node_keys.get(estate.name)
    keys = [k for k in (site.automation_public, node_key) if k]
    return {
        "cloud_node_image_admin_keys": keys if len(keys) == 2 else Refusal(
            f"host {host}: the public half of the automation key or of the estate "
            f"{estate.name}'s node key is missing; `fundament secret init` writes them, commit "
            "the files to the site"),
        "cloud_node_image_sudo_group": estate.group,
    }


BOOKING_TYPE = "cloud-booking"
# The service's state directory, a product constant (the role's vars, fundament_booking.settings).
BOOKING_STATE_DIR = "/var/lib/fundament-booking"
# The one notifier the booking service speaks.
BOOKING_NOTIFIER = ("chat", "zulip")


def booking_estate(site: Site, host: str) -> Any:
    """The estate whose cloud-booking service the host provides, or None."""
    return next((e for e in site.cloud.estates.values()
                 if host in providers(site, e.booking)), None)


def _tunnel_account(site: Site) -> str | None:
    """The forced-command account the booking host applies the node peer set as: the one a
    catalogue entry declares for callers of the cloud-booking type."""
    from .people import command_blocks

    return next((acct.name for _, block in command_blocks(site) for acct in block.values()
                 if acct.source is not None and acct.source.kind == "type"
                 and acct.source.name == BOOKING_TYPE), None)


def _tunnel_reserved(site: Site, segment: str) -> list[str]:
    """Every row address on the tunnel segment: what no node may be given."""
    return sorted((a.address for a in site_addresses(site) if a.segment == segment),
                  key=ipaddress.ip_address)


def booking_state_mount(site: Site, host: str) -> str:
    """The mount the booking state directory lies on (the host's own volume or a mount into the
    guest; the deepest that is the directory or a parent of it), or empty: a host whose state
    comes from a mount must never start the service on the bare directory beneath it."""
    paths = [v.mount for v in site.storage.volumes.values() if v.host == host]
    if site.hosts[host].placement is not None:
        paths += [m.path for m in guest_mounts(site, host)]
    under = [str(PurePosixPath(p)) for p in paths
             if PurePosixPath(BOOKING_STATE_DIR).is_relative_to(p)]
    return max(under, key=len, default="")


def bind_booking(site: Site, host: str) -> dict[str, Any]:
    """The estate's booking service: its account's credential and API switches, the node key
    and the notifier, the group, the registry map, the pool and timing, the account table
    (the group's persons on a local site; the group itself, read live, on a directory site),
    the instances' zone, the node tunnel with the account its peer set is applied as, and the
    mount its state directory lies on."""
    require_host(site, host)
    estate = booking_estate(site, host)
    if estate is None:
        refusal = Refusal(f"host {host}: no estate names its cloud-booking service")
        return {k: refusal for k in ("booking_token", "booking_node_key_ref", "booking_service_id",
                                     "booking_node_group", "booking_node_group_gid",
                                     "booking_templates")}
    credential = provider_credential(site, estate.provider, estate.account)
    spec = site.info.providers[estate.provider]
    receiver = site.observability.receivers.get(estate.notify)
    # The node key, the notifier and the caller key are blobs: refs secret_file places.
    notifier: Any = f"site/estate/{estate.name}/notifier"
    if receiver is None or (receiver.kind, receiver.driver) != BOOKING_NOTIFIER:
        notifier = Refusal(f"estate {estate.name}: the booking service notifies over a "
                           f"{'/'.join(BOOKING_NOTIFIER)} receiver; {estate.notify} is not one")
    people = estate_persons(site, estate.name)
    tunnel = node_tunnel(site, estate.name)
    account = _tunnel_account(site)
    return {
        "booking_kit_prefix": _kit_prefix(site, host),
        "booking_uv_bin": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_bin"),
        "booking_uv_extra_args": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_extra_args"),
        "booking_python_mirror": _level_value(site, host, f"{HOST_KIT}.host_kit_python_mirror"),
        "booking_token": Lookup(credential["token_ref"]),
        "booking_api_base": credential["api_base"],
        "booking_force_ipv4": bool(spec.get("ipv4_only", False)),
        "booking_node_key_ref": f"site/estate/{estate.name}/node-key",
        "booking_service_id": estate.service_id,
        "booking_node_group": estate.group,
        "booking_node_group_gid": site.identity.groups[estate.group].gid,
        "booking_templates": estate_templates(site, estate.name),
        "booking_poll_interval": estate.poll_seconds,
        "booking_max_concurrent_instances": estate.concurrency,
        "booking_job_retention_days": estate.retention_days,
        "booking_warm_cache": estate.warm["warm"] > 0,
        "booking_warm_clones_per_pair": estate.warm["per_pair"],
        "booking_max_warm_clones": estate.warm["max"],
        "booking_users": [{"login": p.login, "uid": p.uid, "gid": p.gid, "gecos": p.gecos,
                           "mail": p.mail or "", "keys": list(p.keys)} for p in people or ()],
        "booking_users_group": estate.group if people is None else "",
        "booking_dns_zone": f"{estate.zone}.{site.info.base_domain}",
        "booking_notifier_ref": notifier,
        "booking_tunnel_endpoint": f"{tunnel.endpoint}:{tunnel.port}",
        "booking_tunnel_address": tunnel.anchor_address,
        "booking_tunnel_management_host": tunnel.anchor_address,
        "booking_tunnel_user": account or "root",
        "booking_tunnel_key_ref": f"account/{ref_entity(account)}/ssh-key" if account else "",
        "booking_tunnel_pool": tunnel.prefix,
        "booking_tunnel_allowed": list(tunnel.destinations),
        "booking_tunnel_reserved": _tunnel_reserved(site, estate.tunnel),
        "booking_state_mount": booking_state_mount(site, host),
    }


def _caller_key(site: Site, host: str, account: str, caller: str) -> str | Refusal:
    """A command account's caller key line; its missing public half is a finding."""
    return site.account_public.get(account) or Refusal(
        f"host {host}: {public_file(site, f'account/{account}/ssh-key')} is missing, so "
        f"{caller} cannot log in; `fundament secret init{site_option(site)} "
        f"account/{account}/ssh-key` writes it; commit the file")


def anchor_estate(site: Site, host: str) -> Any:
    """The estate whose node-anchor service the host provides, or None."""
    return next((e for e in site.cloud.estates.values()
                 if host in providers(site, e.anchor)), None)


def bind_node_anchor(site: Site, host: str) -> dict[str, Any]:
    """The anchor's side of the booking peer push: its interface on the estate's tunnel, the
    pool node /32s come from, the tunnel's own rows no node may take, and the command account
    the booking host calls with its key line, whose missing public half is a finding, and
    from= what the callers arrive as (`masquerade.ssh_arrivals`)."""
    require_host(site, host)
    estate = anchor_estate(site, host)
    if estate is None:
        refusal = Refusal(f"host {host}: no estate anchors on this host")
        return {k: refusal for k in ("node_anchor_interface", "node_anchor_pool",
                                     "node_anchor_reserved", "node_anchor_account")}
    tunnel = node_tunnel(site, estate.name)
    rows = [a for a in site_addresses(site) if a.segment == estate.tunnel]
    own = next((a for a in rows if a.owner == host and a.interface), None)
    name = _tunnel_account(site)
    acct = _account_on(site, host, name) if name else None
    return {
        "node_anchor_kit_prefix": _kit_prefix(site, host),
        "node_anchor_interface": own.interface if own is not None else Refusal(
            f"host {host}: no interface on the tunnel segment {estate.tunnel}; the peers "
            "have nowhere to go"),
        "node_anchor_pool": tunnel.prefix,
        "node_anchor_reserved": _tunnel_reserved(site, estate.tunnel),
        "node_anchor_account": acct.name if acct is not None else Refusal(
            f"host {host}: no command account for the cloud-booking callers lives here"),
        "node_anchor_key": _caller_key(site, host, name, "the booking host's push")
                           if acct is not None else "",
        "node_anchor_from": ",".join(ssh_arrivals(site, host, acct.sources))
                            if acct is not None else "",
        "node_anchor_expiry_days": acct.expiry_days if acct is not None else 365,
    }


# fundament.edge: the proxy, the issuer and its timer, the consumer, the static site.
ISSUER_TYPE = "acme-issuer"
PROXY_TYPE = "reverse-proxy"
STATIC_TYPE = "static-site"
# Where a received certificate lands (the reverse-proxy type's `certificate` block, which
# cert_receive writes) and how each delivery names its key; the share's names are the issuer's
# install step.
PUSH_DIR = "/etc/nginx/ssl"
KEY_FILE = {"share": "server.key", "push": "key.pem", SITE_CA: "key.pem"}
HTTP_PORT = 80


def _service_of(site: Site, host: str, kind: str) -> Any:
    return next(s for s in site.services.values()
                if s.type == kind and host in providers(site, s.name))


def _certificate(site: Site, host: str) -> Any:
    return next((c for c in certificates(site) if c.host == host), None)


def _acme_provider(site: Site) -> dict[str, Any]:
    return next(p for p in site.info.providers.values() if p.get("type") == "acme")


def _acme_agreement(site: Site, host: str) -> bool | Refusal:
    """The site's statement that the issuer registers an account at the CA and agrees to its
    terms, or the refusal that says what to state. The line names the directory, not a link read
    from it: the load reads no network, and the CA publishes its terms there."""
    name, provider = next((n, p) for n, p in site.info.providers.items() if p.get("type") == "acme")
    if provider.get(ACME_AGREEMENT) is True:
        return True
    return Refusal(
        f"host {host}: the acme provider {name} does not state {ACME_AGREEMENT}: state true to "
        f"register an account at {provider['directory']} and agree to that CA's terms, which its "
        "directory document links as meta.termsOfService (RFC 8555 section 7.1.1); the converge "
        "changes nothing on the issuer until the site says so, and a site that does not agree "
        "drops this provider and every service with tls acme")

def _location(path: str, what: str) -> dict[str, str]:
    return {"path": path, "return": what}


def _vhost_rows(site: Site, pub: Any, service: Any) -> list[dict[str, Any]] | Refusal:
    """A publication's servers: one per name, then a hidden redirect per alias."""
    if pub.auth[0] == "basic":
        return Refusal(f"service {pub.service}: auth basic has no renderer in the proxy; use "
                       "oidc or network")
    if len(pub.routes) != 1:
        return Refusal(f"service {pub.service}: {len(pub.routes)} providers behind one "
                       "publication; the proxy renders one upstream")
    route = pub.routes[0]
    locations: list[dict[str, Any]] = []
    if pub.root_redirect:
        locations.append(_location("= /", f"302 {pub.root_redirect}"))
    locations += [_location(str(loc["path"]), str(loc["return"])) for loc in pub.locations]
    locations += [{"path": path, "upstream": route.upstream, "rate_limit": rate}
                  for path, rate in pub.rate_paths]
    root: dict[str, Any] = {"path": "/", "upstream": route.upstream}
    if route.rate_limit:
        root["rate_limit"] = route.rate_limit
    locations.append(root)
    common: dict[str, Any] = {}
    if pub.listen:
        common["listen_ip"] = pub.listen
    if pub.port:
        common["listen_port"] = pub.port
    if pub.auth[0] == "network":
        common["allow"] = network_allow(site, pub.auth[1])
    rows = [{"server_name": name, "hidden": pub.hidden or n > 0, "locations": locations, **common}
            for n, name in enumerate(pub.names)]
    rows += [{"server_name": alias, "hidden": True, **common, "locations": [
        _location("/", f"301 {_origin(pub)}$request_uri")]} for alias in pub.aliases]
    return rows


def _origin(pub: Any) -> str:
    """The publication's canonical origin, its own port where it states one."""
    return f"https://{pub.names[0]}" + (f":{pub.port}" if pub.port else "")


def bind_nginx_reverse_proxy(site: Site, host: str) -> dict[str, Any]:
    """The proxy's servers from the publications through it, its redirects, its certificate
    directory by delivery, and port 80 where a flow admits it."""
    proxy = _service_of(site, host, PROXY_TYPE)
    cert = _certificate(site, host)
    delivery = cert.delivery if cert else None
    no_cert = Refusal(f"service {proxy.name}: the proxy serves a certificate by share, push "
                      f"or the site CA; it has {delivery or 'none'} (tls {proxy.tls})")
    subpaths: list[dict[str, Any]] = []
    vhosts: list[dict[str, Any]] | Refusal = []
    default = ""
    for pub in publications(site, proxy.name):
        if pub.default:
            default = f"{_origin(pub)}/"
        if pub.routes and pub.routes[0].path != "/":
            subpaths.append({"path": pub.routes[0].path.strip("/"), "name": pub.service,
                             "upstream": pub.routes[0].upstream, "hidden": pub.hidden})
            continue
        rows = _vhost_rows(site, pub, proxy)
        if isinstance(rows, Refusal):
            vhosts = rows
        elif not isinstance(vhosts, Refusal):
            vhosts += rows
    if not isinstance(vhosts, Refusal):
        base = site.info.base_domain
        vhosts += [{"server_name": f"{name}.{base}", "hidden": True, "locations": [
            _location("/", f"301 https://{target}.{base}$request_uri")]}
            for name, target in proxy.params.get("redirects", {}).items()]
    admitted = any(r.action == "allow" and r.proto in ("tcp", "any") and (
        r.ports is None or r.ports.first <= HTTP_PORT <= r.ports.last)
        for r in flows_to(site, host))
    idp = idp_service(site)
    public = idp is not None and any(p.listen is None for p in idp.publish)
    return {
        "nginx_reverse_proxy_cert_dir": (
            CERT_MOUNT if delivery == "share" else PUSH_DIR
            if delivery in ("push", SITE_CA) else no_cert),
        "nginx_reverse_proxy_cert_key_file": KEY_FILE.get(delivery or "", no_cert),
        "nginx_reverse_proxy_server_name": fqdn(site, host) or host,
        "nginx_reverse_proxy_proxies": subpaths,
        "nginx_reverse_proxy_vhosts": vhosts,
        "nginx_reverse_proxy_http_redirect": admitted,
        "nginx_reverse_proxy_index_account_url": (
            idp_issuer(site).account_url + "/" if public else ""),
        "nginx_reverse_proxy_index_redirect": default,
    }


def bind_acme_cert(site: Site, host: str) -> dict[str, Any]:
    """The mount the guest gets, and the units of the services its certificate covers."""
    cert = _certificate(site, host)
    return {"acme_cert_dir": CERT_MOUNT, "acme_cert_reload_units": list(cert.units)}


def bind_acme_issuer(site: Site, host: str) -> dict[str, Any]:
    """Every certificate the issuer delivers, the CA and the DNS hook of the acme provider.
    A consumer that is planned or parked is not there: its certificate is neither issued nor
    pushed until its host file loses the word, and is named as left out."""
    issuer = _service_of(site, host, ISSUER_TYPE)
    provider = _acme_provider(site)
    challenge = provider.get("challenge", "dns-01")
    mine = [c for c in certificates(site) if c.issuer == host]
    served = [c for c in mine if site.hosts[c.host].reached]
    pushed = [c for c in served
              if c.delivery == "push" and received_certificate(site, c.host) is not None]
    return {
        "acme_issuer_certificates": [{"primary": c.primary, "sans": list(c.sans)}
                                     for c in served],
        "acme_issuer_left_out": [
            {"primary": c.primary, "host": c.host,
             "why": "parked" if site.hosts[c.host].parked else "planned"}
            for c in mine if c not in served],
        "acme_issuer_share_dir": issuer.params["store"],
        "acme_issuer_server": str(provider["directory"]),
        "acme_issuer_standalone": not node_run(site, host),
        "acme_issuer_dns_hook": str(provider["dns_hook"]) if challenge == "dns-01" else Refusal(
            f"service {issuer.name}: the issuer speaks dns-01, the provider says {challenge}"),
        "acme_issuer_dns_env": Lookup(f"service/{issuer.name}/dns-env"),
        "acme_issuer_register_account_and_agree_to_terms": _acme_agreement(site, host),
        "acme_issuer_key_length": str(provider.get("key_type", "ec-256")),
        "acme_issuer_contact": str(provider.get("contact") or site.info.contact or ""),
        "acme_issuer_push": [{"primary": c.primary, "host": _reach(site, c.host),
                              "user": CERT_PUSH_ACCOUNT, "port": _SSH_PORT} for c in pushed],
        "acme_issuer_push_key_ref": f"account/{CERT_PUSH_ACCOUNT}/ssh-key" if pushed else "",
    }


def cert_places(site: Site, host: str) -> list[dict[str, Any]]:
    """Where the servers of the host's services read a delivered certificate: each type's
    `certificate` block, once."""
    out: list[dict[str, Any]] = []
    for svc in site.services.values():
        stype = site.catalogue.service_types.get(svc.type)
        if stype and stype.certificate and host in providers(site, svc.name) \
                and stype.certificate not in out:
            out.append(stype.certificate)
    return out


def received_certificate(site: Site, host: str) -> Any:
    """The host's certificate a receiver installs: pushed by the issuer or signed by the site
    CA, where a type the host provides says where its server reads one; None otherwise."""
    if not cert_places(site, host):
        return None
    return next((c for c in certificates(site) if c.host == host
                 and c.delivery in ("push", SITE_CA)), None)


def bind_cert_receive(site: Site, host: str) -> dict[str, Any]:
    """The certificate's names and how it arrives, where its servers read it and what
    reloads, and for a push the issuer's key line on the receiving account."""
    cert = received_certificate(site, host)
    places = cert_places(site, host)
    acct = _account_on(site, host, CERT_PUSH_ACCOUNT)
    push = cert.delivery == "push"
    return {
        "cert_receive_mode": cert.delivery,
        "cert_receive_names": [cert.primary, *cert.sans],
        "cert_receive_places": [{"key": p["key"], "chain": p["chain"]} for p in places],
        "cert_receive_reload": list(dict.fromkeys(u for p in places for u in p["reload"])),
        "cert_receive_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "cert_receive_key": _caller_key(site, host, CERT_PUSH_ACCOUNT,
                                        "the issuer's push") if push else "",
        "cert_receive_from": ",".join(acct.sources) if acct and push else "",
        "cert_receive_expiry_days": acct.expiry_days if acct else 365,
    }


def issuer_guests(site: Site, host: str) -> list[str]:
    """The issuer containers this node's timer starts, in the site's service order."""
    return [h for s in site.services.values() if s.type == ISSUER_TYPE
            for h in providers(site, s.name)
            if node_run(site, h) and site.hosts[h].placement.parent == host]


def bind_acme_run_timer(site: Site, host: str) -> dict[str, Any]:
    """The issuer's guest id."""
    return {"acme_run_timer_vmid": site.hosts[issuer_guests(site, host)[0]].placement.vmid}


def local_sites(service: Any) -> list[str]:
    """A static-site service's sites it serves itself, not those of an external target."""
    return [n for n, spec in service.params.get("sites", {}).items() if "target" not in spec]


def bind_docs_portal(site: Site, host: str) -> dict[str, Any]:
    """The one local site, the service's endpoint and publication, and where the publication
    says `auth: oidc` the gate's IdP, client and groups."""
    svc = next(s for s in site.services.values() if s.type == STATIC_TYPE
               and host in providers(site, s.name) and local_sites(s))
    sites = local_sites(svc)
    port = next(e.ports.first for e in svc.endpoints if e.name == "http")
    pub = svc.publish[0] if svc.publish else None
    gated = pub is not None and pub.auth[0] == "oidc"
    groups = standing_groups(site, *pub.auth[1]) if gated else []
    # hosted-dir: an external issuer whose ID token carries no groups; the gate asks the
    # vendor's group API, where a group is its mail address.
    external = external_issuer(site)
    api = external.groups_api if external is not None and gated else None
    return {
        "docs_portal_server_name": (
            f"{pub.names[0]}.{site.info.base_domain}" if pub else
            Refusal(f"service {svc.name}: serves a site with no publication")),
        "docs_portal_site": sites[0] if len(sites) == 1 else Refusal(
            f"service {svc.name}: one site at the root, it lists {', '.join(sites)}"),
        "docs_portal_http_port": port,
        "docs_portal_releases_keep": svc.params["sites"][sites[0]].get("keep_releases", 3),
        "docs_portal_oidc_issuer": idp_issuer(site).url if gated else "",
        "docs_portal_client_id": _client_id(site, svc.name) if gated else "",
        "docs_portal_client_secret": (
            Lookup(f"service/{svc.name}/oidc-client-secret") if gated else ""),
        "docs_portal_cookie_secret": Lookup(f"service/{svc.name}/cookie-secret") if gated else "",
        "docs_portal_allowed_groups": (
            [f"{g}@{external.group_domain}" for g in groups] if api else groups),
        "docs_portal_oauth2_provider": api or "oidc",
        "docs_portal_google_admin_email": (external.admin_email or "") if api else "",
        "docs_portal_google_service_account": (
            Lookup(f"site/provider/{external.name}/service-account") if api else ""),
    }


# fundament.storage
ROLES_STORAGE = "fundament.storage"
_GSSD = ("x-systemd.requires=rpc-gssd.service", "x-systemd.after=rpc-gssd.service")
_IDMAPD = ("x-systemd.requires=nfs-idmapd.service", "x-systemd.after=nfs-idmapd.service")
# site-ca: the kernel hands the TLS handshake of an xprtsec mount to tlshd.
_TLSHD = ("x-systemd.requires=tlshd.service", "x-systemd.after=tlshd.service")


def managed_pools(site: Site, host: str) -> list[Any]:
    """The pools the role keeps: a file-keyed one and one it may create. A prompt pool is the
    console's, and no key of it ever reaches the host from here."""
    return [p for p in pools_on(site, host)
            if p.key == "file" or (p.key == "none" and p.layout is not None)]


def bind_zfs_pool(site: Site, host: str) -> dict[str, Any]:
    """Each kept pool: its key slot and layout. A rotation pool comes and goes, so only the
    others load their key at boot."""
    rotating = {r.pool for r in replicas(site)}
    pools = {}
    for pool in managed_pools(site, host):
        pools[pool.name] = {
            "zpool": pool.zpool,
            "key_ref": f"host/{host}/zfs-key-{pool.name}" if pool.key == "file" else "",
            "vdev": (pool.layout or {}).get("vdev", ""),
            "drives": list((pool.layout or {}).get("drives", ())),
            "options": dict(pool.options),
            "properties": dict(pool.properties),
            "boot": pool.key == "file" and pool.name not in rotating,
        }
    return {"zfs_pool_pools": pools}


def bind_homes(site: Site, host: str) -> dict[str, Any]:
    """On the pool's host each home dataset with its refquota and mountpoint, and the
    properties a stated row of its name gives it; on a server of a share of a homes parent each
    home directory with its owner. A received home is on neither list to be made or owned."""
    require_host(site, host)
    datasets = {}
    for home in homes_on_pools(site, host):
        stated = home.dataset in site.storage.datasets
        # The mountpoint of an unstated home is inherited: nothing sets it.
        properties = dataset_properties(site, home.dataset) if stated else {}
        datasets[homes_zfs_name(site, home)] = {
            "refquota": size_bytes(home.refquota), "stated": home.refquota,
            "mountpoint": homes_mountpoint(site, home), "received": home.received,
            "properties": properties}
    exports: dict[str, dict[str, str]] = {}
    for share, home in served_homes(site, host):
        if not home.received:
            exports.setdefault(share.export, {})[home.login] = home.owner
    return {"homes_datasets": datasets, "homes_exports": exports}


def _export_options(site: Site, share: Any) -> str:
    flags = export_options(site, share)
    words = ["rw" if flags["rw"] else "ro", "sync" if flags["sync"] else "async",
             "subtree_check" if flags["subtree_check"] else "no_subtree_check",
             "root_squash" if flags["root_squash"] else "no_root_squash"]
    if flags["crossmnt"]:
        words.append("crossmnt")
    # site-ca: an mtls export admits only certificate holders; a tls one either kind.
    xprtsec = {"tls": ["xprtsec=tls:mtls"], "mtls": ["xprtsec=mtls"]}.get(share.xprtsec, [])
    return ",".join([*words, f"sec={share.sec}", *xprtsec])


def share_rows(site: Site, host: str) -> dict[str, dict[str, Any]]:
    """Every share the host serves, by name, as a file service renders it: the
    one source of the product's nfs_server inputs and of the `site_shares` binding. An NFS
    share carries its export options as the exports line's words, an SMB share its `smb`
    block; both the clients' prefixes, the export directory's owner, group and mode."""
    prefixes = {e.share: e.clients for e in exports_on(site, host)}
    scratch = scratch_shares_on(site, host)
    parents = {d.name for d in homes_parents(site)}
    out: dict[str, dict[str, Any]] = {}
    for protocol in ("nfs", "smb"):
        for s in shares_on(site, host, protocol):
            rooted = s in scratch or s.dataset in parents
            out[s.name] = {
                "protocol": protocol, "service": s.service, "export": s.export,
                "dataset": s.dataset or "", "clients": list(prefixes[s.name]),
                # Only root makes entries in a scratch export's root, and in a homes
                # parent's: whoever else could, could plant a directory under a missing home.
                "owner": s.owner or ("root" if rooted else "nobody"),
                "group": s.group or ("root" if rooted else "nogroup"),
                "mode": s.mode or "0755", "sec": s.sec or "",
                "options": _export_options(site, s) if protocol == "nfs" else "",
                "smb": dict(s.smb) if protocol == "smb" else {}}
    return out


def bind_nfs_server(site: Site, host: str) -> dict[str, Any]:
    """The exports with their owners, whether a share asks for Kerberos, and the home root
    the snapshot primer walks."""
    shares = shares_on(site, host, "nfs")
    rows = share_rows(site, host)
    exports = {s.export: {k: rows[s.name][k] for k in ("owner", "group", "mode", "options",
                                                        "clients")} for s in shares}
    homes = [s.export for s in shares if s.dataset
             and site.storage.datasets[s.dataset].homes is not None]
    krb5 = any(s.sec in KERBEROS_SEC for s in shares)
    return {
        "nfs_server_exports": exports,
        "nfs_server_home_root": homes[0] if homes else "",
        "nfs_server_kerberos": krb5,
        "nfs_server_idmap_domain": realm(site).domain if krb5 else site.info.base_domain,
        "nfs_server_realm": realm(site).name if krb5 else "",
        "nfs_server_directory": _fqdn_or_refusal(site, realm(site).servers[0], "the directory")
        if krb5 else "",
        "nfs_server_fqdn": _fqdn_or_refusal(site, host, "the host") if krb5 else "",
    }


# nfs-scratch
def bind_nfs_scratch(site: Site, host: str) -> dict[str, Any]:
    """On the pool's host each scratch dataset as the quota program reads it; on the NFS
    server each scratch export with the persons whose directory it holds and those whose
    directory goes (offboarded: not enabled)."""
    require_host(site, host)
    datasets = {}
    for ds in scratch_datasets_on(site, host):
        zfs = zfs_dataset(site, ds.name)
        pool = site.storage.pools[ds.name.split("/")[0]]
        datasets[zfs.name] = {"mountpoint": zfs.mountpoint, "pool": pool.zpool,
                              "quota": ds.scratch.quota, "dedup": ds.scratch.dedup,
                              "dedup_table_quota": ds.scratch.dedup_table_quota or "auto"}
    exports = {s.export: {"persons": sorted(p.login for p in persons(site)),
                          "retired": sorted(p.login for p in persons(site, enabled=False)
                                            if not p.enabled)}
               for s in scratch_shares_on(site, host)}
    return {
        "nfs_scratch_datasets": datasets,
        "nfs_scratch_exports": exports,
        "nfs_scratch_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix")
        if datasets else "",
        "nfs_scratch_textfile_dir":
            _level_value(site, host, f"{HOST_KIT}.host_kit_textfile_dir") if datasets else "",
    }


def nfs_mounts(site: Site, host: str) -> list[Any]:
    """The NFS shares the host's classes mount; a server is never a client of itself: the
    self-mount deadlocks."""
    require_host(site, host)
    found = {m.share: m for cls in sorted(classes_of(site, host)) if cls in site.catalogue.classes
             for m in shares_for_class(site, cls)}
    shares = site.storage.shares
    return [m for _, m in sorted(found.items(), key=lambda kv: kv[1].path)
            if share_protocol(site, shares[m.share]) == "nfs"
            and site.services[shares[m.share].service].provider_host != host]


def _mount_unit(path: str) -> str:
    """systemd's name of a mount path: `/` to `-`, a literal `-` to `\\x2d`."""
    return "-".join(p.replace("-", "\\x2d") for p in path.strip("/").split("/")) + ".automount"


def bind_nfs_client(site: Site, host: str) -> dict[str, Any]:
    """Every mount, with its fstab options: the role's base, the flavour's, the share's and
    on a read-write share the host's extras. A container runs its own rpc.idmapd."""
    base = _level_value(site, host, f"{ROLES_STORAGE}.nfs_client.nfs_client_base_opts")
    extra = _level_value(site, host, f"{ROLES_STORAGE}.nfs_client.nfs_client_extra_opts")
    idmapd = site.hosts[host].kind == "container"
    mounts: dict[str, Any] = {}
    krb5 = False
    for m in nfs_mounts(site, host):
        own = list(m.options)
        krb = m.sec in KERBEROS_SEC
        krb5 = krb5 or krb
        words = [w for w in base if not ("soft" in own and w == "hard")]
        xprtsec = site.storage.shares[m.share].xprtsec
        tls = (f"xprtsec={xprtsec}", *_TLSHD) if xprtsec != "none" else ()
        words = [f"sec={m.sec}", *tls, *words, *(_GSSD if krb else ()),
                 *(_IDMAPD if idmapd else ()), *own]
        if "ro" not in own:
            words += extra
        mounts[m.path] = {"src": f"{m.server}:{m.export}", "opts": ",".join(dict.fromkeys(words)),
                          "unit": _mount_unit(m.path)}
    return {
        "nfs_client_mounts": mounts,
        "nfs_client_kerberos": krb5,
        "nfs_client_idmapd": idmapd,
        "nfs_client_idmap_domain": realm(site).domain if krb5 else site.info.base_domain,
    }


def _probe_provider(site: Site, host: str) -> str | None:
    """For a host with a ZFS source, the offsite provider its repositories sit on that answers
    a telemetry probe: a ZFS host with a forced command. Without one there is no quota metric.
    Reads no field it does not test: `host_slots` asks during the load's check."""
    entries = backups_on(site, host)
    if not any(e.source[0] == "zfs" for e in entries):
        return None
    repos = site.backups.repositories
    names = {repos[e.target[1]].provider for e in entries
             if e.target[0] == "restic" and e.target[1] in repos}
    for name in sorted(names):
        spec = site.info.providers.get(name, {})
        if spec.get("kind") == "zfs-host" and spec.get("telemetry_command"):
            return name
    return None


def _probe_key(provider: str) -> str:
    return f"site/provider/{provider}/probe-key"


def _quota_probe(site: Site, host: str) -> dict[str, Any]:
    name = _probe_provider(site, host)
    if name is None:
        return {}
    spec = site.info.providers[name]
    dataset = spec["dataset"]
    return {"key_ref": _probe_key(name), "target": f"{spec['admin_login']}@{spec['host']}",
            "port": spec.get("port", 22), "dataset": dataset, "root": dataset.split("/")[0],
            "accounts": sorted(spec.get("accounts") or {})}


def _repo_refs(repo: str) -> dict[str, str]:
    return {"key_ref": f"site/backup/{repo}/key", "password_ref": f"site/backup/{repo}/password"}


def backup_reads(site: Site, host: str) -> frozenset[str]:
    """The site slots `bind_backup` and `bind_restore_host` hand the host to deliver, which
    `secret_slots.host_slots` admits: the key and password of each restic repository it writes
    or, named by the entry's `cold_restore`, proves; the quota probe's key."""
    refs = {ref for e in [*backups_on(site, host), *cold_restores_on(site, host)]
            if e.target[0] == "restic" for ref in _repo_refs(e.target[1]).values()}
    probe = _probe_provider(site, host)
    return frozenset(refs | {_probe_key(probe)} if probe else refs)


def _preserve_release(site: Site, host: str, entries: list[str]) -> Any:
    """procession's archive where an entry of the host is preserve's, or the refusal that
    names what the site has to write."""
    if not entries:
        return {}
    if not site.backups.preserve_release:
        return Refusal(f"host {host}: backups.yml states no preserve_release, which engine "
                       f"preserve needs (backup {', '.join(entries)})")
    return {arch: dict(pin) for arch, pin in site.backups.preserve_release.items()}


def at_restore_point(site: Site, entry: Any) -> bool:
    """Whether the entry is a service's whose type states `restore: {restore_point: true}`: its
    load needs the software installed, so the service's role restores it and not the backup
    role."""
    kind, value = entry.source
    return kind == "service" and bool(
        (site.catalogue.service_types[site.services[value].type].restore or {})
        .get("restore_point"))


def bind_backup(site: Site, host: str) -> dict[str, Any]:
    """The settings file, preserve's files and the jobs from the one renderer, the secrets of
    the repositories the host writes, and for ZFS sources the sanoid sections and the
    collector's lists."""
    require_host(site, host)
    backup_plan.check_references(site, host)
    writer = _level_value(site, host, f"{ROLES_STORAGE}.backup.backup_writer")
    metrics = _level_value(site, host, f"{HOST_KIT}.host_kit_textfile_dir")
    entries = backups_on(site, host)
    every = backup_plan.jobs(site, host, metrics)  # a non-writer's entries are refused the same
    jobs = every if writer else {}
    settings = backup_plan.settings(site, host, metrics, bool(writer))
    preserve = backup_plan.preserve_configs(site, host, metrics, bool(writer))
    repos = {}
    known_hosts: list[str] = []
    for entry in entries:
        if entry.target[0] != "restic":
            continue
        repo = site.backups.repositories[entry.target[1]]
        files = backup_plan.repo_files(repo.name)
        repos[repo.name] = {**_repo_refs(repo.name),
                            "key_file": files.key, "password_file": files.password}
        for line in repo.known_hosts:
            if line not in known_hosts:
                known_hosts.append(line)
    has_zfs = any(e.source[0] == "zfs" for e in entries)
    key_dir = _level_value(site, host, f"{ROLES_STORAGE}.zfs_pool.zfs_pool_key_dir") \
        if backup_plan.key_pools(site, host) else ""
    return {
        "backup_settings": settings,
        "backup_preserve": preserve,
        "backup_preserve_release": _preserve_release(site, host, sorted(preserve)),
        "backup_kit_unit_names": backup_plan.kit_unit_names(site, host),
        "backup_jobs": list(jobs.values()),
        "backup_repositories": repos,
        "backup_known_hosts": known_hosts,
        "backup_keep_files": backup_plan.keep_files(site, host, sorted(jobs)),
        # the kit's verb, which reads backup.json; preserve's are every entry of backup_preserve.
        # An entry of a type with a restore point is its service role's (`bind_zulip`).
        "backup_reprovision": sorted(e.name for e in entries if e.source[0] == "service"
                                     and not backup_plan.is_preserve(e)
                                     and not at_restore_point(site, e)),
        "backup_at_restore_point": sorted(e.name for e in entries if at_restore_point(site, e)),
        "backup_read_lock_wait": backup_plan.seconds(
            backup_plan.defaults_of(site)["read_lock_wait"], "backups.yml read_lock_wait"),
        "backup_has_verify": any(e.verify for e in entries),
        "backup_has_zfs": has_zfs,
        "backup_has_sanoid": runs_sanoid(site, host),
        "backup_key_files": [f"{key_dir}/{p}.key" for p in backup_plan.key_pools(site, host)],
        "backup_sanoid": backup_plan.sanoid(site, host) if runs_sanoid(site, host) else {},
        "backup_status": backup_plan.status_inputs(site, host) if has_zfs else {},
        "backup_quota": _quota_probe(site, host),
        "backup_metrics_dir": metrics,
        "backup_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "backup_verify_log": backup_plan.VERIFY_LOG,
        "backup_scratch_dir": backup_plan.SCRATCH_DIR,
    }


def bind_backup_seed(site: Site, host: str) -> dict[str, Any]:
    """The entries of services the host's seed asks, as the backup role gets them."""
    require_host(site, host)
    entries = backups_on(site, host)
    return {
        "backup_seed_reprovision": sorted(e.name for e in entries if e.source[0] == "service"
                                          and not backup_plan.is_preserve(e)),
        "backup_seed_preserve": {e.name: site.backups.repositories[e.target[1]].name
                                 for e in entries if backup_plan.is_preserve(e)},
        "backup_seed_writer": bool(_level_value(
            site, host, f"{ROLES_STORAGE}.backup.backup_writer")),
        "backup_seed_read_lock_wait": backup_plan.seconds(
            backup_plan.defaults_of(site)["read_lock_wait"], "backups.yml read_lock_wait"),
    }


def bind_restore_host(site: Site, host: str) -> dict[str, Any]:
    """The settings file, the jobs and the secrets of the repositories the host proves without
    owning them: its own copies of the key, the password and the pinned host keys."""
    require_host(site, host)
    settings = backup_plan.cold_settings(site, host)
    repos: dict[str, Any] = {}
    known_hosts: list[str] = []
    for entry in cold_restores_on(site, host):
        repo = site.backups.repositories[entry.target[1]]
        files = backup_plan.cold_repo_files(repo.name)
        repos[repo.name] = {**_repo_refs(repo.name),
                            "key_file": files.key, "password_file": files.password}
        known_hosts += [line for line in repo.known_hosts if line not in known_hosts]
    return {
        "restore_host_settings": settings,
        "restore_host_repositories": repos,
        "restore_host_known_hosts": known_hosts,
        "restore_host_jobs": list(backup_plan.cold_jobs(site, host).values()),
        "restore_host_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "restore_host_metrics_dir": _level_value(site, host, f"{HOST_KIT}.host_kit_textfile_dir"),
        "restore_host_scratch_dir": backup_plan.SCRATCH_DIR,
        "restore_host_log": backup_plan.COLD_LOG,
    }


# fundament.enroll
def bind_pxe_server(site: Site, host: str) -> dict[str, Any]:
    """The boot service on its provider: where it answers, whom it knows, what it installs."""
    from .netboot import (
        boot_hosts,
        hypervisor_image,
        installable,
        installer_media,
        kernel_consoles,
        known_macs,
        medium_release,
        provided,
        serial_units,
        served_address,
        served_networks,
        uncovered,
    )

    require_host(site, host)
    svc = provided(site, host, "pxe")[0]
    media = [{"release": medium_release(site, m), "version": m.version, "url": m.source,
              "sha256": m.sha256 or ""} for m in installer_media(site)]
    pve = hypervisor_image(site)
    key = site.automation_public or Refusal(
        f"host {host}: {public_file(site, AUTOMATION_KEY)} is missing; the installed machines "
        "trust the "
        "automation key: import or create it, then commit the file to the site")
    missing = Refusal(f"service {svc.name}: no image of kind iso with an os of family ubuntu "
                      "and a version in virt.yml; the boot service installs from it")
    exempt = list(svc.params.get("coverage_exempt", []))
    for name in exempt:
        if name not in site.hosts:
            raise ModelError([f"service {svc.name} coverage_exempt: no host {name}"])
    return {
        "pxe_server_address": served_address(site, host, svc) or Refusal(
            f"service {svc.name}: host {host} holds no address on a segment of its http "
            "endpoint; GRUB names a bare address"),
        "pxe_server_networks": served_networks(site, host, svc),
        "pxe_server_boot_file": site.catalogue.service_types["pxe"].boot_files["efi"],
        "pxe_server_known": known_macs(site),
        "pxe_server_uncovered": uncovered(site, exempt),
        "pxe_server_unknown_default": svc.params.get("unknown_default", "local"),
        "pxe_server_installable": installable(site, boot_hosts(site)),
        "pxe_server_kernel_consoles": kernel_consoles(site),
        "pxe_server_serial_units": serial_units(site),
        "pxe_server_ubuntu_media": media or missing,
        "pxe_server_proxmox_version": (pve.version or "") if pve else "",
        "pxe_server_proxmox_iso_url": pve.source if pve else "",
        "pxe_server_proxmox_iso_sha256": (pve.sha256 or "") if pve else "",
        "pxe_server_automation_key": key,
        "pxe_server_timezone": _checked(site.info.timezone, _TIMEZONE, f"host {host} timezone"),
        "pxe_server_locale": _checked(site.info.locale, _LOCALE, f"host {host} locale"),
        "pxe_server_install_passphrase": Lookup(f"service/{svc.name}/install-passphrase"),
        "pxe_server_root_password_hash": Lookup(f"service/{svc.name}/install-root-hash"),
    }


def bind_bmc_setup(site: Site, host: str) -> dict[str, Any]:
    """The BMC's address and the host's login and administrator password slots."""
    from .netboot import bmc_address

    require_host(site, host)
    return {"bmc_setup_address": bmc_address(site, host),
            "bmc_setup_login": Lookup(f"host/{host}/bmc-login"),
            "bmc_setup_admin_password": Lookup(f"host/{host}/bmc-admin-password")}


def bind_meshcentral(site: Site, host: str) -> dict[str, Any]:
    """The name its certificate carries; OIDC from the site's IdP where it has one."""
    from .idp import _fqdn, has_issuer, idp_issuer
    from .netboot import provided

    require_host(site, host)
    svc = provided(site, host, "remote-console")[0]
    idp = has_issuer(site)
    # google-sso: under an external issuer with the google group API, MeshCentral's google
    # preset reads the user's groups itself, by address as the role patches it.
    external = external_issuer(site)
    google = external is not None and external.groups_api == "google"
    admin = right_group(site, host, "remote-console-administration") or ""
    public = _fqdn(site, svc.publish[0].names[0]) if svc.publish else None
    return {
        "meshcentral_hostname": public or fqdn(site, host) or Refusal(
            f"service {svc.name}: host {host} has no name on a zoned segment; the certificate "
            "and the login redirect carry it"),
        # Only a share is linked in; a push or the site CA lands through cert_receive, at the
        # remote-console type's `certificate` paths.
        "meshcentral_acme": svc.tls == "acme" and getattr(
            _certificate(site, host), "delivery", None) == "share",
        "meshcentral_oidc_enabled": idp,
        "meshcentral_oidc_issuer": idp_issuer(site).url if idp else "",
        "meshcentral_oidc_client_id": _client_id(site, svc.name),
        "meshcentral_oidc_secret": (
            Lookup(f"service/{svc.name}/oidc-client-secret") if idp else ""),
        "meshcentral_oidc_admin_groups": (
            [group_mail(site, g) if google else g for g in standing_groups(site, admin)]
            if idp else []),
        # MeshCentral asks for a scope `groups` unless told otherwise, and the product's IdP
        # rejects a scope the client does not carry; the claim comes from the client's mapper.
        "meshcentral_oidc_groups_scope": "openid" if idp and external is None else "",
        "meshcentral_oidc_google": google,
    }
# fundament.linux.boot
BOOT = "fundament.linux.boot"


def wol_port(site: Site, host: str) -> tuple[str, bool]:
    """(the physical port wake-on-LAN is set on, whether a .link of the product
    pins it): the port under the default route's interface (a bridge's first port, a bond's
    first member, a vlan's parent, down to the NIC) on a machine whose board wakes on LAN; ""
    where there is none."""
    from .profile_table import role_list  # profile_table imports this module

    h = require_host(site, host)
    hw = _hardware(site, host)
    rec = default_route(site, host) if h.kind == "machine" and hw and hw.wol else None
    if rec is None or rec.interface is None or h.interfaces is None:
        return "", False
    table = {i.name: i for i in h.interfaces}
    iface, seen = table.get(rec.interface), set()
    while iface is not None and iface.type != "ethernet" and iface.name not in seen:
        seen.add(iface.name)
        if iface.type == "bridge":
            iface = next((i for i in h.interfaces if i.bridge == iface.name), None)
        elif iface.type == "bond":
            iface = table.get(iface.members[0]) if iface.members else None
        elif iface.type == "vlan":
            iface = table.get(iface.parent or "")
        else:
            iface = None
    if iface is None:
        return "", False
    try:
        pinned = iface.name in pins(site, host) and any(
            e.role == "fundament.network.interface_pinning" for e in role_list(site, host))
    except ModelError:
        pinned = False
    return iface.name, pinned


def bind_boot(site: Site, host: str) -> dict[str, Any]:
    """What the host boots and how it shows it. A broken statement is refused at load
    (`machine.check_kernels`)."""
    h = require_host(site, host)
    hw = _hardware(site, host)
    machine = h.kind == "machine"
    wol_interface, wol_pinned = wol_port(site, host)
    consoles = [_checked(c, _CONSOLE, f"host {host} boot console") for c in hw.consoles] \
        if machine and hw is not None else []
    wanted = kernel_row(site, host)
    return {
        "boot_line": boot_line(site, host, _level_value(site, host, f"{BOOT}.boot_console_speed")),
        "boot_machine": machine,
        "boot_consoles": consoles,
        "boot_hypervisor": carries_guests(site, host),
        "boot_kernel": wanted or {},
        "boot_isolated_cpus": [str(c) for c in isolated_cpus(site, host)],
        "boot_encrypted": install_layout(site, host) == "encrypted",
        "boot_wol_interface": wol_interface,
        "boot_wol_pinned": wol_pinned,
    }


# fundament.workstation
DCV_TYPE = "dcv"
DCV_LICENSE_TYPE = "dcv-license"
DCV_LICENSE_FILE = "license-file"
DCV_ISV_SETTINGS = "isv-settings"
SEAT_MANAGER_TYPE = "seat-manager"


def _rlm_port(svc: Any) -> int | None:
    return next((e.ports.first for e in svc.endpoints if e.name == "rlm" and e.ports), None)


def _kit_prefix(site: Site, host: str) -> Any:
    return _level_value(site, host, f"{HOST_KIT}.host_kit_prefix")


def _textfile_dir(site: Site, host: str) -> Any:
    return _level_value(site, host, f"{HOST_KIT}.host_kit_textfile_dir")


def _forwarded_rlm(site: Site, svc: Any) -> tuple[str | None, int | None]:
    """net-rest: a license service listening where no name reaches it (a hub's bridge) is
    reached through the forward of its rlm endpoint: the via host's name on the forward's
    segment where that segment has a zone, else its address there, and the forward's port."""
    fwd = next((f for f in svc.forwards if f.endpoint == "rlm"), None)
    if fwd is None:
        return None, None
    rec = next((a for a in host_addresses(site_addresses(site), fwd.via)
                if a.segment == fwd.segment and a.address), None)
    if rec is None:
        return None, None
    zone = site.segments[fwd.segment].zone
    return (f"{rec.label}.{zone}.{site.info.base_domain}" if zone else rec.address), fwd.port


def _tunnel_rlm(site: Site, host: str, estate: Any, svc: Any) -> Any:
    """A host of an estate's node class bakes the image booked nodes clone, and a node reaches
    the license service only at a provider address the tunnel's flows to it route, on the
    service's own port: the address, since the tunnel routes no name."""
    routed = set(tunnel_destinations(site, estate.tunnel, svc.name))
    addrs = site_addresses(site)
    found = next((a.address for p in providers(site, svc.name) for a in host_addresses(addrs, p)
                  if a.address and f"{a.address}/32" in routed), None)
    port = _rlm_port(svc)
    return f"{port}@{found}" if found and port else Refusal(
        f"host {host}: the booked nodes of its class reach dcv license {svc.name} at no "
        f"address their tunnel {estate.tunnel} routes; state a forward or a flow from "
        f"{estate.tunnel} to it")


def _seat_manager(site: Site, host: str) -> dict[str, Any]:
    """Who may call the host's server helpers: on place's seats its command account with its
    restricted key line, else the seat manager's identity account, which brings its own."""
    account = next((str(s.params["account"]) for s in site.services.values()
                    if s.type == SEAT_MANAGER_TYPE and providers(site, s.name)), "")
    key: Any = ""
    sources: list[str] = []
    days = 0
    if host in place_seats(site):
        found = _account_on(site, host, PLACE_ACCOUNT)
        if account:
            key = Refusal(f"host {host}: the site models a {SEAT_MANAGER_TYPE} and a "
                          f"{PLACE_TYPE} service; the seat helpers admit one manager: remove "
                          f"the {SEAT_MANAGER_TYPE} service")
        else:
            key = _caller_key(site, host, PLACE_ACCOUNT, "place")
        account, days = PLACE_ACCOUNT, found.expiry_days
        sources = ssh_arrivals(site, host, found.sources)
    return {"dcv_server_manager_account": account,
            "dcv_server_manager_key": key,
            "dcv_server_manager_from": ",".join(sources),
            "dcv_server_manager_expiry_days": days}


def bind_dcv_server(site: Site, host: str) -> dict[str, Any]:
    """The license endpoint of the `dcv` service the host provides, by name so that moving
    the license server is a DNS edit, or through the forward that publishes it where its
    provider has no name, and for a node class the address its nodes' tunnel routes; a realm
    member logs in at the greeter, which mints its home's ticket. A host that provides no
    `dcv` service is refused: the product never guesses a licence, and an empty `license` is
    the site's statement that the provider licenses DCV."""
    h = require_host(site, host)
    estate = next((e for e in site.cloud.estates.values() if e.node_class in h.classes), None)
    named = [s.params.get("license") for s in site.services.values()
             if s.type == DCV_TYPE and host in providers(site, s.name)]
    endpoint: Any = ""
    if not named:
        endpoint = Refusal(
            f"host {host} runs the DCV server but provides no {DCV_TYPE} service: state a "
            f"{DCV_TYPE} service its class provides, with params.license naming the "
            f"{DCV_LICENSE_TYPE} service (empty when the provider licenses DCV itself)")
    elif named[0]:
        license_service = site.services.get(named[0])
        if license_service is None or license_service.type != DCV_LICENSE_TYPE:
            endpoint = Refusal(f"host {host}: dcv license {named[0]} is no {DCV_LICENSE_TYPE} "
                               "service")
        elif estate is not None:
            endpoint = _tunnel_rlm(site, host, estate, license_service)
        else:
            serving = providers(site, license_service.name)
            name = fqdn(site, serving[0]) if serving else None
            port = _rlm_port(license_service)
            if name is None:
                name, port = _forwarded_rlm(site, license_service)
            endpoint = f"{port}@{name}" if name and port else Refusal(
                f"host {host}: dcv license {named[0]} has no provider with an FQDN and no "
                "forward of its rlm endpoint")
    return {"dcv_server_license_endpoint": endpoint,
            "dcv_server_login_mode": "password_greeter" if realm_member(site, host)
            else "autologin",
            "dcv_server_kit_prefix": _kit_prefix(site, host),
            **_seat_manager(site, host)}


# fundament.workstation: place, the desktops' register behind a gate on its host.
PLACE_TYPE = "place"
PLACE_ACCOUNT = "place-dcv"
DCV_SEAT_GROUP = "fundament.workstation.dcv_server.dcv_server_seat_group"


def _place_logins(site: Site) -> list[dict[str, str]]:
    """Where an issuer's token carries no login: the addresses the model decides, each with
    the login it stands for. A row's addresses give its login (people.person_addresses, one
    address one login); <login>@<base domain> of a row whose person uses another address gives
    none: on a hosted directory that address is no one's, and a user someone creates there later
    is not the person. Any other address of the base domain gives its local part, which the
    gate does."""
    from .load_identity import person_addresses

    decided: dict[str, str] = {}
    for login in sorted(site.persons):
        for address in person_addresses(site, login):
            decided[address] = login
    for login in sorted(site.persons):
        decided.setdefault(f"{login}@{site.info.base_domain}".lower(), "")
    return [{"address": a, "login": decided[a]} for a in sorted(decided)]


def _place_import(site: Site, host: str, svc: Any, named: Any, admins: list[str],
                  admitted: list[str]) -> Any:
    """The resources place imports, one per seat, `named` giving a group as the gate asserts
    it; a refusal where a seat's group could not pass the gate."""
    problems: list[str] = []
    resources = []
    wanted: dict[str, str] = {}
    for seat in sorted(place_seats(site)):
        from .profile_table import level_values  # imports the catalogue, which imports us

        values, _ = level_values(site, seat)
        if DCV_SEAT_GROUP not in values:
            problems.append(f"seat {seat}: {DCV_SEAT_GROUP} is not stated")
            continue
        group = str(values[DCV_SEAT_GROUP].value)
        wanted.setdefault(group, f"the seat group of {seat}")
        name = fqdn(site, seat)
        if name is None:
            problems.append(f"seat {seat}: has no DNS name place could reach it by")
            continue
        resources.append({
            "id": seat, "kind": "workstation", "name": seat,
            "reserve_groups": [named(group)], "admin_groups": [named(g) for g in admins],
            "capabilities": {"dcv": {
                "host": name, "sessions": [str(x) for x in svc.params["sessions"]],
                "accounts": [str(x) for x in svc.params["accounts"]]}}})
    for group, why in wanted.items():
        if group not in site.identity.groups:
            problems.append(f"{why}: {group} is no identity group")
        elif group not in admitted:
            problems.append(f"{why}: the publication's gate does not admit {group}; name it "
                            "in the publication's auth.oidc.groups")
    if problems:
        return Refusal(f"service {svc.name} (host {host}): " + "; ".join(problems))
    return {"schema_version": 1, "source": "provisioning", "resources": resources}


def bind_place(site: Site, host: str) -> dict[str, Any]:
    """The releases, the kit's uv and interpreter, the gate (its name, client, groups and how
    it names a person), the import rendered from the seats, what the dcv adapter reaches them
    with, and the metrics server it reads their state from."""
    require_host(site, host)
    svc = _service_on(site, host, PLACE_TYPE)
    where = f"service {svc.name}"
    pub = svc.publish[0] if svc.publish else None
    gated = pub is not None and pub.auth[0] == "oidc"
    no_gate = Refusal(f"{where}: place has no login of its own; publish it through the proxy "
                      "with auth: {oidc: {groups: [...]}}")
    admins = standing_groups(site, right_group(site, host, "place-administration") or "")
    admitted = (standing_groups(site, *gate_groups(site, svc.name, pub.auth[1]))
                if gated else [])
    external = external_issuer(site)
    google = external is not None and external.groups_api == "google"

    def named(group: str) -> str:
        return group_mail(site, group) if google else group

    def secret(key: str) -> Any:
        return Lookup(f"service/{svc.name}/{key}") if gated else no_gate

    known: list[str] = []
    missing: list[str] = []
    for seat in sorted(place_seats(site)):
        line = _host_key_line(site, seat)
        if isinstance(line, Refusal):
            missing.append(line.why)
        else:
            known.append(f"{fqdn(site, seat) or seat} {line}")
    metrics = _url(site, host, "prometheus", "http", "/prometheus")
    return {
        "place_release": _release(site, host, svc),
        "place_binding": _release(site, host, svc, "binding"),
        "place_kit_prefix": _kit_prefix(site, host),
        "place_uv_bin": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_bin"),
        "place_uv_extra_args": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_extra_args"),
        "place_python_mirror": _level_value(site, host, f"{HOST_KIT}.host_kit_python_mirror"),
        "place_http_port": _port(svc, "http"),
        "place_server_name": f"{pub.names[0]}.{site.info.base_domain}" if gated else no_gate,
        "place_oidc_issuer": idp_issuer(site).url if gated else no_gate,
        "place_client_id": _client_id(site, svc.name) if gated else no_gate,
        "place_client_secret": secret("oidc-client-secret"),
        "place_cookie_secret": secret("cookie-secret"),
        "place_oauth2_provider": "google" if google else "oidc",
        "place_allowed_groups": [named(g) for g in admitted] if gated else no_gate,
        "place_google_admin_email": (external.admin_email or "") if google else "",
        "place_google_service_account": (
            Lookup(f"site/provider/{external.name}/service-account") if google else ""),
        "place_login_domain": site.info.base_domain if google else "",
        "place_login_addresses": _place_logins(site) if google else [],
        "place_admin_groups": [named(g) for g in admins],
        "place_import": (
            _place_import(site, host, svc, named, admins, admitted) if gated else no_gate),
        "place_ssh_user": PLACE_ACCOUNT,
        "place_ssh_key_ref": f"account/{PLACE_ACCOUNT}/ssh-key",
        "place_known_hosts": Refusal("; ".join(missing)) if missing else known,
        "place_token_ttl": svc.params["token_ttl"],
        "place_prometheus_url": metrics or Refusal(
            f"{where}: the dcv adapter reads the seats' state from the metrics server; the "
            "site has no prometheus service"),
    }


def bind_seat_manager(site: Site, host: str) -> dict[str, Any]:
    """The service's account with its keytab and realm, the sign-in at the site's IdP under the
    publication's path, the metrics server the seats' state comes from, the trusted segments'
    prefixes, the port and the kit's uv."""
    from .idp import clients, idp_issuer, idp_service

    require_host(site, host)
    svc = _service_on(site, host, SEAT_MANAGER_TYPE)
    where = f"service {svc.name}"
    name = str(svc.params["account"])
    acct = active_accounts(site).get(name)
    account: Any = name if acct is not None and KEYTAB_AUTH in acct.auth else Refusal(
        f"{where}: account {name} is no identity account with auth {KEYTAB_AUTH}")
    realm_of: Any = realm(site).name if realm_member(site, host) else Refusal(
        f"{where}: host {host} is no realm member; the account's ticket and the seats' GSSAPI "
        "logins need the realm's client")
    no_idp = Refusal(f"{where}: the seat manager signs in at the site's own IdP; the site has "
                     "none with a public publication")
    client = next((c for c in clients(site)[0] if c.id == svc.name and c.kind == "sso"), None)
    issuer = idp_issuer(site) if idp_service(site) is not None and client else None
    group = str(svc.params["entitled_group"])
    shared = str(svc.params["shared_account"])
    nets: Any = []
    for seg_name in svc.params["trusted_segments"]:
        seg = site.segments.get(seg_name)
        if seg is None:
            nets = Refusal(f"{where}: trusted segment {seg_name} is no segment")
            break
        nets += [str(seg.prefix)] + ([str(seg.prefix6)] if seg.prefix6 else [])
    return {
        "seat_manager_account": account,
        "seat_manager_keytab_ref": f"account/{ref_entity(name)}/keytab",
        "seat_manager_realm": realm_of,
        "seat_manager_secret_key": Lookup(f"service/{svc.name}/secret-key"),
        "seat_manager_url_prefix": (svc.publish[0].path or "") if svc.publish else "",
        "seat_manager_oidc_client_id": svc.name if issuer else no_idp,
        "seat_manager_oidc_client_secret": Lookup(client.secret_ref)
        if issuer and client and client.secret_ref else no_idp,
        "seat_manager_oidc_redirect_uri": client.redirect_uris[0] if issuer and client
        else no_idp,
        "seat_manager_idp_url": issuer.url.removesuffix(f"/realms/{issuer.realm}")
        if issuer else no_idp,
        "seat_manager_idp_realm": issuer.realm if issuer else no_idp,
        "seat_manager_entitled_group": group if group in site.identity.groups else Refusal(
            f"{where}: entitled_group {group} is no identity group"),
        "seat_manager_prometheus_url": _url(site, host, "prometheus", "http", "/prometheus")
        or Refusal(f"{where}: the seats' state comes from the metrics server; the site has "
                   "no prometheus service"),
        "seat_manager_trusted_networks": nets,
        "seat_manager_shared_account": shared if not shared or getattr(
            active_accounts(site).get(shared), "kind", None) == "shared" else Refusal(
            f"{where}: shared_account {shared} is no shared identity account"),
        "seat_manager_port": _port(svc, "http"),
        "seat_manager_uv_bin": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_bin"),
    }


# site-roles: the camera ports' tuning runs on the kit.
def bind_gige_camera(site: Site, host: str) -> dict[str, Any]:
    """The kit's prefix, whose venv carries the tuning program."""
    require_host(site, host)
    return {"gige_camera_kit_prefix": _kit_prefix(site, host)}


def bind_dcv_exporter(site: Site, host: str) -> dict[str, Any]:
    """The kit's textfile directory, where the seat metrics land."""
    require_host(site, host)
    return {"dcv_exporter_textfile_dir": _textfile_dir(site, host)}


def bind_user_proxy(site: Site, host: str) -> dict[str, Any]:
    """The kit's textfile directory, where the proxy metrics land."""
    require_host(site, host)
    return {"user_proxy_textfile_dir": _textfile_dir(site, host)}


def bind_realtime_tuning(site: Site, host: str) -> dict[str, Any]:
    """The host's isolated CPU set, from its kernel flavour, CPU row and own statement."""
    return {"realtime_tuning_isolated_cpus": [str(c) for c in isolated_cpus(site, host)]}


def bind_ethercat_cap(site: Site, host: str) -> dict[str, Any]:
    """The group whose entitlement brings the fieldbus ports on the host."""
    require_host(site, host)
    group = right_group(site, host, "fieldbus-ports")
    if group is None:
        # The right lands wherever the role runs once fieldbus-use is in force: only a site with
        # no host of the class realtime, the role coming from a site class's profile, gets here.
        return {"ethercat_cap_groups": Refusal(
            f"host {host}: runs fundament.workstation.ethercat_cap, and the entitlement "
            "fieldbus-use that brings right fieldbus-ports is not in force, as no host has the "
            "class realtime; declare a site entitlement in identity.yml bringing the right to "
            "the host's class")}
    return {"ethercat_cap_groups": standing_groups(site, group)}


def bind_dcv_license_server(site: Site, host: str) -> dict[str, Any]:
    """The service's two slots, which a second instance points at one license with shared_slots."""
    serving = [s for s in site.services.values()
               if s.type == DCV_LICENSE_TYPE and host in providers(site, s.name)]
    if not serving:
        why = f"host {host}: no {DCV_LICENSE_TYPE} service names this host"
        return {"dcv_license_server_license": Refusal(why),
                "dcv_license_server_isv_settings": Refusal(why),
                "dcv_license_server_port": Refusal(why)}
    svc = serving[0]
    return {"dcv_license_server_license": Lookup(f"service/{svc.name}/{DCV_LICENSE_FILE}"),
            "dcv_license_server_isv_settings": Lookup(f"service/{svc.name}/{DCV_ISV_SETTINGS}"),
            "dcv_license_server_port": _rlm_port(svc)}
# --- network collection -------------------------------------------------------------


def bind_workstation_network(site: Site, host: str) -> dict[str, Any]:
    """The group whose entitlement brings NetworkManager's actions on the host."""
    require_host(site, host)
    group = right_group(site, host, "network-connections")
    if group is None:
        # As for the fieldbus ports: the role came from a site class's profile alone.
        return {"workstation_network_groups": Refusal(
            f"host {host}: runs fundament.network.workstation_network, and the entitlement "
            "network-admin that brings right network-connections is not in force, as no host "
            "has the class workstation; declare a site entitlement in identity.yml bringing "
            "the right to the host's class")}
    return {"workstation_network_groups": standing_groups(site, group)}


_INTERFACES = "fundament.network.network_interfaces"
_CONVERGE = "fundament.network.opnsense_converge"
_BOOTSTRAP = "fundament.network.opnsense_bootstrap"
# The type's own default when the site declares no firewall-gui service.
_GUI_TYPE = "firewall-gui"


MESH_DRIVERS = frozenset({"netbird"})


def bind_mesh_peer(site: Site, host: str) -> dict[str, Any]:
    """The mesh the host peers in: its provider's management URL and setup key
    (a lookup of the provider's slot, in the peer's scope), the peer's name in the mesh, the
    prefixes of the segments it routes and the exit flag; the peer's own mesh address is the
    client's, reported by the role. A driver the product does not ship is a refusal."""
    require_host(site, host)
    svc = next(s for s in site.services.values()
               if s.type == "mesh-peer" and host in providers(site, s.name))
    name = svc.params["provider"]
    spec = site.info.providers[name]
    driver = spec.get("driver")
    if driver not in MESH_DRIVERS:
        refusal = Refusal(f"host {host}: mesh provider {name} has driver {driver!r}; the "
                          f"product ships {', '.join(sorted(MESH_DRIVERS))}")
        return {k: refusal for k in ("mesh_peer_management_url", "mesh_peer_setup_key",
                                     "mesh_peer_hostname", "mesh_peer_routes",
                                     "mesh_peer_exit_node", "mesh_peer_dns",
                                     "mesh_peer_resolver_servers", "mesh_peer_resolver_search")}
    routes = []
    for seg in svc.params.get("routes") or ():
        segment = site.segments[seg]
        routes.append(str(segment.prefix))
        if segment.prefix6 is not None:
            routes.append(str(segment.prefix6))
    return {
        "mesh_peer_management_url": str(spec.get("management") or ""),
        "mesh_peer_setup_key": Lookup(f"site/provider/{name}/setup-key"),
        "mesh_peer_hostname": host,
        "mesh_peer_routes": routes,
        "mesh_peer_exit_node": bool(svc.params.get("exit_node")),
        # The client manages DNS only where the host chose this mesh's resolver.
        "mesh_peer_dns": resolver_choice(site, host) == ResolverChoice("mesh", name),
        **_mesh_peer_resolver(site, host),
    }


def _mesh_peer_resolver(site: Site, host: str) -> dict[str, list[str]]:
    """The resolver file a product role writes on the host, which the peer writes again
    after its DNS switch: the node role's, with the node role's values; none elsewhere."""
    from .profile_table import role_list

    node = _node_resolver(site, host) if any(
        e.role == "fundament.virt.proxmox" for e in role_list(site, host)) else {}
    servers = node.get("proxmox_dns_servers")
    writes = node.get("proxmox_resolver_owner") == "product" and isinstance(servers, list) \
        and servers
    return {"mesh_peer_resolver_servers": list(servers) if writes else [],
            "mesh_peer_resolver_search": list(node["proxmox_dns_search"]) if writes else []}


def bind_network_interfaces(site: Site, host: str) -> dict[str, Any]:
    """The pins, the netplan and the uplink of a host, or a refusal where it has no uplink."""
    require_host(site, host)
    up = uplink_of(site.hosts[host], site_addresses(site))
    if up is None:
        why = Refusal(f"host {host}: no uplink (no lease and no interface marked uplink); the "
                      "netplan would bring it up off the network")
        return {"network_interfaces_pins": why, "network_interfaces_netplan": why,
                "network_interfaces_uplink": why, "network_interfaces_egress": why}
    bond = _level_value(site, host, f"{_INTERFACES}.network_interfaces_bond_parameters")
    return {"network_interfaces_pins": pins(site, host),
            "network_interfaces_netplan": netplan(site, host, bond),
            "network_interfaces_uplink": up,
            "network_interfaces_egress": uplink_egress(site, host)}


def bind_interface_pinning(site: Site, host: str) -> dict[str, Any]:
    """A hypervisor's pins; its interfaces file is the proxmox role's."""
    require_host(site, host)
    return {"interface_pinning_pins": pins(site, host)}


def bind_lldp(site: Site, host: str) -> dict[str, Any]:
    """The advertised description, the kit's textfile directory, and the pattern leaving out the
    ports the model gives a role: a mis-patched fieldbus link stays invisible by design. On a
    node with a roaming uplink the pattern lists its home ports instead, so a port the table
    does not know (a venue's), or the one `away` releases, never speaks LLDP."""
    h = require_host(site, host)
    left_out = [i.name for i in h.interfaces or () if i.role]
    pattern = ["*", *(f"!{n}" for n in left_out)]
    if h.roaming_uplink is not None:
        pattern = [n for n in roaming_uplink(site, host).ports if n not in left_out] or ["!*"]
    return {"lldp_system_description": f"{site.info.name} {host}",
            "lldp_textfile_dir": _level_value(site, host, f"{HOST_KIT}.host_kit_textfile_dir"),
            "lldp_interface_pattern": ",".join(pattern)}


def bind_roaming_uplink(site: Site, host: str) -> dict[str, Any]:
    """A travelling node's roaming uplink (`hostnet.roaming_uplink`): which kinds it takes,
    the home ports the wired match leaves out, and the sources it masquerades."""
    found = roaming_uplink(site, host)
    return {"roaming_uplink_wired": found.wired, "roaming_uplink_wireless": found.wireless,
            "roaming_uplink_ports": list(found.ports),
            "roaming_uplink_sources": list(found.sources)}


def _address_prefix(address: str, cidr: str, listener: bool) -> str:
    """A listener holds its segment's prefix length, a host that dials holds a host route: the
    peers' routes are their allowed addresses, and wg-quick would otherwise route the whole
    segment into the tunnel."""
    return cidr if listener else f"{address}/{'32' if ':' not in address else '128'}"


def _host_route(address: Any) -> list[str]:
    return [f"{a}/{'128' if ':' in a else '32'}" for a in (address.address, address.address6) if a]


def _estate_peers(site: Site, host: str, iface: Any) -> list[tuple[str, str, list[str], str | None,
                                                                   int | None]]:
    """The peers an estate's node tunnel adds to the interface of its two rows: on the anchor
    the management peer, on the management host the anchor with the tunnel's destinations.
    (host, its interface, allowed, endpoint, keepalive); booked nodes are no model hosts and
    arrive at run time."""
    out = []
    everyone = site_addresses(site)
    for estate in site.cloud.estates.values():
        tunnel = node_tunnel(site, estate.name)
        rows = sorted((a for a in everyone if a.segment == estate.tunnel), key=lambda a: a.index)
        if tunnel.management_peer is None or not any(
                a.owner == host and a.interface == iface.name for a in rows[:2]):
            continue
        anchor, manager = rows[0], rows[1]
        if anchor.owner == host:
            out.append((manager.owner, str(manager.interface), _host_route(manager), None, None))
        else:
            out.append((anchor.owner, str(anchor.interface),
                        [*_host_route(anchor), *tunnel.destinations],
                        f"{tunnel.endpoint}:{tunnel.port}", tunnel.keepalive))
    return out


def wireguard_tunnel(site: Site, host: str, iface: Any,
                     addrs: list[Any]) -> dict[str, Any] | Refusal:
    """One wireguard interface as the role renders it: its addresses, listen port, MTU and
    peers, each with the public half the store wrote, the prefixes the model routes to it and
    its own address on this tunnel's segments (the far end of the tunnel)."""
    where = f"host {host}: wireguard interface {iface.name}"
    own = [a for a in addrs if a.interface == iface.name]
    if not own:
        return Refusal(f"{where} has no attachment on a tunnel segment; the tunnel has no address")
    segments = {a.segment for a in own}
    everyone = site_addresses(site)
    wanted = []  # (peer host, its interface, allowed, endpoint address:port, keepalive)
    for peer in wireguard_peers(site, host, iface.name):
        far = [r for a in host_addresses(everyone, peer.host)
               if a.interface == peer.interface and a.segment in segments for r in _host_route(a)]
        endpoint = None
        if peer.endpoint is not None:
            if not peer.port:
                return Refusal(f"{where}: peer {peer.host} is dialled but its interface "
                               f"{peer.interface} has no listen_port")
            endpoint = (f"[{peer.endpoint}]" if ":" in peer.endpoint else peer.endpoint)
            endpoint += f":{peer.port}"
        wanted.append((peer.host, peer.interface, [*far, *peer.allowed], endpoint, peer.keepalive))
    wanted += _estate_peers(site, host, iface)
    if not wanted and not iface.listen_port:
        return Refusal(f"{where} has no peer and no listen_port; state the peer it dials or the "
                       "port it listens on")
    peers = []
    for peer_host, peer_if, allowed, endpoint, keepalive in wanted:
        public = site.wireguard_public.get((peer_host, peer_if))
        if public is None:
            return Refusal(
                f"{where}: {public_file(site, f'host/{peer_host}/wireguard-{peer_if}')} is "
                f"missing; `fundament secret init{site_option(site)} "
                f"host/{peer_host}/wireguard-{peer_if}` writes it, commit the file to the site")
        entry: dict[str, Any] = {"name": peer_host, "public_key": public,
                                 "allowed": list(dict.fromkeys(allowed))}
        if endpoint is not None:
            entry["endpoint"] = endpoint
            if _named(endpoint):
                entry["endpoint_named"] = True
        if keepalive:
            entry["keepalive"] = keepalive
        peers.append(entry)
    listener = bool(iface.listen_port)
    tunnel: dict[str, Any] = {
        "name": iface.name,
        "addresses": [_address_prefix(a.address, a.cidr, listener) for a in own]
        + [_address_prefix(a.address6, a.cidr6, listener) for a in own if a.address6 and a.cidr6],
        "peers": peers}
    if iface.listen_port:
        tunnel["listen_port"] = iface.listen_port
    if iface.mtu:
        tunnel["mtu"] = iface.mtu
    return tunnel


def bind_wireguard(site: Site, host: str) -> dict[str, Any]:
    """Every wireguard interface of the host, rendered from the model: the address, listen
    port and peers of each, which of them are dialled by name, the slot of its private key
    (`host/<host>/wireguard-<name>`, which `fundament secret init` makes), and the kit whose
    program resolves those names again."""
    h = require_host(site, host)
    addrs = host_addresses(site_addresses(site), host)
    names = [i for i in h.interfaces or () if i.type == "wireguard"]
    tunnels = [wireguard_tunnel(site, host, i, addrs) for i in names]
    refused = next((t for t in tunnels if isinstance(t, Refusal)), None)
    return {"wireguard_tunnels": refused or tunnels,
            "wireguard_keys": {i.name: Lookup(f"host/{host}/wireguard-{i.name}") for i in names},
            "wireguard_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix")}


def bind_wg_fallback_ssh(site: Site, host: str) -> dict[str, Any]:
    """The kit's prefix and textfile directory, for the watchdog and its metric; on the site's
    IKEv2 responder the unit whose absence opens the door."""
    from .responder import UNIT

    require_host(site, host)
    return {"wg_fallback_ssh_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
            "wg_fallback_ssh_textfile_dir": _level_value(
                site, host, f"{HOST_KIT}.host_kit_textfile_dir"),
            "wg_fallback_ssh_unit": UNIT if ikev2_responder(site, host) else ""}


def _gui_port(site: Site, host: str) -> int:
    for svc in site.services.values():
        if svc.type == _GUI_TYPE and host in providers(site, svc.name):
            return svc.endpoints[0].ports.first
    return site.catalogue.service_types[_GUI_TYPE].endpoints[0].ports.first


def _management_address(site: Site, host: str) -> str | None:
    """The host's address on a management segment."""
    return next((a.address for a in host_addresses(site_addresses(site), host)
                 if site.segments[a.segment].role == "management"), None)


def _way_in(site: Site, host: str) -> dict[str, Any]:
    """What the converge's own session arrives on: the box's addresses and the ports of its
    SSH daemon and GUI. A stale rule to these is never deleted unasked."""
    records = host_addresses(site_addresses(site), host)
    addresses = {str(ipaddress.ip_interface(v).ip) for a in records
                 for v in (a.address, a.address6) if v}
    ssh = site.catalogue.service_types["ssh"].endpoints[0].ports.first
    return {"addresses": sorted(addresses), "ports": [ssh, _gui_port(site, host)]}


def _api_url(site: Site, host: str, delegate: str) -> str | Refusal:
    """Over loopback when the calls run on the box, else on its management address."""
    port = _gui_port(site, host)
    if not delegate:
        return f"https://127.0.0.1:{port}"
    address = _management_address(site, host)
    if address is None:
        return Refusal(f"host {host}: the API calls run on {delegate}, and the appliance holds no "
                       "address on a management segment to reach them on")
    return f"https://{address}:{port}"


def bind_opnsense_converge(site: Site, host: str) -> dict[str, Any]:
    """The items, roots and patches of the areas the model owns on this box, its URL and pair,
    the site's time zone, which dates its firmware check, and a delivered box's subscription
    and root password slots (a router VM's key and root hash are its bootstrap's)."""
    h = require_host(site, host)
    def value(option: str) -> Any:
        return _level_value(site, host, f"{_CONVERGE}.opnsense_converge_{option}")

    tag, prefix = value("tag"), value("seed_prefix")
    areas = opnsense.written_areas(site, value("areas"))
    items: Any = opnsense.items(site, host, tag, prefix, areas)
    # The CAs' public halves are read after the load's checks: a site that has not run the
    # gate loads, and the run is refused.
    if "trust" in areas:
        from .ca import signer
        from .vpn import box_segments

        takes = bool(box_segments(site, host))
        for needed, half, label, run in (
                (True, site.site_ca_cert, "the site CA", "x509.pub is missing; run the secret "
                 "gate"),
                (takes, site.site_ca_vpn, "the VPN CA", "vpn.pub is missing; run the secret "
                 "gate"),
                (takes and signer(site) is not None, site.site_ca_intermediate,
                 "the online signer", "intermediate.pub is missing; run `fundament play "
                 "identity.ca_intermediate`")):
            if needed and half is None:
                items = Refusal(f"host {host}: the trust area imports {label} and "
                                f"public/site/ca/{run} and commit the public half")
                break
    return {
        "opnsense_converge_url": _api_url(site, host, value("delegate")),
        "opnsense_converge_api_key": Lookup(f"host/{host}/api-key"),
        "opnsense_converge_api_secret": Lookup(f"host/{host}/api-secret"),
        "opnsense_converge_disposable": h.disposable,
        "opnsense_converge_items": items,
        "opnsense_converge_way_in": _way_in(site, host),
        "opnsense_converge_settings": opnsense.settings(site, host, areas),
        "opnsense_converge_patches": opnsense.patches(site, host, areas),
        "opnsense_converge_subnets": opnsense.subnet_prefixes(site, host, prefix),
        "opnsense_converge_owned": opnsense.owned(site, host, prefix),
        "opnsense_converge_crl": opnsense.signer_crl(site, host, tag, prefix, areas),
        "opnsense_converge_timezone": site.info.timezone,
        "opnsense_converge_subscription_slot":
            f"host/{host}/firmware-subscription" if h.placement is None else "",
        "opnsense_converge_root_password_slot":
            f"host/{host}/root-password" if h.placement is None else "",
        "opnsense_converge_snapshot_slot": f"host/{host}/config-snapshot",
    }


def bind_opnsense_bootstrap(site: Site, host: str) -> dict[str, Any]:
    """What the write-once seed of a router VM carries. The next hop is the default route's
    gateway, the admin source the carrier's address on that segment: the one address the
    automation arrives from."""
    h = require_host(site, host)
    addrs = site_addresses(site)
    out = default_of(site, h, addrs)
    next_hop = gateway(site, out.segment)[0] if out is not None else None
    hop = reach_hop(site, host)
    carrier = hop[1].address if hop and out and hop[1].segment == out.segment else None
    mgmt = next((a for a in host_addresses(addrs, host)
                 if site.segments[a.segment].role == "management"), None)
    zone = site.segments[mgmt.segment].zone if mgmt is not None else None
    firmware = _level_value(site, host, f"{_BOOTSTRAP}.opnsense_bootstrap_firmware_type")
    automation = site.automation_public
    return {
        "opnsense_bootstrap_hostname": host,
        "opnsense_bootstrap_domain": f"{zone}.{site.info.base_domain}" if zone
        else site.info.base_domain,
        "opnsense_bootstrap_timezone": site.info.timezone,
        "opnsense_bootstrap_webgui_port": _gui_port(site, host),
        "opnsense_bootstrap_interfaces": {"nics": opnsense.seed_interfaces(site, host)},
        "opnsense_bootstrap_wan_gateway": next_hop or Refusal(
            f"host {host}: no default route; the box would have no path off its segments"),
        "opnsense_bootstrap_admin_source": carrier or Refusal(
            f"host {host}: its carrier (reach) holds no address on the default route's segment; "
            "the seed's one rule would admit nobody"),
        "opnsense_bootstrap_api_key": Lookup(f"host/{host}/api-key"),
        "opnsense_bootstrap_api_secret": Lookup(f"host/{host}/api-secret"),
        "opnsense_bootstrap_root_password_hash": Lookup(f"host/{host}/root-password-hash"),
        "opnsense_bootstrap_root_authorized_keys": ([automation] if automation else [])
        + list(root_keys(site, host)) or Refusal(
            f"host {host}: no key for root; the box could not be reached after the reboot"),
        "opnsense_bootstrap_probe_host": h.reach or "",
        "opnsense_bootstrap_firmware_subscription": Lookup(
            f"host/{host}/firmware-subscription") if firmware == "business" else "",
    }


def _portal_rows(site: Site, host: str) -> dict[str, Any]:
    served = opnsense.served_segments(site, host)
    out = {}
    for seg in served:
        portal = site.segments[seg].portal
        if portal is None or "sso" not in portal:
            continue
        origin = portal["sso"]["origin"]
        external = external_issuer(site) is not None
        # An external issuer assigns the id, which goes onto the appliance by hand with the
        # secret; the uploaded page reads none.
        client = "" if external else f"portal-{seg}"
        deauth = f"{origin}/?do=deauth"
        # google-sso: an external issuer offers no RP-initiated logout; the portal goes
        # straight to its network teardown.
        logout = deauth if external else (
            f"{idp_issuer(site).url}/protocol/openid-connect/logout?client_id={client}"
            f"&post_logout_redirect_uri={quote(deauth, safe='/')}")
        out[portal["template"]] = {
            "title": site.info.name, "zone_id": portal.get("zone_id", 0),
            "landing": portal.get("landing", origin), "origin": origin,
            "issuer": idp_issuer(site).url, "client_id": client, "logout": logout}
    return out


def bind_opnsense_captive_portal(site: Site, host: str) -> dict[str, Any]:
    """The appliance's API URL and key pair, and the portals of the segments it gateways."""
    require_host(site, host)
    delegate = _level_value(
        site, host, "fundament.network.opnsense_captive_portal.opnsense_captive_portal_delegate")
    return {"opnsense_captive_portal_url": _api_url(site, host, delegate),
            "opnsense_captive_portal_api_key": Lookup(f"host/{host}/api-key"),
            "opnsense_captive_portal_api_secret": Lookup(f"host/{host}/api-secret"),
            "opnsense_captive_portal_portals": _portal_rows(site, host)}


# fundament.observability: the hubs take the domains' contributions from the model, and
# each role its service's facts.
TEXTFILE_DIR = f"{HOST_KIT}.host_kit_textfile_dir"
KIT_PREFIX = f"{HOST_KIT}.host_kit_prefix"
# The ssh port a mirror dials: the ssh service type's own.
_SSH_PORT = 22
LOG_PULL_ACCOUNT = "log-pull"
CERT_PUSH_ACCOUNT = "cert-push"  # the acme-issuer type's push receiver
# A log-source pack's freshness series are the puller's, not the source's: the sink's host.
_PACK_HOST_TYPE = {"log-pull": "syslog"}


def providers_of(site: Site, stype: str) -> list[str]:
    """The providers of every service of a type, in service-table order, each once."""
    return list(dict.fromkeys(h for s in site.services.values() if s.type == stype
                              for h in providers(site, s.name)))


def provides(site: Site, host: str, stype: str) -> bool:
    return host in providers_of(site, stype)


def _service_on(site: Site, host: str, stype: str) -> Any:
    return next(s for s in site.services.values()
                if s.type == stype and host in providers(site, s.name))


def _port(svc: Any, endpoint: str) -> int:
    return next(e for e in svc.endpoints if e.name == endpoint).ports.first


def _reach(site: Site, host: str) -> str:
    """How another host reaches `host`: its FQDN, else its first address."""
    return fqdn(site, host) or next(iter(own_addresses(site, host)), host)


def _hub(site: Site, host: str, stype: str, endpoint: str) -> str:
    """host:port of a hub from `host`, loopback when it runs there; empty without one."""
    for svc in site.services.values():
        if svc.type == stype and (hubs := providers(site, svc.name)):
            name = "localhost" if host in hubs else _reach(site, hubs[0])
            return f"{name}:{_port(svc, endpoint)}"
    return ""


def _url(site: Site, host: str, stype: str, endpoint: str, path: str = "") -> str:
    hub = _hub(site, host, stype, endpoint)
    return f"http://{hub}{path}" if hub else ""


def _units_regex(units: Any) -> str:
    return "|".join(u.replace(".", "[.]") for u in units)


def _targets(site: Site) -> list[Any]:
    from .query import scrape_targets

    # The metrics server scrapes what is installed; a planned host's target would be down
    # until its installation, and its flows stay in the rule set (`derived._scrapes`).
    return [t for t in scrape_targets(site) if not site.hosts[t.host].planned]


def _mountstats_target(site: Site, t: Any) -> bool:
    """A node exporter on a host that mounts NFS: it runs the mountstats collector and the
    alert on that collector watches it. Only a node exporter publishes a client's mountstats,
    under whatever job it has."""
    return site.services[t.service].type == "node-exporter" and bool(nfs_mounts(site, t.host))


def bind_node_exporter(site: Site, host: str) -> dict[str, Any]:
    """The kit's paths, the host's monitored units and collectors, the scrape sources, the
    mountstats collector of a scraped NFS client, and a cloud VM's listener on its scrape
    address: its port is invisible on the public one."""
    from .operations import host_collectors, monitored_units

    h = require_host(site, host)
    target = next((t for t in _targets(site) if t.host == host and t.job == "node"), None)
    bind_one = h.kind == "cloud_vm" and target is not None
    return {
        "node_exporter_textfile_dir": _level_value(site, host, TEXTFILE_DIR),
        "node_exporter_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "node_exporter_allow_from": list(dict.fromkeys(
            a for s in providers_of(site, "prometheus") for a in own_addresses(site, s))),
        "node_exporter_systemd_units": _units_regex(monitored_units(site, host)),
        "node_exporter_listen_address": f"{target.address}:{target.port}" if bind_one else ":9100",
        "node_exporter_restart": "on-failure" if bind_one else "",
        "node_exporter_collectors": host_collectors(site, host),
        "node_exporter_mountstats": any(
            _mountstats_target(site, t) for t in _targets(site) if t.host == host),
    }


def _pack_host(site: Site, pack: str, sources: tuple[str, ...]) -> str:
    from .people import entry_hosts

    if pack in _PACK_HOST_TYPE:
        hosts = providers_of(site, _PACK_HOST_TYPE[pack])
    else:
        hosts = [h for entry in sources for h in entry_hosts(site, entry)]
    return hosts[0] if hosts else ""


def _has_units(site: Site, entry: BackupEntry) -> bool:
    """Whether the entry's host installs its units: not a non-writer, and not while the entry
    waits for planned hosts. The `backup` pack watches no other entry."""
    return entry in backups_on(site, entry.host) and bool(
        _level_value(site, entry.host, f"{ROLES_STORAGE}.backup.backup_writer"))


def _watched_verbs(site: Site, entry: BackupEntry) -> list[dict[str, Any]]:
    """The entry's prune, check and verify units as the `backup` pack watches them, and the
    cold restore, which runs on the host its `cold_restore` names: that job states its host."""
    watched = [{"verb": verb, "stem": name, "unit": f"{name}.service", "stale_after": stale_after,
                "stale_seconds": _seconds(stale_after, f"backup {entry.name} {verb}")}
               for verb, name, stale_after in backup_plan.verb_jobs(entry)]
    if entry.cold_restore and entry in cold_restores_on(site, entry.cold_restore["host"]):
        stale_after = str(entry.cold_restore["stale_after"])
        watched.append({"verb": "cold restore", "stem": backup_plan.cold_job(entry),
                        "unit": f"{backup_plan.cold_job(entry)}.service",
                        "host": entry.cold_restore["host"], "cold": True,
                        "stale_after": stale_after,
                        "stale_seconds": _seconds(stale_after,
                                                  f"backup {entry.name} cold_restore")})
    return watched


def bind_prometheus(site: Site, host: str) -> dict[str, Any]:
    """The derived targets, the active packs, and what the generated packs read."""
    from .operations import monitored_units, observability_contributions, presence

    require_host(site, host)
    jobs: dict[str, Any] = {}
    nfs_clients: dict[str, list[str]] = {}
    for t in _targets(site):
        if _mountstats_target(site, t):
            nfs_clients.setdefault(t.job, []).append(t.host)
        labels = {"instance": t.host, "service": t.service,
                  "placement": t.placement or t.host, "class": ",".join(t.classes)}
        if hypervisor(site, t.host):
            labels["guests"] = "true"
        spec = jobs.setdefault(t.job, {"path": t.path, "targets": []})
        spec["targets"].append({"target": f"{t.address}:{t.port}", "labels": labels})
    scraped = [t["labels"]["instance"] for t in jobs.get("node", {}).get("targets", [])]
    found = observability_contributions(site)
    obs = site.observability
    base = obs.runbook_base or "doc"
    declared = [site.jobs[j] for j in sorted(site.jobs)]
    return {
        "prometheus_retention": f"{obs.retention.get('metrics_days', 90)}d",
        "prometheus_retention_size": str(obs.retention.get("metrics_size", "20GB")),
        "prometheus_alertmanager_target": _hub(site, host, "alerting", "http"),
        "prometheus_scrape_jobs": jobs,
        "prometheus_rule_packs": {
            pack: {**params, "host": _pack_host(site, pack, found.sources.get(pack, ()))}
            for pack, params in found.rules.items()},
        "prometheus_expected_up": [h for h in scraped if presence(site, h) == "always"],
        "prometheus_on_demand": [h for h in scraped if presence(site, h) == "on-demand"],
        "prometheus_hypervisors": [h for h in scraped if hypervisor(site, h)],
        "prometheus_nfs_clients": nfs_clients,
        "prometheus_watched_units": _units_regex(dict.fromkeys(
            u for h in scraped for u in monitored_units(site, h))),
        "prometheus_jobs": {j.name: {
            "host": j.host, "description": j.description,
            "runbook": j.runbook or base,
            "schedules": [{
                "stem": f"{j.name}-{s.mode}" if s.mode else j.name,
                "unit": f"{j.name}-{s.mode}.service" if s.mode else f"{j.name}.service",
                "stale_after": s.stale_after,
                "stale_seconds": _seconds(s.stale_after, f"job {j.name}"),
            } for s in j.schedules]} for j in declared},
        "prometheus_backups": {name: {
            "host": e.host, "target": backup_plan.ledger_target(e),
            "snapshots": backup_plan.snapshots_command(e),
            "stale_after": str(e.settings.get("stale_after", "2d")),
            "stale_seconds": _seconds(str(e.settings.get("stale_after", "2d")), f"backup {name}"),
            "runbook": str(e.settings.get("runbook") or base),
            "check": e.check is not None,
            "jobs": _watched_verbs(site, e),
        } for name, e in site.backups.entries.items() if _has_units(site, e)},
        "prometheus_runbook_base": base,
    }


def _mails(site: Site, logins: Any) -> list[str]:
    return [site.persons[p].mail for p in logins
            if p in site.persons and site.persons[p].enabled and site.persons[p].mail]


def _chat_stream(chat: Any) -> str | Refusal:
    """The stream of the chat receiver; empty without one."""
    if chat is None:
        return ""
    stream: str | Refusal = str(chat.settings.get("stream", "")) if chat.driver == "zulip" else (
        Refusal(f"receiver {chat.name}: driver {chat.driver} has no bridge; the product ships "
                "zulip"))
    return Refusal(f"receiver {chat.name}: settings carry no stream") if stream == "" else stream


def bind_alertmanager(site: Site, host: str) -> dict[str, Any]:
    """The receivers, each off unless declared: "no receiver" is silence (decision 23 (1))."""
    require_host(site, host)
    obs = site.observability
    domain = site.info.base_domain
    relay = mail_relay(site)
    digest = obs.receivers.get((obs.digest or {}).get("receiver", ""))
    chat, issues = alert_receiver(site, "chat"), alert_receiver(site, "issues")
    stream = _chat_stream(chat)
    subscribers: list[str] = []
    if chat is not None:
        group = [p.login for p in site.persons.values() if chat.group in (p.groups or ())]
        subscribers = _mails(site, (*chat.persons, *group))
    ui = ""
    board = next((s for s in site.services.values() if s.type == "dashboards" and s.publish), None)
    if board is not None:
        pub = board.publish[0]
        ui = f"https://{pub.names[0]}.{domain}{pub.path or ''}/alerting"
    return {
        "alertmanager_ui_url": ui,
        "alertmanager_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "alertmanager_smtp_smarthost": relay.smarthost if relay else "",
        "alertmanager_smtp_tls": relay.tls if relay else "starttls",
        "alertmanager_smtp_hello": host_name_fqdn(site, host) if relay else "",
        "alertmanager_smtp_user": (relay.user or "") if relay else "",
        "alertmanager_smtp_password": Lookup(relay.password_ref) if relay and relay.user else "",
        "alertmanager_smtp_from": str((digest.settings if digest else {}).get(
            "from", f"alerts@{domain}")),
        "alertmanager_email_to": _mails(site, digest.persons) if digest else [],
        "alertmanager_user_emails": {p.login: p.mail for p in site.persons.values()
                                     if p.enabled and p.mail},
        "alertmanager_github_repo": str(issues.settings.get("repo", "")) if issues else "",
        "alertmanager_github_token": Lookup(f"site/alerting/{issues.name}/token") if issues else "",
        "alertmanager_zulip_stream": stream,
        "alertmanager_zulip_subscribers": subscribers,
        # A blob: secret_file places it.
        "alertmanager_zulip_rc_ref": f"site/alerting/{chat.name}/bot" if chat else "",
    }


def bind_grafana(site: Site, host: str) -> dict[str, Any]:
    """The hubs' URLs, the active dashboards, the admin slot, single sign-on where an identity
    provider carries this service's client."""
    from .idp import clients, has_issuer, idp_issuer, idp_service
    from .operations import observability_contributions

    require_host(site, host)
    svc = _service_on(site, host, "dashboards")
    client = None
    if has_issuer(site):
        client = next((c for c in clients(site)[0] if c.id == svc.name and c.kind == "sso"), None)
    # google-sso: under an external issuer only Grafana's google provider, which reads the
    # user's groups itself (Cloud Identity API, the user's token); a group is its mail.
    external = external_issuer(site)
    google = external is not None and external.groups_api == "google"
    roles = site.observability.dashboard_roles
    name = (lambda g: group_mail(site, g)) if google else (lambda g: g)
    path = "".join(f"contains(groups[*], '{name(g)}') && '{v}' || "
                   for k, v in (("admin", "Admin"), ("editor", "Editor")) if k in roles
                   for g in standing_groups(site, roles[k]))
    path += "'Viewer'"
    provider: str | Refusal = "keycloak" if idp_service(site) else "google" if google else (
        Refusal(f"service {svc.name}: under an external issuer Grafana signs in through its "
                "google provider; state groups_api: google on the issuer"))
    return {
        "grafana_prometheus_url": _url(site, host, "prometheus", "http", "/prometheus"),
        "grafana_alertmanager_url": _url(site, host, "alerting", "http", "/alertmanager"),
        "grafana_loki_url": _url(site, host, "log-store", "http"),
        "grafana_topology_exporter_url": _url(site, host, "topology-exporter", "http"),
        "grafana_dashboards": list(observability_contributions(site).dashboards),
        "grafana_admin_password": Lookup(f"service/{svc.name}/admin-password"),
        "grafana_oauth_provider": provider if client else "",
        "grafana_oauth_hosted_domain": site.info.base_domain if client and google else "",
        "grafana_oauth_realm_url": idp_issuer(site).url if client and not external else "",
        "grafana_oauth_client_id": _client_id(site, svc.name) if client else "",
        "grafana_oauth_client_secret": Lookup(client.secret_ref)
        if client and client.secret_ref else "",
        "grafana_oauth_role_attribute_path": path if client else "",
    }


def bind_loki(site: Site, host: str) -> dict[str, Any]:
    """The log retention days from observability.yml and the alerting service's URL."""
    require_host(site, host)
    days = int(site.observability.retention.get("logs_days", 30))
    return {"loki_retention_period": f"{days * 24}h",
            "loki_alertmanager_url": _url(site, host, "alerting", "http", "/alertmanager")}


def bind_promtail(site: Site, host: str) -> dict[str, Any]:
    """The push URL of the site's log-store service."""
    require_host(site, host)
    return {"promtail_loki_url": _url(site, host, "log-store", "http", "/loki/api/v1/push")}


def smart_scraped(site: Site, host: str) -> bool:
    """Whether a metrics server of the site reads the host's SMART metrics: it scrapes the
    host's node exporter, which alone publishes the exporter's file, and a parked one reads
    nothing."""
    return any(not site.hosts[p].parked for p in providers_of(site, "prometheus")) and any(
        t.host == host and site.services[t.service].type == "node-exporter"
        for t in _targets(site))


def smart_alert_delivered(site: Site) -> bool:
    """Whether a warning of the `smart` pack reaches a receiver: an alerting service that is
    not parked, and a chat stream or a digest mail with a person and the relay. The routes of
    the alertmanager role send every warning to those and to nothing else."""
    obs = site.observability
    digest = obs.receivers.get((obs.digest or {}).get("receiver", ""))
    chat = isinstance(stream := _chat_stream(alert_receiver(site, "chat")), str) and stream != ""
    mail = (mail_relay(site) is not None and digest is not None
            and bool(_mails(site, digest.persons)))
    return any(not site.hosts[a].parked for a in providers_of(site, "alerting")) and (chat or mail)


def smart_alerted(site: Site, host: str) -> bool:
    """Whether the host's SMART warnings reach someone through the metrics: scraped, and the
    alert has a receiver. Only there smartd is switched off."""
    return smart_scraped(site, host) and smart_alert_delivered(site)


def bind_smart_exporter(site: Site, host: str) -> dict[str, Any]:
    """The kit's textfile directory, where the disk health metrics land, and whether the
    warnings of the `smart` pack reach a receiver: smartd goes only there."""
    require_host(site, host)
    return {"smart_exporter_textfile_dir": _level_value(site, host, TEXTFILE_DIR),
            "smart_exporter_alerted": smart_alerted(site, host)}


def bind_psu_exporter(site: Site, host: str) -> dict[str, Any]:
    """The kit's textfile directory, where the PSU metrics land."""
    require_host(site, host)
    return {"psu_exporter_textfile_dir": _level_value(site, host, TEXTFILE_DIR)}


def bind_nvidia_gpu_exporter(site: Site, host: str) -> dict[str, Any]:
    """The metrics port of the host's gpu-exporter service."""
    require_host(site, host)
    return {"nvidia_gpu_exporter_port": _port(_service_on(site, host, "gpu-exporter"), "metrics")}


def bind_topology_exporter(site: Site, host: str) -> dict[str, Any]:
    """The kit's prefix, the metrics server's URL and the topology-exporter service's
    port."""
    require_host(site, host)
    return {
        "topology_exporter_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "topology_exporter_prometheus_url": _url(site, host, "prometheus", "http", "/prometheus"),
        "topology_exporter_listen_port": _port(
            _service_on(site, host, "topology-exporter"), "http"),
    }


def bind_nut(site: Site, host: str) -> dict[str, Any]:
    """The ups service's SNMP params and password slots, its mains supply and halt command,
    the kit's prefix and textfile directory."""
    require_host(site, host)
    svc = _service_on(site, host, "ups")
    return {
        "nut_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "nut_textfile_dir": _level_value(site, host, TEXTFILE_DIR),
        "nut_snmp_host": svc.params["snmp_host"],
        "nut_snmp_sec_name": svc.params["snmp_sec_name"],
        "nut_snmp_auth_password": Lookup(f"service/{svc.name}/snmp-auth-password"),
        "nut_snmp_priv_password": Lookup(f"service/{svc.name}/snmp-priv-password")
        if svc.params["snmp_priv"] else "",
        "nut_halt_command": svc.params["halt_command"],
        "nut_mains_psu": svc.params["mains_psu"],
    }


def log_forwarder(site: Site, host: str) -> bool:
    """A host that forwards to the sink: one exists, delivers by push, and is not this host."""
    sinks = [s for s in site.services.values() if s.type == "syslog" and providers(site, s.name)]
    return any(s.params.get("transport") != "pull" and host not in providers(site, s.name)
               for s in sinks)


def bind_syslog_client(site: Site, host: str) -> dict[str, Any]:
    """The site's syslog sink: its provider's address, its plain port and its transport."""
    require_host(site, host)
    svc = next(s for s in site.services.values() if s.type == "syslog" and providers(site, s.name))
    return {
        "syslog_client_server": _reach(site, providers(site, svc.name)[0]),
        "syslog_client_server_port": _port(svc, "plain"),
        "syslog_client_transport": svc.params["transport"],
    }


def bind_log_aggregator(site: Site, host: str) -> dict[str, Any]:
    """The plain port of the host's syslog service, its UDP endpoint's port (0: it declares
    none, so nothing listens on UDP) and the archive's retention days from observability.yml."""
    require_host(site, host)
    svc = _service_on(site, host, "syslog")
    udp = next((e.ports.first for e in svc.endpoints if e.proto == "udp"), 0)
    return {
        "log_aggregator_tcp_port": _port(svc, "plain"),
        "log_aggregator_udp_port": udp,
        "log_aggregator_retention_days": int(site.observability.retention.get("archive_days", 90)),
    }


def bind_log_pull(site: Site, host: str) -> dict[str, Any]:
    """One source per provider of every log-source service; its name is the metric's label."""
    require_host(site, host)
    sources: dict[str, Any] = {}
    for svc in site.services.values():
        if svc.type != "log-source":
            continue
        for source in providers(site, svc.name):
            sources[f"{svc.name}-{source}"] = {
                "name": f"{svc.name}-{source}", "host": _reach(site, source),
                "user": LOG_PULL_ACCOUNT, "port": _SSH_PORT, "remote": "/", "dir": source,
                "include": list(svc.params.get("include", []))}
    return {
        "log_pull_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "log_pull_metrics_dir": _level_value(site, host, TEXTFILE_DIR),
        "log_pull_sources": sources,
        "log_pull_key_ref": f"account/{LOG_PULL_ACCOUNT}/ssh-key",
    }


def _account_on(site: Site, host: str, name: str) -> Any:
    from .people import command_accounts

    return next((a for a in command_accounts(site, host) if a.name == name), None)


def pull_accounts(site: Site, host: str) -> list[str]:
    """The read-only pull accounts the host carries: `log-pull` on a log-source provider,
    `inventory-pull` on a host whose package inventory the scanner pulls."""
    from .people import command_accounts

    names = {a.name for a in command_accounts(site, host)}
    return [n for n in (LOG_PULL_ACCOUNT, INVENTORY_ACCOUNT) if n in names
            and (n != INVENTORY_ACCOUNT or host in inventory_hosts(site))]


def bind_pull_source(site: Site, host: str) -> dict[str, Any]:
    """Each read-only pull account of the host with the one directory it serves (the
    log-source service's, the published package inventory), its key line, callers and
    expiry. Its callers are what they arrive as (`masquerade.ssh_arrivals`), the inventory
    account's what each scanner's pull arrives as on its path (`pull_arrivals`); `forward` is
    the guests' ssh a scanner hops to through this host."""
    require_host(site, host)
    accounts = {}
    for name in pull_accounts(site, host):
        acct = _account_on(site, host, name)
        directory = (_service_on(site, host, "log-source").params["directory"]
                     if name == LOG_PULL_ACCOUNT
                     else _level_value(site, host, f"{INVENTORY_ROLE}.package_inventory_dir"))
        if name == INVENTORY_ACCOUNT:
            sources = list(dict.fromkeys(n for s in scanners(site)
                                         for n in pull_arrivals(site, s, host)))
            forward = sorted({f"{p.address.address}:{_SSH_PORT}" for g in inventory_hosts(site)
                              for s in scanners(site)
                              if (p := pull_path(site, s, g)).jump == host and p.address})
        else:
            sources, forward = ssh_arrivals(site, host, acct.sources), []
        accounts[name] = {"dir": directory, "key": site.account_public.get(name, ""),
                          "from": ",".join(sources), "expiry_days": acct.expiry_days,
                          "forward": forward}
    return {"pull_source_accounts": accounts}


def bind_package_inventory(site: Site, host: str) -> dict[str, Any]:
    """The kit's prefix: the collector is its program."""
    require_host(site, host)
    return {"package_inventory_kit_prefix": _level_value(site, host, KIT_PREFIX)}


def bind_vuln_scan(site: Site, host: str) -> dict[str, Any]:
    """Every active product pin with its digest, every host whose package inventory it pulls
    with the inventory account's key, the site's acknowledgements and the kernel holds as
    ignore rules, the kit's prefix and textfile directory. A pin the scanner cannot take (a
    level set it to another archive form) refuses the targets, naming it."""
    require_host(site, host)
    pins = active_pins(site)
    problems = [f"pin {p['target']} of {', '.join(p['hosts'])}: {p['problem']}"
                for p in pins if p["problem"]]
    keys = ("target", "artifact", "version", "url", "sha256", "form", "archive", "unpacked",
            "members")

    def entry(name: str, dial: str) -> dict[str, Any]:
        # The half under the model name: the pull's alias, so a re-created host at the same
        # address is trusted by its committed key and nothing else.
        return {"name": name, "host": dial, "port": _SSH_PORT, "user": INVENTORY_ACCOUNT,
                "host_key": _host_key_line(site, name)}

    hosts = [{**entry(h, path.dial), "presence": presence(site, h),
              "jump": entry(path.jump, pull_path(site, host, path.jump).dial)
              if path.jump else None}
             for h in inventory_hosts(site) if not site.hosts[h].planned
             and not pull_why(site, host, h) and (path := pull_path(site, host, h))]
    # One `target` label per target: a host named as a pin would merge two scans.
    clash = sorted({h["name"] for h in hosts} & {p["target"] for p in pins})
    return {
        "vuln_scan_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "vuln_scan_textfile_dir": _level_value(site, host, TEXTFILE_DIR),
        "vuln_scan_targets": Refusal(f"host {host} vuln_scan: " + "; ".join(problems))
        if problems else [{k: p[k] for k in keys} for p in pins],
        "vuln_scan_hosts": Refusal(f"host {host} vuln_scan: hosts {', '.join(clash)} carry the "
                                   "name of a pin the scan also scans; rename the host")
        if clash else hosts,
        "vuln_scan_inventory_key_ref": f"account/{INVENTORY_ACCOUNT}/ssh-key" if hosts else "",
        "vuln_scan_acknowledgements": acknowledgement_rows(site),
    }


def bind_diag(site: Site, host: str) -> dict[str, Any]:
    """The account, the host's nouns, the narrowed identities and the agent's key line: an
    inactive account (no callers named) has no key on any host."""
    from .entities import DIAG_AGENT, DIAG_CORE_NOUNS
    from .operations import diag_nouns

    require_host(site, host)
    acct = _account_on(site, host, DIAG_AGENT)
    return {
        "diag_kit_prefix": _level_value(site, host, KIT_PREFIX),
        "diag_uv_bin": _level_value(site, host, f"{HOST_KIT}.host_kit_uv_bin"),
        "diag_textfile_dir": _level_value(site, host, TEXTFILE_DIR),
        "diag_account": DIAG_AGENT,
        "diag_nouns": list(dict.fromkeys((*DIAG_CORE_NOUNS, *diag_nouns(site, host)))),
        "diag_identities": {k: {"nouns": list(v["nouns"])}
                            for k, v in site.observability.diag.get("identities", {}).items()},
        "diag_key": site.account_public.get(DIAG_AGENT, "") if acct else "",
        "diag_from": ",".join(acct.sources) if acct else "",
        "diag_expiry_days": acct.expiry_days if acct else 365,
    }


# The model's entity sets for a site role (doc/model/site-roles.md). Each reads the
# query the product's own role of that job reads, so a site role and a product role never see
# two tables: `live_names` (the appliance's Unbound overrides), `share_rows` (nfs_server),
# `local_users` (the local accounts), `edge.publications` (nginx_reverse_proxy). A product
# role declares none of these keys; a site row binds them by name (`bind: [site_names, ...]`).
def bind_site_names(site: Site, host: str) -> dict[str, Any]:
    """Every live name of the site by FQDN with its owner, segment and addresses (a suffix
    name carries its suffix), the retired names, and the `dns` suffixes."""
    require_host(site, host)
    names = {n.fqdn: {"owner": n.owner, "segment": n.segment, "address": n.address,
                      "address6": n.address6 or "", "suffix": n.suffix or ""}
             for n in live_names(site)}
    retired = sorted({n.fqdn for n in site_names(site) if n.retired})
    suffixes = sorted({n.suffix for n in live_names(site) if n.suffix})
    return {"names": names, "retired_names": retired, "name_suffixes": suffixes}


def bind_site_shares(site: Site, host: str) -> dict[str, Any]:
    """The shares the host serves, SMB and NFS, by name (`share_rows`)."""
    require_host(site, host)
    return {"shares": share_rows(site, host)}


def bind_site_zone_forwards(site: Site, host: str) -> dict[str, Any]:
    """The zones a site's own resolver on the host forwards to their servers, the rows
    `unbound_stub_zones` renders for the product's: empty on a host that provides none."""
    require_host(site, host)
    return {"zone_forwards": _zone_rows(site, host)}


def _key(name: str) -> str:
    """An entity name as part of an option name: names hold no underscore, so the
    hyphen-to-underscore reading is one to one."""
    return name.replace("-", "_")


# The keys below carry the entity's name, one key per entity, so a site role that declares
# `bound: [<role>_segment_fieldbus_prefix]` names a segment by that declaration, and a name
# that is no entity of the site is `profile_table.bound_values`'s "the binding has no such
# key", refused at load. The same holds on a play target: no key reads a role the host runs.
def bind_site_segments(site: Site, host: str) -> dict[str, Any]:
    """`segment_<name>_prefix` and `_prefix6` of every segment, empty where it has none."""
    require_host(site, host)
    out: dict[str, Any] = {}
    for seg in site.segments.values():
        out[f"segment_{_key(seg.name)}_prefix"] = str(seg.prefix) if seg.prefix else ""
        out[f"segment_{_key(seg.name)}_prefix6"] = str(seg.prefix6) if seg.prefix6 else ""
    return out


def bind_site_hosts(site: Site, host: str) -> dict[str, Any]:
    """`host_<name>__<segment>_address` and `_address6` of every host's first address on
    each segment it holds one on."""
    require_host(site, host)
    out: dict[str, Any] = {}
    for a in site_addresses(site):
        if a.retired or a.interface == BMC_INTERFACE:
            continue
        key = f"host_{_key(a.owner)}__{_key(a.segment)}"
        out.setdefault(f"{key}_address", a.address)
        out.setdefault(f"{key}_address6", a.address6 or "")
    return out


def bind_site_services(site: Site, host: str) -> dict[str, Any]:
    """`service_<name>_address` and `_address6` of every service, as this host reaches it
    (`servers.service_reached`: a provider on a segment the host holds, else the address the
    flows admit); a refusal for a service it reaches at none."""
    require_host(site, host)
    out: dict[str, Any] = {}
    for svc in site.services.values():
        found = service_reached(site, host, svc.name)
        key = f"service_{_key(svc.name)}"
        if found is None:
            why = Refusal(f"host {host} reaches no address of service {svc.name}: no provider "
                          "on its segments, and no flow admits it")
            out[f"{key}_address"] = out[f"{key}_address6"] = why
        else:
            out[f"{key}_address"] = found.address
            out[f"{key}_address6"] = found.address6 or ""
    return out


def bind_site_persons(site: Site, host: str) -> dict[str, Any]:
    """The local accounts the host renders (`local_users`): the persons by login, the service
    and shared accounts by name, each with uid, groups, keys, shell and home; and every
    identity group with a gid. Empty on a directory site, whose accounts the directory holds."""
    require_host(site, host)
    users = local_users(site, host)

    def row(u: Any) -> dict[str, Any]:
        return {"kind": u.kind, "uid": u.uid, "groups": [g for g, _ in u.groups],
                "keys": list(u.keys), "shell": u.shell, "home": u.home or ""}

    groups = {g.name: g.gid for g in site.identity.groups.values() if g.gid is not None}
    return {"persons": {u.name: row(u) for u in users if u.kind == "person"},
            "accounts": {u.name: row(u) for u in users if u.kind != "person"},
            "groups": groups}


def bind_local_accounts(site: Site, host: str) -> dict[str, Any]:
    """A local site's users on a converged host (`local_users`), the identity groups
    they need with their gids, and the host's sudo grants (`grants_on`). A person with
    `login: none` carries no key: nothing logs in as that person. A person the host admits
    whose login takes a password gets the lookup of its slot (`local_passwords`); every
    other person on the host has the password locked. Everyone who left the site is named
    to every host (`leavers`), and so is every identity group: the model gives a user no other
    group, so a membership in one it does not give is taken away."""
    require_host(site, host)
    nologin = {p.login for p in persons(site) if p.login_method == "none"}
    users = local_users(site, host)
    gids = {g: gid for u in users for g, gid in u.groups}
    passwords = local_passwords(site, host)
    return {
        "local_accounts_passwords": {login: Lookup(ref) for login, ref in sorted(
            passwords.items())},
        "local_accounts_locked": sorted(u.name for u in users
                                        if u.kind == "person" and u.name not in passwords),
        "local_accounts_leavers": [{"name": name, "uid": uid} for name, uid in leavers(site)],
        "local_accounts_users": [
            {"name": u.name, "kind": u.kind, "uid": u.uid, "groups": [g for g, _ in u.groups],
             "keys": [] if u.kind == "person" and u.name in nologin else list(u.keys),
             "shell": u.shell, "home": u.home or ""}
            for u in sorted(users, key=lambda u: u.name)],
        "local_accounts_groups": dict(sorted(gids.items())),
        "local_accounts_identity_groups": sorted(site.identity.groups),
        "local_accounts_grants": [
            {"name": g.name, "group": g.group or "", "account": g.account or "",
             "commands": list(g.commands), "runas": g.runas, "options": list(g.options)}
            for g in grants_on(site, host)],
    }


def _common_base(*dns: str) -> str | Refusal:
    """The longest DN suffix the bases share."""
    parts = [[r.strip() for r in dn.split(",")][::-1] for dn in dns]
    shared = []
    for rdns in zip(*parts, strict=False):
        if any(r.lower() != rdns[0].lower() for r in rdns):
            break
        shared.append(rdns[0])
    return ",".join(shared[::-1]) or Refusal(
        "the hosted directory's user and group bases share no suffix")


def bind_group_limits(site: Site, host: str) -> dict[str, Any]:
    """The resource limits the entitlements in force on the host bring, per group, each with
    the limits it states; a role that holds the group gets the same row."""
    require_host(site, host)
    return {"group_limits_groups": [{"group": name, **limits.stated()}
                                    for group, limits in group_limits(site, host)
                                    for name in standing_groups(site, group)]}


def bind_ldap_client(site: Site, host: str) -> dict[str, Any]:
    """hosted-dir: the hosted directory's LDAP, the host's client certificate, the groups
    its access admits, its sudo grants and the logins its services read InfoPipe as."""
    require_host(site, host)
    hosted = hosted_ldap(site)
    if hosted is None:
        raise ModelError([f"site {site.info.name}: no hosted-ldap provider"])
    return {
        "ldap_client_uri": hosted.uri,
        "ldap_client_search_base": _common_base(hosted.users, hosted.groups),
        "ldap_client_user_base": hosted.users,
        "ldap_client_group_base": hosted.groups,
        "ldap_client_min_id": hosted.id_range[0],
        "ldap_client_uid_last": hosted.id_range[1],
        "ldap_client_tls": Lookup(f"host/{host}/ldap-client"),
        "ldap_client_access_groups": sorted(admitted(site, host)),
        "ldap_client_grants": [_directory_grant(site, g) for g in grants_on(site, host)],
        "ldap_client_infopipe_readers": list(infopipe_readers(site, host)),
        "ldap_client_mkhomedir": not home_mounts(site, host),
    }


def bind_site_publications(site: Site, host: str) -> dict[str, Any]:
    """The publications through every proxy service the host provides, by canonical FQDN:
    what `edge.publications` hands the product's proxy, as plain rows."""
    require_host(site, host)
    out: dict[str, dict[str, Any]] = {}
    for proxy in site.services.values():
        if not is_proxy(site, proxy) or host not in providers(site, proxy.name):
            continue
        for pub in publications(site, proxy.name):
            kind, detail = pub.auth
            out[pub.names[0]] = {
                "proxy": proxy.name, "service": pub.service, "names": list(pub.names),
                "aliases": list(pub.aliases), "path": pub.routes[0].path if pub.routes else "/",
                "upstreams": [r.upstream for r in pub.routes],
                "tls": proxy.tls, "auth": kind,
                "auth_groups": standing_groups(site, *detail) if kind == "oidc" else [],
                # The prefixes the product's proxy allows, one derivation
                "auth_allow": network_allow(site, detail) if kind == "network" else [],
                "listen": pub.listen or "", "hidden": pub.hidden, "default": pub.default,
                "port": pub.port or https_port(proxy),
                "trusts_proxy": pub.trusts_proxy,
                "locations": [dict(loc) for loc in pub.locations],
                "rate_limit": pub.routes[0].rate_limit or "" if pub.routes else "",
                "root_redirect": pub.root_redirect or ""}
    return {"publications": out}


# site-ca: certificates from the site CA, signed on the controller (fundament.core.site_ca_sign).
def ca_names(site: Site, host: str) -> list[str]:
    """The names a host's certificates carry: its model name, then every name that resolves
    to it (not its BMC's, none retired), then its public names, which a cloud VM's resolver
    names never hold; each once."""
    require_host(site, host)
    own = [n.fqdn for n in names(site, host)
           if not n.retired and not n.fqdn.startswith(f"{host}-bmc.")]
    return list(dict.fromkeys([host, *own, *public_names(site, host)]))


def bind_ssh_host_key(site: Site, host: str) -> dict[str, Any]:
    """The host's own ssh-host-key slot, a pointer resolved, and its committed public half
    as `ssh-ed25519 <key>`: the key the role installs is the one every pin names."""
    from .secret_slots import host_keys

    require_host(site, host)
    key = host_keys(site).get(host)
    if key is None or not key.public:
        raise ModelError([f"host {host}: no generated ssh-host-key slot; ssh_host_key runs on "
                          "a managed host only"])
    half = _host_key_line(site, host)
    if not isinstance(half, Refusal) and not half.startswith("ssh-ed25519 "):
        half = Refusal(f"host {host}: public/host/{host}/ssh-host-key.pub is {half.split()[0]}; "
                       "ssh_host_key installs Ed25519 only")
    return {"ssh_host_key_ref": key.ref, "ssh_host_key_public": half}


def bind_ssh_host_cert(site: Site, host: str) -> dict[str, Any]:
    """The principals of the host's SSH host certificate: every name a client reaches it by."""
    return {"ssh_host_cert_principals": ca_names(site, host)}


def tls_shares(site: Site, host: str) -> tuple[list[Any], list[Any]]:
    """The xprtsec shares the host serves and the mounts of xprtsec shares it makes."""
    served = [s for s in shares_on(site, host, "nfs") if s.xprtsec != "none"]
    mounted = [m for m in nfs_mounts(site, host)
               if site.storage.shares[m.share].xprtsec != "none"]
    return served, mounted


def bind_nfs_tls(site: Site, host: str) -> dict[str, Any]:
    """tlshd on the host: the host certificates the site has revoked, which the role has the
    site CA sign into the CRL its server section reads. The pair is host_tls's."""
    from .revocations import revoked_rows

    require_host(site, host)
    return {"nfs_tls_revoked": revoked_rows(site)}


# --- host-tls: the host's TLS certificate from the site's authority (fundament.linux.host_tls) ---
HOST_TLS_ROLE = "fundament.linux.host_tls"
TLS_HOST_CLASS = "tls-host"


def ikev2_responder(site: Site, host: str) -> bool:
    """A Linux host that terminates IKEv2 for a vpn segment that takes certificates
    (fundament.network.ikev2_responder)."""
    from .vpn import box_segments

    return site.hosts[host].kind != "appliance" and bool(box_segments(site, host))


def host_tls(site: Site, host: str) -> bool:
    """A converged host that holds a TLS certificate from the site's authority: one of the
    class tls-host, an end of an xprtsec share, whose tlshd presents it, a provider of an
    approval service, which listens with it, or an IKEv2 responder, whose server certificate
    it is."""
    return converged(site, host) and (
        TLS_HOST_CLASS in classes_of(site, host) or any(tls_shares(site, host))
        or bool(approval_tls_units(site, host)) or ikev2_responder(site, host))


def bind_host_tls(site: Site, host: str) -> dict[str, Any]:
    """The certificate's names, the host's DNS name its subject (a server of an xprtsec
    share adds what its clients mount it by); the units that read the pair at their start:
    tlshd where it runs. An approval service's unit, whose key systemd copies at the start,
    is not listed: its own role restarts it behind its check."""
    require_host(site, host)
    dns = fqdn(site, host)
    served, mounted = tls_shares(site, host)
    names: list[str] | Refusal
    if dns is None and (TLS_HOST_CLASS in classes_of(site, host)
                        or approval_tls_units(site, host)):
        names = Refusal(f"host {host}: a listener's certificate names the host's DNS name, "
                        "the name its clients dial, and the host has none (an address on a "
                        "segment with a zone)")
    else:
        # An NFS end without a DNS name keeps its model name: tlshd checks a client's
        # certificate against the CA alone.
        mounted_by = [share_server(site, s) for s in served]
        names = list(dict.fromkeys([*([dns] if dns else []), *ca_names(site, host),
                                    *mounted_by]))
    return {"host_tls_names": names,
            "host_tls_reload": ["tlshd.service"] if served or mounted else []}


def bind_ikev2_responder(site: Site, host: str) -> dict[str, Any]:
    """The IKEv2 responder's connections (one per vpn segment that takes certificates), its
    identity, the authorities it admits clients by (the VPN CA and the online signer under it:
    never the site CA, whose certificate is the server's), where the signer's CRL is fetched
    and the kit whose program fetches it,
    the forward rows of the pools' flows and the sources it translates, and why the first start
    waits: without a signer, a directory site's certificates need the directory's answer."""
    from . import responder
    from .ca import crl_url, signer
    from .vpn import key_exchange_word, responder_hybrid

    require_host(site, host)
    hold = ""
    if signer(site) is None and backend(site) == "directory" and realm_ca(site) is None:
        hold = (f"{REALM_CA} is not in the site, and nobody gets a certificate before the "
                "directory answers for them. Converge the directory's host, create the account, "
                "get the first certificate signed and imported, then commit that file")
    held = [("fundament-vpn-ca", site.site_ca_vpn, "public/site/ca/vpn.pub is missing; run the "
                                                   "secret gate")]
    if signer(site) is not None:
        held.append(("fundament-vpn-signer", site.site_ca_intermediate,
                     "public/site/ca/intermediate.pub is missing; run `fundament play "
                     "identity.ca_intermediate`"))
    missing = [why for _, pem, why in held if pem is None]
    authorities: Any = [{"name": name, "pem": pem} for name, pem, _ in held]
    if missing:
        authorities = Refusal(f"host {host}: the responder admits clients by the VPN CA and "
                              f"{missing[0]}, and commit the public half")
    return {
        "ikev2_responder_server_id": responder.server_id(site, host),
        "ikev2_responder_connections": responder.connections(site, host),
        "ikev2_responder_addresses": responder.pool_addresses(site, host),
        "ikev2_responder_authorities": authorities,
        "ikev2_responder_crl": {"url": crl_url(site), "root": site.site_ca_vpn or "",
                                "signer": site.site_ca_intermediate or ""}
        if signer(site) is not None else {},
        "ikev2_responder_hold": hold,
        "ikev2_responder_key_exchange": key_exchange_word(site, host),
        "ikev2_responder_hybrid": responder_hybrid(site, host),
        "ikev2_responder_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
        "ikev2_responder_forward": responder.forward_rows(site, host),
        "ikev2_responder_masquerade": responder.masqueraded(site, host),
    }


# --- dns-zone: names a source fills, served by the zone's host, forwarded by the resolvers ---


def bind_dns_zone(site: Site, host: str) -> dict[str, Any]:
    """The zones the host serves, each with its source; the addresses NSD listens on; the
    token of the cloud account its sources read; the name in the zones' SOA and NS."""
    require_host(site, host)
    served = [z for z in dns_zones(site) if z.host == host]
    provider = {z.service: site.info.providers.get(z.source) or {} for z in served}
    return {
        "dns_zone_zones": [
            {"service": z.service, "zone": z.fqdn, "ttl": z.ttl, "driver": z.driver,
             "records": [dict(r) for r in z.records],
             "api_base": str(provider[z.service].get("api_base") or "")}
            for z in served],
        "dns_zone_listen": list(dict.fromkeys(a for z in served for a in z.addresses)),
        # One cloud account per zone host (check_zones): the one token its sources read.
        "dns_zone_token": next((Lookup(ref) for z in served
                                if (ref := zone_token_ref(z)) is not None), ""),
        "dns_zone_nameserver": fqdn(site, host) or f"{host}.{site.info.base_domain}",
        "dns_zone_kit_prefix": _level_value(site, host, f"{HOST_KIT}.host_kit_prefix"),
    }


def _zone_rows(site: Site, host: str) -> list[dict[str, Any]]:
    return [{"zone": z.fqdn, "addresses": list(z.addresses), "private": z.private}
            for z in zone_forwards(site, host)]


def bind_unbound_stub_zones(site: Site, host: str) -> dict[str, Any]:
    """Every zone the resolver on this host forwards to its server, and whether its answers
    may be private addresses."""
    require_host(site, host)
    return {"unbound_stub_zones_zones": _zone_rows(site, host)}


def resolver_segments(site: Site, host: str) -> tuple[list[str], list[str]]:
    """Where the model offers the host's `dns` services: the segments of their endpoints the host
    holds an address on (it binds those), and besides them every segment whose clients are
    handed one of the host's addresses (a pool of the host's responder, a routed segment
    the flows admit): it answers those too."""
    addrs = site_addresses(site)
    held = {a.segment for a in host_addresses(addrs, host)}
    bound = list(dict.fromkeys(
        seg for s in site.services.values() if is_resolver(site, s)
        and host in providers(site, s.name)
        for ep in s.endpoints for seg in endpoint_segments(addrs, ep, host) if seg in held))
    own = {a.address for a in host_addresses(addrs, host)}
    handed = [seg for seg in site.segments if own & set(segment_resolvers(site, seg))]
    return bound, list(dict.fromkeys([*bound, *handed]))


def bind_unbound_resolver(site: Site, host: str) -> dict[str, Any]:
    """Where the resolver on this host listens (its addresses on the segments of its endpoints),
    whom it answers (the prefixes of every segment the model offers it on, and the foreign ones
    its flows admit to port 53) and the site's live names, as the appliance answers them."""
    require_host(site, host)
    bound, offered = resolver_segments(site, host)
    # The bridge's address is Incus' dnsmasq's, which asks the host's resolver for its guests.
    bridge = incus_bridge(site, host)
    listen = [x for a in host_addresses(site_addresses(site), host) if a.segment in bound
              and not (bridge and a.interface == bridge.interface)
              for x in (a.address, a.address6) if x]
    allow = [str(p) for seg in offered for p in (site.segments[seg].prefix,
                                                 site.segments[seg].prefix6) if p]
    # A foreign prefix a flow admits to port 53 (the mesh's clients) is asked as the firewall
    # lets it; `any` is never one, so the resolver is no open one.
    foreign = {str(p) for f in site.foreign.values() for p in f.prefixes}
    foreign |= {str(p) for name in site.info.providers for p in mesh_prefixes(site, name)}
    allow += [src for r in flows_to(site, host) if r.action == "allow" and r.proto in ("udp", "any")
              and (r.ports is None or r.ports.first <= 53 <= r.ports.last) for src in r.sources
              if src in foreign]
    return {
        "unbound_resolver_listen": list(dict.fromkeys(listen)),
        "unbound_resolver_allow": list(dict.fromkeys(allow)),
        "unbound_resolver_names": [{"name": n.fqdn, "address": n.address,
                                    "address6": n.address6 or ""}
                                   for n in sorted(live_names(site), key=lambda n: n.fqdn)]}


def bind_split_dns(site: Site, host: str) -> dict[str, Any]:
    """The Linux resolver a cloud VM sends the site's private names to, and those names'
    domains."""
    found = split_dns(site, host)
    if found is None:
        raise ModelError([f"host {host}: reaches no Linux resolver of the site"])
    return {"split_dns_servers": list(found.servers), "split_dns_domains": list(found.domains)}


# --- step-ca: the online signer under the VPN CA (fundament.identity.step_ca) ---


def bind_step_ca(site: Site, host: str) -> dict[str, Any]:
    """The signer's names and port, the VPN CA it stands under, its provisioners (the login
    one with the issuer's client and whom its certificates may name, the revoke and the enrol
    one), validity and CRL, the kit."""
    from .ca import (
        ENROL_PROVISIONER,
        LOGIN_PROVISIONER,
        REVOKE_PROVISIONER,
        login_data,
        login_kind,
        signer,
    )
    from .idp import clients, idp_issuer

    require_host(site, host)
    found = signer(site)
    if found is None or found.host != host:
        raise ModelError([f"host {host}: provides no ca service"])
    params = site.services[found.service].params
    login: dict[str, Any] = {}
    client_id: Lookup | str = ""
    secret: Lookup | str = ""
    if login_kind(site):
        client = next(c for c in clients(site)[0] if c.id == found.service)
        client_id = _client_id(site, client.id)
        secret = Lookup(client.secret_ref) if client.secret_ref else ""
        login = {
            "name": LOGIN_PROVISIONER,
            "configuration_endpoint":
                f"{idp_issuer(site).url}/.well-known/openid-configuration",
            "listen_address": site.catalogue.service_types["ca"].sso["loopback"],
            "data": login_data(site),
        }
    return {
        "step_ca_dns_names": list(dict.fromkeys([found.name, *ca_names(site, host)])),
        "step_ca_port": found.port,
        "step_ca_root": site.site_ca_vpn or Refusal(
            f"host {host}: the signer chains to the VPN CA and public/site/ca/vpn.pub is "
            "missing; run the secret gate and commit the public half"),
        "step_ca_login": login,
        # A lookup stands alone: a map holds none.
        "step_ca_login_client_id": client_id,
        "step_ca_login_secret": secret,
        "step_ca_revoke_provisioner": REVOKE_PROVISIONER,
        "step_ca_enrol_provisioner": ENROL_PROVISIONER,
        "step_ca_vpn_days": params["vpn_days"],
        "step_ca_crl_hours": params["crl_hours"],
        "step_ca_intermediate_days": params["intermediate_days"],
        "step_ca_intermediate_renew_days": params["intermediate_renew_days"],
        "step_ca_kit_prefix": _level_value(site, host, KIT_PREFIX),
    }


# --- approvals: the broker page (fundament.identity.approval_broker) ---


def _release(site: Site, host: str, svc: Any, param: str = "release") -> Any:
    """A release record a service's binding states, or the refusal its finding names."""
    # profile_table imports the catalogue, which imports us
    from .profile_table import unstated_params

    return (Refusal(unstated_params(site, host)[f"{svc.name}.{param}"])
            if param in svc.unstated else dict(svc.params[param]))


def _directory_sync(site: Site, host: str, max_age: int) -> dict[str, Any] | Refusal:
    """On a site with a directory, how the broker's host keeps directory.json: what the sync
    asks and where, as whom where the model says it (freeipa: the host's own principal), the
    age the broker refuses the file past, and the kit's prefix."""
    if not converged(site, host):
        return Refusal(f"host {host}: the approval broker's directory sync runs on a host the "
                       "product converges (class managed)")
    reader = approval_reader(site)
    if backend(site) == HOSTED_LDAP:
        hosted = hosted_ldap(site)
        assert hosted is not None  # the backend says so
        reader |= {"uri": hosted.uri, "user_base": hosted.users, "group_base": hosted.groups}
    else:
        if not realm_member(site, host):
            return Refusal(f"host {host}: the approval broker's directory sync reads the "
                           f"directory as the host's own principal, and {host} is no realm "
                           "member; give it a class that joins the realm (directory-client)")
        info = realm(site)
        urls = []
        for name in directory_services(site):
            for server in providers(site, name):
                dns = realm_name(site, server)
                if dns is None:
                    return Refusal(f"host {host}: the directory server {server} has no realm "
                                   "name the sync could verify its certificate by")
                urls.append(f"ldaps://{dns}:{_port(site.services[name], 'ldaps')}")
        own = _fqdn_or_refusal(site, host, "the host")
        if isinstance(own, Refusal):
            return own
        kind = site.services[directory_services(site)[0]].type
        containers = site.catalogue.service_types[kind].directory or {}
        base = ",".join(f"dc={label}" for label in info.domain.split("."))
        reader |= {"uri": " ".join(urls), "user_base": f"{containers['users']},{base}",
                   "group_base": f"{containers['groups']},{base}",
                   "principal": f"host/{own}@{info.name}"}
    return {"reader": reader, "max_age_seconds": max_age,
            "kit_prefix": _level_value(site, host, KIT_PREFIX)}


def _broker_administrators(site: Site, host: str) -> str:
    """The group of the broker's administration, which it reads on its host; none on a local
    site where no user there holds it, as the broker refuses a group the host lacks (the
    load's finding says so)."""
    group = right_group(site, host, "approval-broker-administration") or ""
    return group if backend(site) != "local" or held_on(site, host, group) else ""


def bind_approval_broker(site: Site, host: str) -> dict[str, Any]:
    """The broker's release, listeners and limits, the site file and directory.json (a local
    site) or how its host reads the directory for it, the converge's time, the approvals CA's
    and its own key's public halves, its key's slot, the persons' certificates the CA issues,
    and the pinned pledge as the bundle carries it (doc/model/approvals.md). Its TLS pair is
    the host's from the site CA (host_tls), named by the role. The host certificates the site
    has revoked go with whether the pinned release reads the list the broker sends on."""
    from .revocations import revoked_rows

    require_host(site, host)
    svc = _service_on(site, host, APPROVAL_BROKER)
    params = svc.params
    key_ref = f"service/{svc.name}/{BROKER_KEY}"
    release = _release(site, host, svc)
    directory: Any = {}
    sync: Any = {}
    if backend(site) != "local":
        sync = _directory_sync(site, host, params["directory_max_age_seconds"])
    elif site.as_of:  # the converge's; outside one the role refuses the run
        directory = approval_directory(site, site.as_of)
    return {
        "approval_broker_release": release,
        "approval_broker_listen": [f"0.0.0.0:{_port(svc, 'https')}"],
        "approval_broker_administrators_group": _broker_administrators(site, host),
        "approval_broker_waiting_per_agent": params["waiting_per_agent"],
        "approval_broker_max_connections": params["max_connections"],
        "approval_broker_max_connections_per_address": params["max_connections_per_address"],
        "approval_broker_site": approval_view(site),
        "approval_broker_directory": directory,
        "approval_broker_directory_sync": sync,
        "approval_broker_as_of": site.as_of or "",
        "approval_broker_ca_public": site.approval_ca_public or Refusal(
            f"host {host}: public/{APPROVAL_CA}.pub is missing; `fundament secret init "
            f"{APPROVAL_CA}` writes it; commit the file"),
        "approval_broker_key_ref": key_ref,
        "approval_broker_key_public": site.broker_key_public or Refusal(
            f"host {host}: public/{key_ref}.pub is missing; `fundament secret init {key_ref}` "
            "writes it; commit the file"),
        "approval_broker_certified": [
            {"file": f"{s['login']}-{purpose}-cert.pub", "principal": principal,
             "key_id": f"{s['login']}-{purpose}", "key": s["keys"][purpose]}
            for s in approval_signers(site)
            for purpose, principal in zip(CERTIFIED, approval_principals(s["login"]),
                                          strict=True)],
        "approval_broker_client_release": release_pin(site) or {},
        "approval_broker_reads_tls_crl": bool((client_release(site) or {}).get("reads_tls_crl")),
        "approval_broker_revoked": revoked_rows(site),
    }


# --- approvals: the services for agents ---


def _agent_inputs(site: Site, host: str, svc: Any) -> dict[str, Any]:
    """What a service for agents is bound on its provider, by the name its role gives each
    after its prefix: the release, the host's model name (the site file's, byte for byte),
    the URL agents reach it by, its listener, the broker's DNS name and port, the approvals
    CA's public line, the host key half the role compares the live key with and
    `max_waiting` (doc/model/approvals.md)."""
    broker = approval_broker(site)
    assert broker is not None  # load refuses a service for agents without a broker
    provider = providers(site, broker.name)[0]
    found = broker_endpoint(site)
    dial = found[0] if found else Refusal(
        f"host {host}: the service dials the broker on {provider} by its DNS name, and "
        f"{provider} has none (no attachment on a segment with a zone); the broker's TLS "
        "certificate names that DNS name")
    key = site.host_key_public.get(host)
    url = next((agent_url(site, a) for a in agent_services(site)
                if a.host == host and a.service == svc.name), None)
    return {
        "release": _release(site, host, svc),
        # Empty without a DNS name: the service then enters itself nowhere.
        "url": url or "",
        "host": host,
        "listen": f"0.0.0.0:{_port(svc, 'https')}",
        "broker_address": f"{found[0]}:{found[1]}" if found else dial,
        "broker_server_name": dial,
        "ca_public": site.approval_ca_public or Refusal(
            f"host {host}: public/{APPROVAL_CA}.pub is missing; `fundament secret init "
            f"{APPROVAL_CA}` writes it; commit the file"),
        "host_key_public": (" ".join(key.split()[:2]) if key
                            else Refusal(host_key_missing(site, host))),
        "max_waiting": svc.params["max_waiting"],
    }


# --- approvals: the root daemon of p-layer (fundament.workstation.player) ---


def bind_player(site: Site, host: str) -> dict[str, Any]:
    """What every service for agents is bound (`_agent_inputs`), and the group whose
    entitlement brings the right to have the daemon change the scheduling of one's own
    threads."""
    require_host(site, host)
    svc = _service_on(site, host, "player")
    return {f"player_{k}": v for k, v in _agent_inputs(site, host, svc).items()} | {
        # The tools read an empty value as nobody, as they read no entitlement in force here.
        "player_user_group": right_group(site, host, "thread-scheduling") or ""}


# --- approvals: the command service porter (fundament.identity.porter) ---


def bind_porter(site: Site, host: str) -> dict[str, Any]:
    """What every service for agents is bound (`_agent_inputs`), the one person porter
    performs for and the catalogue mail's site values."""
    require_host(site, host)
    svc = _service_on(site, host, PORTER)
    return {f"porter_{k}": v for k, v in _agent_inputs(site, host, svc).items()} | {
        "porter_person": svc.params["person"], "porter_mail": dict(svc.params["mail"])}

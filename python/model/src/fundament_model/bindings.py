"""Bindings: `bind_<name>(site, host) -> {input: value}`, one per profile row's `bind`.

A binding turns model queries into a role's typed inputs, under the role's own input
names (`profile-table.md` 3.4); the profile row names it and the loader refuses a row
whose binding does not exist here. It returns exactly the options its role declares
`bound` in `meta/fundament.yml`, and no level may set those (design note base-roles 1.1):
`profile_table.bound_values` runs it, checks the keys, the types, the slot scope of every
`Lookup` and refuses a control character in any string. A binding is pure and raises
ModelError on a site value it cannot emit.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any

from ._check import DOTTED
from .entities import SSH_FORWARDING_CLOSED, SSH_FORWARDING_OPEN, Site
from .errors import ModelError
from .people import infopipe_readers, pubkey_only, realm, realm_ca, root_keys
from .policy import admin_sources, flows_to, group_prefixes
from .query import (
    endpoint_segments,
    fqdn,
    fqdn_attachment,
    home_mounts,
    hosts_with_class,
    providers,
    require_host,
)
from .resolve import host_addresses, site_addresses
from .servers import search_list, time_servers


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
# The files the loader reads them from (loader.AUTOMATION_KEY and loader.REALM_CA).
AUTOMATION_PUBLIC = "public/site/automation-key.pub"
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
    own = host_addresses(site_addresses(site), host)
    cluster = next((c for c in site.virt.clusters.values() if host in c.members), None)
    if cluster is not None:
        rec = next((a for a in own if a.segment == cluster.link), None)
        where = f"its cluster {cluster.name}'s link segment {cluster.link}"
    else:
        rec = fqdn_attachment(site, host)
        where = "a zoned segment (it is in no cluster)"
    if rec is None:
        return Refusal(f"host {host}: base_hosts_loopback is false and the host holds no "
                       f"attachment on {where}; its names map to no address, never to "
                       "127.0.1.1")
    return rec.address


def bind_base(site: Site, host: str) -> dict[str, Any]:
    """Name, mirrors, time and locale, chrony's servers, a machine's consoles, and the
    address of the hosts line where the class keeps no loopback line."""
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
    hw = _hardware(site, host)
    machine = h.kind == "machine"
    consoles = [_checked(c, _CONSOLE, f"{where} console") for c in hw.consoles] \
        if machine and hw is not None else []
    return {
        "base_host_name": host,
        "base_fqdn": fqdn(site, host) or "",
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
        "base_consoles": consoles,
    }


def bind_admin_keys(site: Site, host: str) -> dict[str, Any]:
    """Root's key file: the automation key's public half, then the break-glass persons."""
    require_host(site, host)
    shared_home = bool(home_mounts(site, host))
    # Never an authorized_keys file without the key the runner logs in with (decision 51).
    key = site.automation_public or Refusal(
        f"host {host}: {AUTOMATION_PUBLIC} is missing; admin_keys writes root's key file only "
        "with the automation key: import it (`fundament secret put --from-file "
        "site/automation-key KEYFILE`, or create one with `fundament secret init "
        "site/automation-key`), which writes that file, then commit the file to the site")
    return {
        "admin_keys_automation_key": key,
        "admin_keys_root_persons": list(root_keys(site)),
        # A login whose home is a share cannot read its keys when the share is down.
        "admin_keys_home_fallback": not shared_home,
    }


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


def bind_disk_encryption(site: Site, host: str) -> dict[str, Any]:
    """The host's own passphrase slot (the store follows a pointer), the hardware row's TPM,
    the kit's prefix and textfile directory."""
    require_host(site, host)
    hw = _hardware(site, host)
    return {
        "disk_encryption_passphrase": Lookup(f"host/{host}/{DISK_PASSPHRASE_KEY}"),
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
    name = fqdn(site, host)
    if name is None:
        return Refusal(f"host {host}: {what} holds no attachment on a zoned segment, so it "
                       "has no FQDN; a realm principal is never guessed")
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
        name = fqdn(site, server)
        if name is None:
            servers = Refusal(f"host {host}: the directory server {server} holds no attachment "
                              "on a zoned segment, so it has no FQDN to join against")
            break
        if name not in servers:
            servers.append(name)
    own = _fqdn_or_refusal(site, host, "the host")
    rec = fqdn_attachment(site, host)
    domains = list(search_list(site, rec.segment)) \
        if rec is not None and not isinstance(own, Refusal) else own
    return {
        "identity_client_realm": info.name,
        "identity_client_domain": info.domain,
        "identity_client_servers": servers,
        "identity_client_fqdn": own,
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
    """The host's flows as ufw rows. ICMP stays with ufw's own before.rules, which no rule
    command reaches; a rule holds on every address of the host, as ufw_base's rules do."""
    require_host(site, host)
    rows: list[dict[str, Any]] = []
    for rule in flows_to(site, host):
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


def bind_dkms_signing(site: Site, host: str) -> dict[str, Any]:
    """The host's own MOK slots; a site points them at one key with shared_slots."""
    require_host(site, host)
    return {"dkms_signing_key": Lookup(f"host/{host}/{DKMS_KEY}"),
            "dkms_signing_certificate": Lookup(f"host/{host}/{DKMS_CERT}")}

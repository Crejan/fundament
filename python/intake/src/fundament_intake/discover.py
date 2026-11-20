"""Discovery, read-only: the DHCP provider's live leases nobody reserved, on the segments a
new machine lands on, each probed for a BMC or an installed OS.

Segments are chosen by role (`internal`, `management`, with a pool): a BMC may sit on
either. A lease is matched against the model's MACs and leasing addresses and against the
reservations that stand on the provider.
"""

from __future__ import annotations

import ipaddress
from dataclasses import asdict, dataclass, replace
from typing import Any

from fundament_model.entities import BMC_INTERFACE, Site
from fundament_model.query import dhcp_pool, fqdn, serving
from fundament_model.resolve import site_addresses

from .errors import LEASE_SOURCE, NO_DRIVER, USAGE, IntakeError
from .events import Emit, Event, silent
from .leases import BMC_BOOT_S, DRIVERS, LeaseSource, Probe, Snapshot

SEARCHED_ROLES = ("internal", "management")


@dataclass(frozen=True)
class LeaseRow:
    segment: str | None  # the model segment whose prefix holds it
    in_pool: bool
    ip: str
    mac: str
    random_mac: bool  # locally administered
    hostname: str  # client-chosen, control characters replaced
    age_s: int
    expires_in_s: int
    status: str  # unreserved, known, reserved, reserved-elsewhere
    owner: str | None = None  # the model host the MAC is an interface of
    reserved_ip: str | None = None
    probe: Probe | None = None
    kind: str = ""  # bmc, bmc?, os, unknown; empty without a probe


@dataclass(frozen=True)
class Discovery:
    provider: str
    via: str
    lease_source: str
    segments: tuple[str, ...]
    candidates: tuple[LeaseRow, ...]  # unreserved, unknown to the model, in a searched pool
    misplaced: tuple[LeaseRow, ...]  # a reserved MAC leasing elsewhere
    leases: tuple[LeaseRow, ...] | None  # every live lease, on request

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def clean(text: str) -> str:
    return "".join(c if c.isprintable() else "?" for c in text)


def searched_segments(site: Site) -> tuple[str, ...]:
    return tuple(n for n, s in site.segments.items() if s.role in SEARCHED_ROLES and s.dhcp)


def dhcp_provider(site: Site, segments: tuple[str, ...]) -> str:
    """The one host that leases on the searched segments."""
    addrs = site_addresses(site)
    hosts = sorted({a.owner for seg in segments
                    for _, a in serving(site, addrs, seg, lambda t: t.leases)})
    if len(hosts) != 1:
        raise IntakeError(USAGE, f"segments {', '.join(segments) or 'none'}: "
                          f"{len(hosts)} DHCP providers ({', '.join(hosts) or 'none'}); "
                          "discovery reads one")
    return hosts[0]


def lease_source(site: Site, via: str | None = None) -> LeaseSource:
    """The driver of the searched segments' DHCP provider, reached at `via` (an SSH
    destination), else at the provider's name in the model."""
    provider = dhcp_provider(site, searched_segments(site))
    classes = site.hosts[provider].classes
    driver = next((DRIVERS[c] for c in classes if c in DRIVERS), None)
    if driver is None:
        raise IntakeError(NO_DRIVER, f"{provider}: no lease source for classes "
                          f"{', '.join(classes) or 'none'} ({', '.join(DRIVERS)} known)")
    target = via or fqdn(site, provider)
    if not target:
        raise IntakeError(USAGE, f"{provider} has no name in the model; pass --via")
    return driver(target)


def model_macs(site: Site) -> dict[str, str]:
    """MAC -> the host it is an interface (or a row) of; BMC interfaces included."""
    out = {}
    for name, host in site.hosts.items():
        for iface in host.interfaces or ():
            if iface.mac:
                out[iface.mac.lower()] = name
    for row in site.rows:
        if row.mac:
            out.setdefault(row.mac.lower(), row.owner)
    return out


def bmc_macs(site: Site) -> dict[str, str]:
    """MAC -> host of every host's BMC interface: the BMCs the model has adopted."""
    return {i.mac.lower(): name for name, h in site.hosts.items() for i in h.interfaces or ()
            if i.name == BMC_INTERFACE and i.mac}


def _segment(site: Site, ip: str) -> tuple[str | None, bool]:
    addr = ipaddress.IPv4Address(ip)
    for name, seg in site.segments.items():
        if addr in seg.prefix:
            pool = dhcp_pool(site, name) if seg.dhcp else []
            return name, any(ipaddress.IPv4Address(a) <= addr <= ipaddress.IPv4Address(b)
                             for a, b in pool)
    return None, False


def classify(probe: Probe | None, age_s: int | None) -> str:
    if probe is None:
        return ""
    if probe.redfish:  # a BMC that runs SSH would read as an OS: Redfish wins
        return "bmc"
    if probe.ssh:
        # Lease age counts from the last renewal, so a running OS can land here too.
        return "bmc?" if age_s is not None and age_s < BMC_BOOT_S else "os"
    return "unknown"


def analyse(site: Site, snap: Snapshot, segments: tuple[str, ...], now: int
            ) -> tuple[list[LeaseRow], list[LeaseRow], list[LeaseRow]]:
    reserved: dict[str, set[str]] = {}
    for r in snap.reservations:
        reserved.setdefault(r.mac, set()).add(r.ip)
    for a in site_addresses(site):
        if a.lease and a.mac:
            reserved.setdefault(a.mac.lower(), set()).add(a.address)
    known = model_macs(site)
    candidates, misplaced, every = [], [], []
    for lease in sorted(snap.leases, key=lambda x: ipaddress.IPv4Address(x.ip)):
        segment, in_pool = _segment(site, lease.ip)
        ips = reserved.get(lease.mac, set())
        status = ("reserved" if lease.ip in ips else "reserved-elsewhere" if ips
                  else "known" if lease.mac in known else "unreserved")
        row = LeaseRow(segment, in_pool, lease.ip, lease.mac, bool(int(lease.mac[:2], 16) & 2),
                       clean(lease.hostname), max(0, now - (lease.expire - lease.valid_lifetime)),
                       lease.expire - now, status, known.get(lease.mac),
                       " ".join(sorted(ips)) if status == "reserved-elsewhere" else None)
        if status == "unreserved" and segment in segments and in_pool:
            candidates.append(row)
        elif status == "reserved-elsewhere":
            misplaced.append(row)
        every.append(row)
    return candidates, misplaced, every


def discover(site: Site, source: LeaseSource, now: int, *, probe: bool = True,
             all_leases: bool = False, emit: Emit = silent) -> Discovery:
    segments = searched_segments(site)
    provider = dhcp_provider(site, segments)
    snap = source.snapshot(now)
    emit(Event("leases", f"{len(snap.leases)} live leases from {source.name} ({snap.source})",
               {"count": len(snap.leases), "source": snap.source}))
    candidates, misplaced, every = analyse(site, snap, segments, now)
    if probe and candidates:
        emit(Event("probe", f"probing {len(candidates)} candidate(s) from {provider}"))
        try:
            probes = source.probe([c.ip for c in candidates])
        except IntakeError:
            raise
        except Exception as exc:  # noqa: BLE001 - a driver's failure is the source's
            raise IntakeError(LEASE_SOURCE, f"probe from {provider}: {exc}") from None
        candidates = [replace(c, probe=probes.get(c.ip), kind=classify(probes.get(c.ip), c.age_s))
                      for c in candidates]
    return Discovery(provider, source.name, snap.source, segments, tuple(candidates),
                     tuple(misplaced), tuple(every) if all_leases else None)

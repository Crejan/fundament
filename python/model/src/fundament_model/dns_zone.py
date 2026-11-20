"""Zones a source fills between two converges (`dns-zone` services).

A zone's host serves it authoritatively and refreshes it from its source on a timer; every
resolver of the site (`dns` provider) forwards the zone to that host and recurses for the rest.
The source is an adapter, a kit program per driver: `static` reads the service's records, a
cloud driver its provider's running instances. A new source is one adapter.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any

from ._check import DOTTED, NAME
from .entities import Job, Schedule, Service, Site
from .query import endpoint_segments, live_names, providers
from .resolve import host_addresses, site_addresses

ZONE_TYPE = "dns-zone"
RESOLVER_TYPE = "dns"
STATIC = "static"
# The cloud drivers the host kit ships a source adapter for.
SOURCE_DRIVERS = frozenset({"verda"})
RECORD_TYPES = ("A", "AAAA", "CNAME")
# One job per zone; the kit program on the path, the zone's service as its argument.
SYNC_COMMAND = "/usr/local/sbin/fundament-dns-zone-sync"
SERVICE_PURPOSE = "service"


@dataclass(frozen=True)
class Zone:
    service: str
    fqdn: str
    host: str
    addresses: tuple[str, ...]  # the host's IPv4 addresses on the service's segments
    source: str  # `static` or a provider's name
    driver: str  # the adapter: `static` or the provider's driver
    account: str  # the provider account whose token the adapter reads; "" for static
    interval: int  # minutes
    ttl: int
    records: tuple[dict[str, str], ...]
    private: bool  # an answer may be a private address: the resolver must not strip it


def zone_fqdn(base_domain: str, value: str) -> str:
    """A zone's name: absolute with a trailing dot, else under the base domain."""
    value = value.strip().lower()
    return value.rstrip(".") if value.endswith(".") else f"{value}.{base_domain}".lower()


def job_name(service: str) -> str:
    return f"{ZONE_TYPE}-{service}"


def zone_jobs(services: dict[str, Service]) -> dict[str, Job]:
    """The sync job of every zone on its host: a schedule every `interval` minutes, stale after
    three missed runs, a run no longer than one interval."""
    out = {}
    for svc in services.values():
        if svc.type != ZONE_TYPE or svc.provider_host is None:
            continue
        minutes = svc.params.get("interval")
        if not isinstance(minutes, int) or not 1 <= minutes <= 60:
            continue  # refused by check_zones
        calendar = "hourly" if minutes == 60 else f"*:0/{minutes}"
        name = job_name(svc.name)
        out[name] = Job(
            name=name, host=svc.provider_host,
            description=f"Refresh the zone of {svc.name} from its source.",
            command=f"{SYNC_COMMAND} {svc.name}",
            schedules=(Schedule(calendar, f"{3 * minutes}min", f"{minutes}min", None),),
            runbook=None, after=("nsd.service",), idle=False, stop_timeout=None)
    return out


def _account(site: Site, spec: dict[str, Any], svc: Service) -> str:
    named = str(svc.params.get("account") or "")
    if named:
        return named
    service = [a for a, e in (spec.get("accounts") or {}).items()
               if isinstance(e, dict) and e.get("purpose") == SERVICE_PURPOSE]
    return service[0] if len(service) == 1 else ""


def _private(records: tuple[dict[str, str], ...]) -> bool:
    for r in records:
        if r.get("type") in ("A", "AAAA"):
            try:
                if ipaddress.ip_address(r.get("value", "")).is_private:
                    return True
            except ValueError:
                pass
    return False


def zones(site: Site) -> list[Zone]:
    """Every dns-zone service as its host serves it, in the services' order."""
    addrs = site_addresses(site)
    out = []
    for svc in site.services.values():
        if svc.type != ZONE_TYPE or svc.provider_host is None:
            continue
        host = svc.provider_host
        segs = {s for ep in svc.endpoints for s in endpoint_segments(addrs, ep, host)}
        own = tuple(dict.fromkeys(a.address for a in host_addresses(addrs, host)
                                  if a.segment in segs))
        source = str(svc.params["source"])
        spec = site.info.providers.get(source) or {}
        records = tuple({"name": str(r.get("name", "")), "type": str(r.get("type", "")),
                         "value": str(r.get("value", ""))}
                        for r in svc.params.get("records") or () if isinstance(r, dict))
        out.append(Zone(
            service=svc.name, fqdn=zone_fqdn(site.info.base_domain, str(svc.params["zone"])),
            host=host, addresses=own, source=source,
            driver=STATIC if source == STATIC else str(spec.get("driver", "")),
            account="" if source == STATIC else _account(site, spec, svc),
            interval=int(svc.params["interval"]), ttl=int(svc.params["ttl"]),
            records=records, private=_private(records)))
    return out


def resolver_hosts(site: Site) -> list[str]:
    """The hosts that provide a `dns` service: each forwards every zone."""
    return list(dict.fromkeys(h for s in site.services.values() if s.type == RESOLVER_TYPE
                              for h in providers(site, s.name)))


def forwards(site: Site, host: str) -> list[Zone]:
    """The zones a resolver host forwards: all of them, where it provides a `dns` service."""
    return zones(site) if host in resolver_hosts(site) else []


def token_ref(zone: Zone) -> str | None:
    """The slot of the provider account a cloud source reads; None for a static one."""
    if zone.driver == STATIC or not zone.account:
        return None
    return f"site/provider/{zone.source}/{zone.account}/token"


def _under(name: str, parent: str) -> bool:
    return name == parent or name.endswith(f".{parent}")


def _record_problems(where: str, records: Any) -> list[str]:
    problems = []
    for n, r in enumerate(records or ()):
        at = f"{where} record {n}"
        if not isinstance(r, dict) or set(r) != {"name", "type", "value"}:
            problems.append(f"{at}: {{name, type, value}}")
            continue
        name, kind, value = (str(r[k]) for k in ("name", "type", "value"))
        if name != "@" and not DOTTED.fullmatch(name):
            problems.append(f"{at}: name {name!r} is no relative DNS name (or @)")
        if kind not in RECORD_TYPES:
            problems.append(f"{at}: type {kind} is none of {', '.join(RECORD_TYPES)}")
        elif kind == "CNAME":
            if not DOTTED.fullmatch(value.rstrip(".")):
                problems.append(f"{at}: value {value!r} is no DNS name")
        else:
            try:
                ok = ipaddress.ip_address(value).version == (4 if kind == "A" else 6)
            except ValueError:
                ok = False
            if not ok:
                problems.append(f"{at}: value {value!r} is no IPv{4 if kind == 'A' else 6} "
                                "address")
    return problems


def check_zones(site: Site) -> list[str]:
    """A zone the site's resolvers cannot forward (no resolver, outside every domain they
    answer for, over a name they answer), a zone served twice, a source without an adapter,
    a host that would serve it beside a resolver on the same port."""
    zone_svcs = [s for s in site.services.values() if s.type == ZONE_TYPE]
    if not zone_svcs:
        return []
    problems: list[str] = []
    base = site.info.base_domain.lower()
    resolvers = [s for s in site.services.values() if s.type == RESOLVER_TYPE]
    domains = [base] + [str(x).rstrip(".").lower() for s in resolvers
                        for x in s.params.get("suffixes") or ()]
    segment_domains = {f"{seg.zone}.{base}" for seg in site.segments.values() if seg.zone}
    names = [n.fqdn.lower() for n in live_names(site)]
    seen: dict[str, str] = {}
    accounts: dict[str, set[tuple[str, str]]] = {}
    for svc in zone_svcs:
        where = f"service {svc.name}"
        fqdn = zone_fqdn(base, str(svc.params["zone"]))
        if not DOTTED.fullmatch(fqdn):
            problems.append(f"{where}: zone {svc.params['zone']} is no DNS name")
            continue
        if fqdn in seen:
            problems.append(f"{where}: zone {fqdn} is served by {seen[fqdn]} already")
        seen.setdefault(fqdn, svc.name)
        if not resolvers:
            problems.append(f"{where}: the site has no dns service to forward {fqdn}")
        elif not any(_under(fqdn, d) and fqdn != d for d in domains):
            problems.append(f"{where}: zone {fqdn} is under no domain the site's resolvers "
                            f"answer for ({', '.join(dict.fromkeys(domains))})")
        if fqdn in segment_domains:
            problems.append(f"{where}: zone {fqdn} is a segment's zone; its names are the "
                            "resolver's own")
        shadowed = [n for n in names if _under(n, fqdn)]
        if shadowed:
            problems.append(f"{where}: zone {fqdn} holds the site's name {shadowed[0]}; the "
                            "resolver answers it, the forward would never be asked")
        if svc.provider_host is None:
            problems.append(f"{where}: a zone is served by one host; provided_by names a class")
        elif any(s.type == RESOLVER_TYPE and svc.provider_host in providers(site, s.name)
                 for s in resolvers):
            problems.append(f"{where}: host {svc.provider_host} provides a dns service; the "
                            "zone server and the resolver would both listen on port 53")
        minutes = svc.params.get("interval")
        if not isinstance(minutes, int) or not 1 <= minutes <= 60:
            problems.append(f"{where}: interval is minutes from 1 to 60")
        if not isinstance(svc.params.get("ttl"), int) or svc.params["ttl"] < 1:
            problems.append(f"{where}: ttl is a positive number of seconds")
        source = str(svc.params["source"])
        records = svc.params.get("records") or []
        if source == STATIC:
            problems += _record_problems(where, records)
            if svc.params.get("account"):
                problems.append(f"{where}: a static source reads no account")
            continue
        if records:
            problems.append(f"{where}: records belong to a static source, not to {source}")
        spec = site.info.providers.get(source)
        if spec is None or spec.get("type") != "cloud":
            problems.append(f"{where}: source {source} is neither static nor a cloud provider "
                            "of site.yml")
            continue
        if spec.get("driver") not in SOURCE_DRIVERS:
            problems.append(f"{where}: source {source} has driver {spec.get('driver')!r}, for "
                            "which the product ships no adapter (one of "
                            f"{', '.join(sorted(SOURCE_DRIVERS))})")
        account = _account(site, spec, svc)
        if not account:
            problems.append(f"{where}: source {source} has no one account of purpose "
                            f"{SERVICE_PURPOSE}; name the account")
        elif not NAME.fullmatch(account) or account not in (spec.get("accounts") or {}):
            problems.append(f"{where}: account {account} is no account of {source}")
        elif svc.provider_host is not None:
            accounts.setdefault(svc.provider_host, set()).add((source, account))
    for host, held in sorted(accounts.items()):
        if len(held) > 1:
            problems.append(f"host {host}: serves zones of {len(held)} cloud accounts; a zone "
                            "host reads one account's token")
    return problems


def check_jobs(site: Site, declared: dict[str, Job]) -> list[str]:
    """A declared job that takes a zone's job name."""
    return [f"job {name}: the name is the sync job of service {name[len(ZONE_TYPE) + 1:]}"
            for name in zone_jobs(site.services) if name in declared]

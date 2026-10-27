"""Flows the model derives: what a mechanism needs to reach that no site writes down.

DHCP and PXE clients reach their segment's provider; the metrics server reaches
every scrape target. Each derived flow is an `allow` in the `normal` order class,
after every declared flow, with `origin` naming what it came from and its target
narrowed to the providers, endpoints and segments it needs. A declared flow that
says the same thing is refused, so a site never writes a rule twice.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from .entities import Flow, Ref, Site
from .people import account_hosts, command_blocks
from .query import providers, scrape_via, serving
from .resolve import Address, site_addresses

# The product types whose providers a host is pointed at (resolver, time server).
SERVER_TYPES = ("dns", "ntp")
# The product type whose providers scrape the targets the model derives.
SCRAPER_TYPE = "prometheus"

Contributor = Callable[[Site, list[Address]], Iterator[tuple[str, dict]]]


def _clients(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """Every pool's clients to its DHCP server and its boot provider; every segment's
    hosts to the resolver and time server serving on it."""
    for seg in site.segments.values():
        kinds = [(t, lambda st, t=t: st.name == t) for t in SERVER_TYPES]
        if seg.dhcp:
            kinds = [("dhcp", lambda t: t.leases), ("pxe", lambda t: bool(t.boot_files)),
                     *kinds]
        for origin, kind in kinds:
            seen: set[tuple[str, str]] = set()
            for svc, rec in serving(site, addresses, seg.name, kind):
                if (svc, rec.owner) in seen:
                    continue
                seen.add((svc, rec.owner))
                yield f"{origin}-{seg.name}", dict(
                    source=Ref("segment", seg.name), target=Ref("service", svc), origin=origin,
                    hosts=(rec.owner,), segments=(seg.name,),
                    description=f"Clients on {seg.name} reach their {origin} provider.")


def _scrapes(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The metrics server to every target `scrape_targets` derives."""
    scrapers = [h for svc in site.services.values() if svc.type == SCRAPER_TYPE
                for h in providers(site, svc.name)]
    for scraper in dict.fromkeys(scrapers):
        for svc in site.services.values():
            if svc.monitoring is None:
                continue
            ep = next(e for e in svc.endpoints if e.name == svc.monitoring.endpoint)
            via = scrape_via(svc, ep)
            yield f"scrape-{scraper}-{svc.name}", dict(
                source=Ref("host", scraper), target=Ref("service", svc.name), origin="scrape",
                endpoints=(ep.name,), segments=tuple(via) or None,
                description=f"The metrics server scrapes {svc.name}.")


def ssh_service(site: Site, host: str) -> str | None:
    """The service with an `ssh` endpoint the host provides: where its sshd is reached."""
    return next((svc.name for svc in site.services.values()
                 if host in providers(site, svc.name)
                 and any(e.name == "ssh" for e in svc.endpoints)), None)


def _callers(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A command account's callers to the account's host, on its ssh endpoint."""
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            if acct.source.kind == "group":
                sources = [acct.source]
            else:
                sources = [Ref("host", h) for s in site.services.values()
                           if s.type == acct.source.name for h in providers(site, s.name)]
            for host in account_hosts(site, entry, acct):
                svc = ssh_service(site, host)
                if svc is None:
                    continue  # refused by the identity check
                for source in dict.fromkeys(sources):
                    suffix = f"-{source.name}" if source.kind == "host" else ""
                    yield f"command-{acct.name}-{host}{suffix}", dict(
                        source=source, target=Ref("service", svc), origin="command-account",
                        hosts=(host,), endpoints=("ssh",),
                        description=f"Callers of {acct.name} reach {host}.")


def _proxies(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A proxy to every upstream it publishes."""
    for svc in site.services.values():
        for pub in svc.publish:
            proxy = site.services.get(pub.via)
            if proxy is None or proxy.provider_host is None:
                continue
            upstreams = tuple(h for h in providers(site, svc.name) if h != proxy.provider_host)
            if upstreams:
                yield f"proxy-{pub.via}-{svc.name}", dict(
                    source=Ref("host", proxy.provider_host), target=Ref("service", svc.name),
                    origin="proxy", hosts=upstreams, endpoints=(pub.endpoint or "http",),
                    description=f"The proxy {pub.via} reaches {svc.name}.")


CONTRIBUTORS: list[Contributor] = [_clients, _scrapes, _callers, _proxies]


def derive_flows(site: Site, addresses: list[Address]) -> tuple[Flow, ...]:
    out: list[Flow] = []
    for contribute in CONTRIBUTORS:
        for name, spec in contribute(site, addresses):
            out.append(Flow(name=name, action="allow", log=False, order="normal",
                            position=len(site.flows) + len(out), **spec))
    return tuple(out)


def check_derived(site: Site, derived: tuple[Flow, ...]) -> list[str]:
    """A declared flow named like a derived one, or saying what one says, is refused."""
    problems = []
    by_name = {f.name: f for f in derived}
    by_meaning = {(f.source, f.target): f for f in derived}
    for flow in site.flows:
        if flow.name in by_name:
            problems.append(f"flow {flow.name}: the name of a flow the model derives "
                            f"({by_name[flow.name].origin}); name it otherwise")
        twin = by_meaning.get((flow.source, flow.target))
        if twin is not None and flow.action == "allow":
            problems.append(f"flow {flow.name}: says what the derived flow {twin.name} "
                            f"({twin.origin}) says; drop it")
    return problems


def all_flows(site: Site) -> tuple[Flow, ...]:
    """The declared flows, then the derived ones, kept on the site."""
    if "flows" not in site.cache:
        site.cache["flows"] = site.flows + derive_flows(site, site_addresses(site))
    return site.cache["flows"]

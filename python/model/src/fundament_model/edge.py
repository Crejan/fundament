"""The edge as its units render it: a proxy's publications, certificates, public records,
certificate probes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .entities import Publication, Service, Site
from .errors import ModelError
from .query import endpoint_segments, providers
from .resolve import extra_fqdn, host_addresses, site_addresses

# Where a share consumer finds its certificate: the guest's mount and acme_cert's input.
CERT_MOUNT = "/etc/ssl/acme"
SITE_CA_TLS = "internal-ca"  # a service's tls whose certificate the site CA signs
SITE_CA = "site-ca"  # its delivery: signed on the controller at the consumer's converge


@dataclass(frozen=True)
class Route:
    path: str  # `/` or the publication's subpath
    upstream: str  # scheme://address:port, on a segment the proxy holds
    rate_limit: str | None
    locations: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class Published:
    """One publication as its proxy renders it."""
    service: str
    names: tuple[str, ...]  # fqdns, canonical first
    aliases: tuple[str, ...]  # fqdns that redirect to the canonical name
    routes: tuple[Route, ...]
    auth: tuple[str, Any]
    listen: str | None  # the proxy's address the server binds to; None: every address
    hidden: bool
    default: bool
    trusts_proxy: bool  # the upstream reads the forwarded headers
    locations: tuple[dict[str, Any], ...] = ()  # the type's defaults, then the publication's
    rate_paths: tuple[tuple[str, str], ...] = ()  # (path, rate class) from the type
    root_redirect: str | None = None
    port: int | None = None  # the publication's own port; None: the proxy's https endpoint's


@dataclass(frozen=True)
class Certificate:
    host: str  # the consumer
    primary: str
    sans: tuple[str, ...]  # every name but the primary, redirect names included
    delivery: str  # share, push, self, site-ca
    issuer: str | None  # the issuing host; None for self
    units: tuple[str, ...]  # what reloads on a new certificate


@dataclass(frozen=True)
class Record:
    name: str  # relative to the zone, `@` for its apex
    type: str
    values: tuple[str, ...]
    ttl: int | None = None
    prio: int | None = None
    dynamic: str | None = None  # the host whose current public address a driver fills in
    mode: str | None = None  # single or multi, where the site overrides the type's default


@dataclass(frozen=True)
class PublicRecords:
    zone: str
    records: tuple[Record, ...]
    # (name, type, values) withdrawn; no values: every value at that name and type
    remove: tuple[tuple[str, str, tuple[str, ...]], ...]
    deletes: bool  # the site lets the reconciler delete what `remove` lists


@dataclass(frozen=True)
class Probe:
    name: str
    port: int


def _fqdn(site: Site, name: str) -> str:
    return f"{name}.{site.info.base_domain}"


def is_proxy(site: Site, service: Service) -> bool:
    """The service fronts publications: its type says `proxy`, the product's
    reverse-proxy or a site's own proxy type."""
    stype = site.catalogue.service_types.get(service.type)
    return stype is not None and stype.proxy


def proxies(site: Site) -> list[Service]:
    return [s for s in site.services.values() if is_proxy(site, s)]


def _proxy(site: Site, proxy: str) -> Service:
    svc = site.services.get(proxy)
    if svc is None or not is_proxy(site, svc):
        raise ModelError([f"no proxy service {proxy} in site {site.info.name} (a service of "
                          "a type with proxy: true)"])
    return svc


def _upstream(site: Site, svc: Service, pub: Publication, proxy_host: str) -> list[str]:
    addrs = site_addresses(site)
    ep = next(e for e in svc.endpoints if e.name == (pub.endpoint or "http"))
    scheme = "http" if pub.upstream_tls in ("none", "plain") else "https"
    held = {a.segment for a in host_addresses(addrs, proxy_host)}
    out = []
    for host in providers(site, svc.name):
        if host == proxy_host:
            out.append(f"{scheme}://127.0.0.1:{ep.ports.first}")
            continue
        segs = endpoint_segments(addrs, ep, host)
        rec = next(a for a in host_addresses(addrs, host) if a.segment in segs
                   and a.segment in held)
        out.append(f"{scheme}://{rec.address}:{ep.ports.first}")
    return out


def _defaults(defaults: dict[str, Any] | None, pub: Publication
              ) -> tuple[tuple[dict[str, Any], ...], tuple[tuple[str, str], ...], str | None]:
    """A type's publish_defaults under the publication: its locations where the
    publication names no such path, the `listen_only` paths answered 404 on a
    publication not bound to a segment, the rate paths, the root redirect."""
    if defaults is None:
        return pub.locations, (), None
    own = {loc["path"] for loc in pub.locations}
    extra = [loc for loc in defaults["locations"] if loc["path"] not in own]
    if pub.listen is None:
        extra += [{"path": p, "return": 404} for p in defaults["listen_only"]
                  if p not in own and p not in {loc["path"] for loc in extra}]
    rate = defaults["rate_limit"]
    paths = tuple((p, rate["class"]) for p in rate["paths"]) if rate else ()
    return (*extra, *pub.locations), paths, defaults["root_redirect"]


def publications(site: Site, proxy: str) -> list[Published]:
    """What a reverse-proxy service renders: every publication through it, with the
    upstream resolved on a segment the proxy holds an address on."""
    svc_proxy = _proxy(site, proxy)
    host = svc_proxy.provider_host
    addrs = site_addresses(site)
    out = []
    for svc in site.services.values():
        stype = site.catalogue.service_types[svc.type]
        for pub in svc.publish:
            if pub.via != proxy:
                continue
            routes = tuple(Route(pub.path or "/", url, pub.rate_limit, pub.locations)
                           for url in _upstream(site, svc, pub, host))
            listen = None
            if pub.listen is not None:
                listen = next(a.address for a in host_addresses(addrs, host)
                              if a.segment == pub.listen)
            out.append(Published(
                svc.name, tuple(_fqdn(site, n) for n in pub.names),
                tuple(_fqdn(site, n) for n in pub.aliases), routes, pub.auth, listen,
                pub.hidden, pub.default, stype.trusts_proxy,
                *_defaults(stype.publish_defaults, pub), port=pub.port))
    return out


def https_port(proxy: Service) -> int | None:
    """The port a proxy serves a publication on that states none: its https endpoint's."""
    ep = next((e for e in proxy.endpoints if e.name == "https" and e.ports), None)
    return ep.ports.first if ep is not None else None


def _issuer(site: Site) -> str | None:
    hosts = [h for s in site.services.values() if s.type == "acme-issuer"
             for h in providers(site, s.name)]
    return hosts[0] if hosts else None


def node_run(site: Site, host: str) -> bool:
    """Whether the host is a container of a node that creates its containers with `pct`: its
    node's timer starts it, powers it off after the run and mounts a store dataset of the
    node into the consumers beside it. Any other issuer host stays up and has its own timer."""
    from .profile_table import container_roles  # profile_table imports this module

    h = site.hosts[host]
    return (h.kind == "container" and h.placement is not None
            and "fundament.virt.lxc_container" in container_roles(site, h.placement.parent))


def delivery(site: Site, host: str, declared: str | None) -> str:
    """How a certificate reaches its consumer: `self` where declared; `share` for a
    guest of the node of an issuer that node runs (a directory mounted in); `push`
    everywhere else, the guests of an Incus host's issuer included."""
    if declared:
        return declared
    issuer = _issuer(site)
    place = site.hosts[host].placement
    node = site.hosts[issuer].placement.parent if issuer and node_run(site, issuer) else None
    return "share" if place is not None and node is not None and place.parent == node \
        else "push"


def certificates(site: Site) -> list[Certificate]:
    """Per consumer host, one ACME certificate: a proxy's for every name and alias it
    publishes and every redirect it answers, a self-publishing service's for its own. A
    service with `tls: internal-ca` adds one the site CA signs at the host's converge
    (delivery `site-ca`, no issuer host), after the host's ACME one."""
    by_host: dict[tuple[str, str], dict[str, Any]] = {}
    for svc in site.services.values():
        if svc.tls not in ("acme", SITE_CA_TLS):
            continue
        names: list[str] = []
        if is_proxy(site, svc):
            for other in site.services.values():
                for pub in other.publish:
                    if pub.via == svc.name:
                        names += [*pub.names, *pub.aliases]
            names += [*svc.params.get("redirects", {})]
        names += [n for pub in svc.publish if pub.via == "self"
                  for n in (*pub.names, *pub.aliases)]
        for host in providers(site, svc.name):
            entry = by_host.setdefault((host, svc.tls),
                                       {"names": [], "units": [], "declared": None})
            entry["names"] += [n for n in names if n not in entry["names"]]
            entry["units"] += [u for u in svc.units if u not in entry["units"]]
            entry["declared"] = entry["declared"] or svc.delivery
    out = []
    for (host, tls), entry in sorted(by_host.items(),
                                     key=lambda kv: (kv[0][0], kv[0][1] != "acme")):
        if not entry["names"]:
            continue
        fqdns = [_fqdn(site, n) for n in entry["names"]]
        how = SITE_CA if tls == SITE_CA_TLS else delivery(site, host, entry["declared"])
        out.append(Certificate(host, fqdns[0], tuple(fqdns[1:]), how,
                               None if how in ("self", SITE_CA) else _issuer(site),
                               tuple(entry["units"])))
    return out


def _public_dns(site: Site) -> tuple[str, dict[str, Any]] | None:
    found = [(n, p) for n, p in site.info.providers.items() if p.get("type") == "public-dns"]
    return found[0] if found else None


def public_dns_token_ref(site: Site) -> str | None:
    """The token slot of the public-dns provider the DNS plays drive, None without one."""
    found = _public_dns(site)
    return f"site/provider/{found[0]}/token" if found else None


def deploy_key_ref(target: str) -> str:
    """The deploy key slot of a web-hosting provider."""
    return f"site/provider/{target}/deploy-key"


def public_records(site: Site) -> PublicRecords | None:
    """The public zone's records: every name published through a service with an
    exposure, and every redirect of an exposed proxy, at that exposure's address;
    every public extra name; the declared records; the withdrawn ones listed apart.
    None without a public-dns provider."""
    found = _public_dns(site)
    if found is None:
        return None
    _, provider = found
    zone = provider["zone"]
    addrs = site_addresses(site)
    out: list[Record] = []

    def relative(fqdn: str) -> str | None:
        if fqdn == zone:
            return "@"
        return fqdn[:-len(zone) - 1] if fqdn.endswith("." + zone) else None

    def add(fqdn: str, address: str, address6: str | None) -> None:
        name = relative(fqdn)
        if name is None:
            return
        out.append(Record(name, "A", (address,)))
        if address6:
            out.append(Record(name, "AAAA", (address6,)))

    for svc in site.services.values():
        for pub in svc.publish:
            front = svc if pub.via == "self" else site.services[pub.via]
            if front.exposure is None:
                continue
            seg = site.segments[front.exposure.segment]
            rec = next((a for a in addrs if a.segment == seg.name
                        and a.index == front.exposure.index), None)
            if rec is None:
                continue
            for n in (*pub.names, *pub.aliases):
                add(_fqdn(site, n), rec.address, rec.address6)
    for proxy in site.services.values():
        if proxy.type != "reverse-proxy" or proxy.exposure is None:
            continue
        rec = next((a for a in addrs if a.segment == proxy.exposure.segment
                    and a.index == proxy.exposure.index), None)
        for name in proxy.params.get("redirects", {}) if rec else ():
            add(_fqdn(site, name), rec.address, rec.address6)
    for host in site.hosts.values():
        for extra in host.names:
            if extra.public and not extra.retired:
                if host.kind == "cloud_vm":  # the provider's address: the driver fills it in
                    if (name := relative(_fqdn(site, extra.name))) is not None:
                        out.append(Record(name, "A", (), dynamic=host.name))
                    continue
                rec = next(a for a in host_addresses(addrs, host.name) if a.segment == extra.at)
                add(extra_fqdn(site, extra, rec) or "", rec.address, rec.address6)
    for estate in site.cloud.estates.values():
        # The anchor's address is the provider's and changes on a rebuild: the record is
        # the stable name nodes dial (cloud/service-vm.md trap 9), its value the driver's.
        name = relative(_fqdn(site, estate.endpoint))
        anchor = site.services.get(estate.anchor)
        if name is not None and anchor is not None and anchor.provider_host is not None:
            out.append(Record(name, "A", (), dynamic=anchor.provider_host))
    for rec in site.dns_records:
        out.append(Record(str(rec["name"]), str(rec["type"]), tuple(rec["values"]),
                          rec.get("ttl"), rec.get("prio"), mode=rec.get("mode")))
    unique = list(dict.fromkeys(out))
    return PublicRecords(zone, tuple(unique),
                         tuple((r["name"], r["type"], tuple(r.get("values", ())))
                               for r in site.dns_remove),
                         bool(provider.get("deletes", False)))


def public_dns_inputs(site: Site, host: str | None = None) -> dict[str, Any]:
    """What a public-dns driver runs on: its name, token slot and zone, and either the zone's
    records and withdrawals (no host) or the names whose value is that host's public address. A
    dynamic record's value is the driver's to fill; a site without `deletes` withdraws nothing."""
    found, records = _public_dns(site), public_records(site)
    if found is None or records is None:
        raise ModelError([f"site {site.info.name}: no public-dns provider"])
    inputs = {"driver": found[1]["driver"], "token_ref": public_dns_token_ref(site),
              "zone": records.zone}
    if host is not None:
        return {**inputs, "names": [_absolute(r.name, records.zone) for r in records.records
                                    if r.dynamic == host]}

    def row(rec: Record, value: str) -> dict[str, Any]:
        out: dict[str, Any] = {"name": rec.name, "type": rec.type, "content": value}
        # several values at one name stand side by side, whatever the type's default
        if mode := rec.mode or ("multi" if len(rec.values) > 1 else None):
            out["mode"] = mode
        return {**out, **({"ttl": rec.ttl} if rec.ttl is not None else {}),
                **({"prio": rec.prio} if rec.prio is not None else {})}

    return {**inputs,
            "records": [row(r, v) for r in records.records for v in r.values],
            "remove": [{"name": n, "type": t, **({"values": list(v)} if v else {})}
                       for n, t, v in records.remove] if records.deletes else []}


def web_deploy_inputs(site: Site, service: str) -> dict[str, Any]:
    """What the deploy play runs on for a static-site service's one site with
    a `target`: the source (repository, ref, make target, dist directory), the web-hosting
    provider (host, account, docroot, transport, kept names, the host's key lines) and the
    deploy key's slot. A site without a source, a provider without its host key, none or
    several targeted sites are refused by name."""
    svc = site.services.get(service)
    if svc is None or svc.type != "static-site":
        raise ModelError([f"site {site.info.name}: {service} is no static-site service"])
    targeted = {n: s for n, s in svc.params.get("sites", {}).items() if "target" in s}
    if len(targeted) != 1:
        raise ModelError([f"service {service}: one site with a target is deployed; it has "
                          f"{', '.join(sorted(targeted)) or 'none'}"])
    (name, spec), = targeted.items()
    source = spec.get("source")
    if source is None:
        raise ModelError([f"service {service} site {name}: no source {{git, ref?, build?, "
                          "dist?}} to deploy from"])
    provider = site.info.providers[spec["target"]]
    if not provider.get("known_hosts"):
        raise ModelError([f"service {service} site {name}: provider {spec['target']} has no "
                          f"known_hosts; record the host's key lines (ssh-keyscan "
                          f"{provider['host']}) as a site fact"])
    return {
        "service": service, "site": name,
        "git": source["git"], "ref": source.get("ref", "main"),
        "build": source.get("build", ""), "dist": source.get("dist", "."),
        "host": provider["host"], "account": provider["account"],
        "docroot": provider["docroot"], "transport": provider["transport"],
        "keep": list(provider.get("keep") or ()),
        "known_hosts": list(provider["known_hosts"]),
        "key_ref": deploy_key_ref(spec["target"]),
    }


def _absolute(name: str, zone: str) -> str:
    return zone if name == "@" else f"{name}.{zone}"


def cert_probes(site: Site) -> list[Probe]:
    """The public certificate expiry and reachability probe: every name the public zone
    answers for a publication, on the publication's own port where it states one."""
    records = public_records(site)
    if records is None:
        return []
    published = {_fqdn(site, n): pub.port or 443 for svc in site.services.values()
                 for pub in svc.publish for n in pub.names}
    names = sorted({f"{r.name}.{records.zone}" if r.name != "@" else records.zone
                    for r in records.records if r.type in ("A", "AAAA")})
    return [Probe(n, published[n]) for n in names if n in published]


def push_targets(site: Site) -> list[str]:
    """The hosts a certificate is pushed to: where the receiving account is. A parked host is
    in no derived access set; a planned one keeps the account's rules for its installation."""
    return [c.host for c in certificates(site)
            if c.delivery == "push" and not site.hosts[c.host].parked]


def certificate_share(site: Site, host: str) -> tuple[str, str] | None:
    """For a consumer that receives by share: (the issuer's store dataset, the certificate's
    directory under it), the source of the mount the guest gets, so a consumer sees its own key
    and no other; None otherwise."""
    cert = next((c for c in certificates(site) if c.host == host), None)
    if cert is None or cert.delivery != "share":
        return None
    issuer_svc = next(s for s in site.services.values() if s.type == "acme-issuer")
    store = issuer_svc.params.get("store")
    for ds in site.storage.datasets.values():
        for row in ds.mounts:
            if row.host == cert.issuer and row.path == store:
                return ds.name, cert.primary
    return None


# A publication's network auth, as the prefixes a proxy allows.
def network_allow(site: Site, auth: Any) -> list[str]:
    """The source prefixes `auth: {network: {segments, foreign}}` admits, v4 and v6, in the
    order named and once each: what the product's proxy renders its allow list from and what
    `site_publications` hands a site's proxy."""
    out: list[str] = []
    for seg in auth.segments:
        segment = site.segments[seg]
        out += [str(p) for p in (segment.prefix, segment.prefix6) if p]
    for name in auth.foreign:
        out += [str(p) for p in site.foreign[name].prefixes]
    return list(dict.fromkeys(out))

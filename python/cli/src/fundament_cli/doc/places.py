"""Where a successor finds things, from the model alone: the published names with their URLs
and who may pass, the services a person addresses by name and port, each host's names; and
where the memberships live when the model holds none.
"""

from __future__ import annotations

from typing import Any

from fundament_model import all_flows, backend, names, providers
from fundament_model.edge import is_proxy, publications
from fundament_model.entities import Endpoint, Publication, Ref, Service, Site
from fundament_model.entitlements import gate_groups
from fundament_model.hosted import hosted_ldap
from fundament_model.people import directory_services, standing_groups
from fundament_model.query import endpoint_segments
from fundament_model.resolve import host_addresses, site_addresses

from .links import Linker

# Past this many entries a cell names the first ones and the count of the rest.
CELL_ITEMS = 6
# The sources of a service's flows are fewer to name, since each is a longer phrase.
REACHED_ITEMS = 4

# The product's service types a person or an administrator addresses by name and port, beside
# the web addresses, in the order a successor looks for them: (type, what it is).
DIRECT = {"ssh-bastion": "ssh entry point", "ikev2": "VPN (IKEv2)",
          "wireguard": "VPN (WireGuard)", "firewall-gui": "appliance console",
          "remote-console": "out-of-band console", "identity": "directory",
          "idp": "identity provider", "dcv": "remote desktop"}
DEFAULT_PORTS = {"https": 443, "http": 80}


def shorten(items: list[str], limit: int = CELL_ITEMS) -> str:
    if len(items) <= limit:
        return ", ".join(items)
    return f"{', '.join(items[:limit])} and {len(items) - limit} more"


def _port_suffix(port: int | None, scheme: str = "https") -> str:
    return f":{port}" if port is not None and port != DEFAULT_PORTS.get(scheme) else ""


def _url(scheme: str, name: str, port: int | None, path: str | None) -> str:
    return f"{scheme}://{name}{_port_suffix(port, scheme)}{path or '/'}"


def _gate(site: Site, svc: Service, auth: tuple[str, Any], listen: str | None,
          link: Linker) -> str:
    kind, value = auth
    if kind == "oidc":
        value = standing_groups(site, *gate_groups(site, svc.name, value))
        text = f"signed-in members of {', '.join(value)}" if value else "any signed-in person"
    elif kind == "basic":
        text = f"basic auth, password in slot `{value}`"
    elif kind == "network":
        text = "from " + ", ".join((*(link("segment", s) for s in value.segments),
                                    *value.foreign))
    else:
        own = site.catalogue.service_types[svc.type].own_auth
        text = "no gate; the service's own login" if own else "no gate"
    return f"{text}; answered on {link('segment', listen)} only" if listen else text


def _proxy_scheme(proxy: Service) -> tuple[str, int | None]:
    eps = {e.name: e for e in proxy.endpoints}
    scheme = "https" if "https" in eps or "http" not in eps else "http"
    ports = eps[scheme].ports if scheme in eps else None
    return scheme, ports.first if ports else None


def _self_scheme(svc: Service, endpoint: str) -> tuple[str, int | None]:
    ep = next((e for e in svc.endpoints if e.name == endpoint), None)
    scheme = "https" if endpoint == "https" or svc.tls != "none" else "http"
    return scheme, ep.ports.first if ep is not None and ep.ports else None


def web_publications(site: Site) -> list[tuple[Service, Publication, str, int | None]]:
    """Every publication with the scheme and port a client uses: through each proxy (on the
    publication's own port where it states one), then those a service serves itself."""
    out = []
    for proxy in sorted(site.services):
        front = site.services[proxy]
        if not is_proxy(site, front):
            continue
        scheme, port = _proxy_scheme(front)
        out += [(svc, pub, scheme, pub.port or port) for svc in site.services.values()
                for pub in svc.publish if pub.via == proxy and pub.names]
    for svc in site.services.values():
        for pub in svc.publish:
            if pub.via == "self" and pub.names:
                out.append((svc, pub, *_self_scheme(svc, pub.endpoint or "http")))
    return out


def url(site: Site, pub: Publication, scheme: str, port: int | None) -> str:
    """The URL a client types for a publication: its canonical name, port and path."""
    return _url(scheme, f"{pub.names[0]}.{site.info.base_domain}", port, pub.path)


def web_rows(site: Site, link: Linker) -> list[dict[str, Any]]:
    """Every publication, by its canonical name: the URL (on the publication's own port where
    it states one), its redirect names, the service and its providers, the front it passes,
    who may pass."""
    done = {(proxy, p.service, p.names[0]): p for proxy in sorted(site.services)
            if is_proxy(site, site.services[proxy]) for p in publications(site, proxy)
            if p.names}
    rows = []
    for svc, pub, scheme, port in web_publications(site):
        via = "self" if pub.via == "self" else link("service", pub.via)
        own = done.get((pub.via, svc.name, f"{pub.names[0]}.{site.info.base_domain}"))
        rows.append(_web_row(site, svc, pub, scheme, port, via, own, link))
    return sorted(rows, key=lambda r: r["sort"])


def _web_row(site: Site, svc: Service, pub: Any, scheme: str, port: int | None, via: str,
             done: Any, link: Linker) -> dict[str, Any]:
    base = site.info.base_domain
    fqdns = done.names if done is not None else tuple(f"{n}.{base}" for n in pub.names)
    aliases = done.aliases if done is not None else tuple(f"{n}.{base}" for n in pub.aliases)
    return {"sort": (fqdns[0], pub.path or ""),
            "url": _url(scheme, fqdns[0], port, pub.path),
            "also": shorten([*fqdns[1:], *aliases]),
            "service": f"{link('service', svc.name)} ({svc.type})",
            "on": shorten([link("host", h) for h in providers(site, svc.name)]),
            "via": via, "who": _gate(site, svc, pub.auth, pub.listen, link)}


def published_names(site: Site) -> set[str]:
    base = site.info.base_domain
    return {f"{n}.{base}" for svc in site.services.values() for pub in svc.publish
            for n in (*pub.names, *pub.aliases)}


def typed_names(site: Site, host: str, segments: list[str] | None = None,
                published: bool = False) -> list[str]:
    """The names a client types for the host, on these segments where given: the base and
    zone names, not a resolver suffix's copy, none retired. With `segments`, a service's
    names: the host's own addresses only, never its BMC's, and a publication's only where
    `published` and the host has no other."""
    own_addrs = {a.address for a in host_addresses(site_addresses(site), host)}
    found = [n.fqdn for n in names(site, host) if n.suffix is None and not n.retired
             and (segments is None or (n.segment in segments and n.address in own_addrs))]
    taken = published_names(site)
    own = [n for n in found if n not in taken]
    return list(dict.fromkeys(own or (found if published else [])))


def reached_from(site: Site, service: str, link: Linker) -> str:
    """Who the model's flows let reach the service: the sources of every allow flow that
    targets it. A published name's gate is the other table's column."""
    ends = {"anyone" if f.source == Ref("group", "any") else link.ref(f.source)
            for f in all_flows(site) if f.action == "allow" and f.target == Ref("service", service)}
    return shorten(sorted(ends), REACHED_ITEMS) or "no flow admits it"


def _ports(eps: list[Endpoint]) -> str:
    return ", ".join(f"{e.proto}/{e.ports}" for e in eps if e.ports is not None)


def _person_endpoints(site: Site, svc: Service) -> list[Endpoint]:
    """The endpoints a person reaches: not the scrape endpoint, not a private one."""
    stype = site.catalogue.service_types[svc.type]
    hidden = set(stype.private_endpoints)
    if svc.monitoring is not None:
        hidden.add(svc.monitoring.endpoint)
    elif stype.monitoring:
        hidden.add(stype.monitoring.get("endpoint", ""))
    return [e for e in svc.endpoints if e.name not in hidden]


def _no_name(site: Site, host: str, segments: list[str]) -> str:
    own = [a.address for a in host_addresses(site_addresses(site), host)
           if a.segment in segments]
    return f"no name; address {', '.join(own)}" if own else "no name and no address"


def direct_rows(site: Site, link: Linker) -> list[dict[str, Any]]:
    """The services of `DIRECT` no publication covers, one row per provider, and every share
    with its server and export."""
    addrs = site_addresses(site)
    rows = []
    order = list(DIRECT)
    for svc in sorted(site.services.values(),
                      key=lambda s: (order.index(s.type) if s.type in DIRECT else 0, s.name)):
        what = DIRECT.get(svc.type)
        if what is None or svc.publish:
            continue
        eps = _person_endpoints(site, svc)
        https = next((e for e in eps if e.name == "https" and e.ports), None)
        hosts = providers(site, svc.name)
        found: dict[str, list[str]] = {}
        for host in hosts:
            segs = list(dict.fromkeys(s for e in eps for s in endpoint_segments(addrs, e, host)))
            public = [n.fqdn for n in names(site, host) if n.public and not n.retired]
            found[host] = public if svc.type in ("ikev2", "wireguard") and public \
                else typed_names(site, host, segs, published=True)
            if not found[host]:
                found[host] = [_no_name(site, host, segs)]
        if len(hosts) == 1:
            typed = found[hosts[0]]
            named = not typed[0].startswith("no name")
            rows.append({"what": what, "service": svc.name, "on": link("host", hosts[0]),
                         "name": shorten(typed), "ports": _ports(eps),
                         "reached": reached_from(site, svc.name, link),
                         "console": _url("https", typed[0], https.ports.first, None)
                         if https and named else ""})
        elif hosts:
            # A class's providers: one row, each host by its first name.
            rows.append({"what": what, "service": svc.name,
                         "on": shorten([link("host", h) for h in hosts]),
                         "name": shorten([found[h][0] for h in hosts]), "ports": _ports(eps),
                         "reached": reached_from(site, svc.name, link),
                         "console": f"`https://<name>{_port_suffix(https.ports.first)}/` per host"
                         if https else ""})
    for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
        svc = site.services[share.service]
        for host in providers(site, svc.name):
            segs = list(dict.fromkeys(s for e in svc.endpoints
                                      for s in endpoint_segments(addrs, e, host)))
            found = typed_names(site, host, segs, published=True)
            server = found[0] if found else None
            where = (f"{server}:{share.export}" if svc.type == "nfs" else
                     f"//{server}/{share.name}") if server else _no_name(site, host, segs)
            rows.append({"what": f"{svc.type} share {share.name}", "service": svc.name,
                         "on": link("host", host), "name": where,
                         "ports": _ports(list(svc.endpoints)),
                         "reached": reached_from(site, svc.name, link)})
    return rows


def host_name_rows(site: Site, link: Linker) -> list[dict[str, Any]]:
    """Per host the names a client types, the publications' names left to the first table."""
    rows = []
    for host in sorted(site.hosts):
        if found := typed_names(site, host):
            rows.append({"host": link("host", host), "names": shorten(found)})
    return rows


def where(site: Site, link: Linker) -> dict[str, Any]:
    return {"web": web_rows(site, link), "direct": direct_rows(site, link),
            "hosts": host_name_rows(site, link)}


def memberships(site: Site, link: Linker) -> dict[str, Any] | None:
    """Where a directory or hosted directory site keeps its memberships, which the model does
    not hold, and what the product offers to look them up; None on a local site, whose person
    rows are the memberships."""
    kind = backend(site)
    if kind == "directory":
        rows = {r["service"]: r for r in direct_rows(site, link)}
        holders = [(link("service", s), site.services[s].type,
                    link.many("host", providers(site, s)),
                    rows[s]["console"] if s in rows else "")
                   for s in directory_services(site)]
        return {"backend": kind, "holders": holders, "hosted": None,
                "watched": sum(g.watch for g in site.identity.groups.values())}
    hosted = hosted_ldap(site)
    if hosted is None:
        return None
    return {"backend": kind, "holders": [], "hosted": {"name": hosted.name, "uri": hosted.uri,
                                                       "groups": hosted.groups}}

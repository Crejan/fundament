"""Edge: publications on services, TLS modes, the edge providers, dns-records.yml."""

from __future__ import annotations

import re
from typing import Any

from ._check import DOTTED, NAME, Check
from ._parse import prefix_of
from .dns_values import MULTI_VALUE_TYPES, record_fqdn, withdraws
from .edge import certificate_share, certificates, is_proxy, public_records
from .entities import (
    ACME_AGREEMENT,
    ANY,
    AUTH_KINDS,
    RATE_CLASSES,
    RECORD_MODES,
    RECORD_TYPES,
    TLS_MODES,
    UPSTREAM_TLS,
    NetworkAuth,
    Publication,
    Site,
)
from .hosted import hosted_problems
from .mail_relay import relay_problems
from .meshnet import MARK, routing_peers
from .query import endpoint_segments, providers
from .resolve import Address, host_addresses

PUBLISH_KEYS = ("aliases", "path", "endpoint", "upstream_tls", "rate_limit", "locations",
                "listen", "hidden", "default", "port")
# What a provider of each edge type states: required, optional.
PROVIDER_FIELDS = {
    # dns_hook: the ACME client's own name for the provider's DNS API.
    # register_account_and_agree_to_terms: the site's one statement that the issuer registers an
    # account at the CA and agrees to the CA's terms; only true is a statement (not set is a
    # finding on the issuer's host, false is refused).
    "acme": (("directory", "dns", "dns_hook"),
             ("contact", "key_type", "challenge", "wildcard", ACME_AGREEMENT)),
    # known_hosts, the host's key lines, a site fact the deploy pins to.
    "web-hosting": (("host", "account", "docroot", "transport"), ("keep", "known_hosts")),
    "public-dns": (("zone", "driver"), ("deletes",)),
    # dns, {domain}: the client brings a resolver at its own address, a DNS service.
    # api: the management's API base where it is not the management URL's origin.
    # prefix, prefix6: the ranges its peers are numbered from, which a flow's `{mesh: <name>}`
    # source stands for; members: the group of the mesh's own management that the flows from
    # it admit (the operator's devices), named here and never made by the product.
    "mesh": ((), ("driver", "management", "dns", "api", "prefix", "prefix6", "members")),
    # Forced IPv4 resolution of the API and provider-side ingress: off unless the site says.
    # ssh_key: the provider's key object new instances authorize, the automation key's.
    "cloud": (("driver", "accounts", "image_prefix"), ("api_base", "regions", "ipv4_only",
                                                       "ingress", "ssh_key")),
    # hosted-dir: a hosted workspace directory, its LDAP and its id range; an external OIDC
    # issuer, with the vendor's group API where its ID token carries no groups.
    # google-sso: admin_email, the admin the people actions act as with the admin key;
    # name_alias: gone, refused with what holds now (a person's one address, never an alias);
    # shared_clients: one client certificate for each named set of hosts.
    "hosted-ldap": (("uri", "users", "groups", "id_range"),
                    ("admin_email", "name_alias", "shared_clients")),
    "oidc-issuer": (("issuer",), ("groups_api", "admin_email", "group_domain")),
    # user: the relay's login; its password is the slot provider/<name>/password.
    "smtp-relay": (("host", "port", "tls"), ("user",)),
}
CHALLENGES = frozenset({"dns-01", "http-01"})
TRANSPORTS = frozenset({"sftp", "rsync"})
SITE_KEYS = ("auth", "target", "keep_releases", "source")
# What reaches the deploy's mirror script and argv: a docroot of plain
# segments, kept names, a git URL, a ref, a make target, a dist directory. Plain words
# only, so neither lftp nor a shell reads them as anything else.
_SEGMENT = r"[A-Za-z0-9][A-Za-z0-9._-]*"
RELATIVE = re.compile(rf"\.|{_SEGMENT}(/{_SEGMENT})*")
GIT_URL = re.compile(r"(https://|ssh://|git@)[A-Za-z0-9][A-Za-z0-9@:/._+-]*")
HTTPS_URL = re.compile(r"https://[A-Za-z0-9][A-Za-z0-9.-]*(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?")
# Where a cloud provider's token may go over http: the host's own loopback, as a test double sits.
LOOPBACK_URL = re.compile(
    r"http://(127\.0\.0\.1|localhost|\[::1\])(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?")
GIT_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
SOURCE_KEYS = ("git", "ref", "build", "dist")


def tls_of(c: Check, raw: Any, where: str) -> tuple[str, str | None]:
    """`tls`: a mode, or `{mode: acme, delivery: self}` for a service that issues itself."""
    if raw is None:
        return "none", None
    if isinstance(raw, dict):
        if c.mapping(raw, f"{where} tls", ("mode", "delivery")):
            if raw["mode"] != "acme" or raw["delivery"] != "self":
                c.add(f"{where} tls: the mapping form is {{mode: acme, delivery: self}}; "
                      "share and push derive")
            return "acme", "self"
        return "none", None
    if raw not in TLS_MODES:
        c.add(f"{where}: tls {raw!r} is not one of {', '.join(sorted(TLS_MODES))}")
        return "none", None
    return raw, None


def _auth(c: Check, raw: Any, where: str) -> tuple[str, Any] | None:
    if raw == "none":
        return "none", None
    if isinstance(raw, dict) and len(raw) == 1 and next(iter(raw)) in AUTH_KINDS:
        ((kind, spec),) = raw.items()
        here = f"{where} auth {kind}"
        if kind == "oidc" and c.mapping(spec, here, ("groups",)):
            return kind, c.names(spec, "groups", here)
        if kind == "basic" and c.mapping(spec, here, ("slot",)):
            return kind, c.text(spec, "slot", here, pattern=NAME)
        if kind == "network" and c.mapping(spec, here, (), ("segments", "foreign", "mesh")):
            # Foreign rows and mesh providers beside segments, so a mesh can reach a published
            # name
            auth = NetworkAuth(c.names(spec, "segments", here, pattern=NAME),
                               c.names(spec, "foreign", here, pattern=NAME),
                               c.names(spec, "mesh", here, pattern=NAME))
            if not auth.segments and not auth.foreign and not auth.mesh:
                c.add(f"{here}: names segments, foreign, mesh or any of them")
            return kind, auth
        return None
    c.add(f"{where}: auth is none, {{oidc: {{groups}}}}, {{basic: {{slot}}}} or "
          "{network: {segments, foreign}}; it has no default")
    return None


def publish_of(c: Check, raw: Any, where: str) -> tuple[Publication, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where}: publish is a list of publications")
        return ()
    out = []
    for n, spec in enumerate(raw):
        here = f"{where} publication {n}"
        if not c.mapping(spec, here, ("names", "via", "auth"), PUBLISH_KEYS):
            continue
        auth = _auth(c, spec["auth"], here)
        names = c.names(spec, "names", here, pattern=DOTTED)
        if not names:
            c.add(f"{here}: names lists at least the canonical name")
        locations = []
        for m, loc in enumerate(spec.get("locations") or []):
            if c.mapping(loc, f"{here} location {m}", ("path", "return")):
                locations.append(dict(loc))
        path = c.text(spec, "path", here, default=None)
        if path is not None and not path.startswith("/"):
            c.add(f"{here}: path {path} starts with /")
        if auth is None or not names:
            continue
        out.append(Publication(
            names=names, aliases=c.names(spec, "aliases", here, pattern=DOTTED),
            via=c.text(spec, "via", here, pattern=NAME) or "", path=path,
            endpoint=c.text(spec, "endpoint", here, default="", pattern=NAME),
            upstream_tls=c.text(spec, "upstream_tls", here, default="none",
                                choices=UPSTREAM_TLS),
            auth=auth, rate_limit=c.text(spec, "rate_limit", here, default=None,
                                         choices=RATE_CLASSES),
            locations=tuple(locations), listen=c.text(spec, "listen", here, default=None),
            hidden=c.flag(spec, "hidden", here), default=c.flag(spec, "default", here),
            port=c.integer(spec, "port", here, default=None, low=1, high=65535)))
    return tuple(out)


def records_of(c: Check, data: Any) -> tuple[tuple[dict, ...], tuple[dict, ...]]:
    where = "dns-records.yml"
    if data is None or not c.mapping(data, where, (), ("records", "remove")):
        return (), ()
    records, remove = [], []
    for n, rec in enumerate(data.get("records") or []):
        here = f"{where} record {n}"
        if c.mapping(rec, here, ("name", "type", "values"), ("ttl", "prio", "mode")):
            c.text(rec, "type", here, choices=RECORD_TYPES)
            c.integer(rec, "ttl", here, default=None, low=60)
            c.integer(rec, "prio", here, default=None, low=0)
            if not isinstance(rec["values"], list) or not rec["values"]:
                c.add(f"{here}: values is a non-empty list")
                continue
            c.text(rec, "mode", here, default=None, choices=RECORD_MODES)
            records.append({**rec, "values": [str(v) for v in rec["values"]]})
    for n, rec in enumerate(data.get("remove") or []):
        here = f"{where} remove {n}"
        if not c.mapping(rec, here, ("name", "type"), ("values",)):
            continue
        row = {"name": str(rec["name"]), "type": str(rec["type"]).upper()}
        if "values" in rec:
            values = rec["values"]
            if row["type"] not in MULTI_VALUE_TYPES:
                c.add(f"{here}: values name single records of {', '.join(MULTI_VALUE_TYPES)}; "
                      f"a {row['type']} is withdrawn whole, without values")
            elif not isinstance(values, list) or not values:
                c.add(f"{here}: values is a non-empty list")
            else:
                row["values"] = [str(v) for v in values]
        remove.append(row)
    return tuple(records), tuple(remove)


def check_records(site: Site) -> list[str]:
    """dns-records.yml against what the model states, derived records included: nothing is
    stated and withdrawn at once, and `mode: single` has no second value beside it."""
    found = public_records(site)
    if found is None:
        return []
    stated: dict[tuple[str, str], list[tuple[str | None, int | None]]] = {}
    for rec in found.records:  # a dynamic record states its name, its value is the driver's
        stated.setdefault((record_fqdn(rec.name, found.zone), rec.type), []).extend(
            (v, rec.prio) for v in rec.values or (None,))
    problems = []
    for n, row in enumerate(site.dns_remove):
        here = f"dns-records.yml remove {n} ({row['name']} {row['type']})"
        there = stated.get((record_fqdn(row["name"], found.zone), row["type"]), [])
        if "values" not in row:
            if there:
                hint = (", or name in `values` what goes" if row["type"] in MULTI_VALUE_TYPES
                        else "")
                problems.append(f"{here}: withdraws a record the model states; drop the "
                                f"row{hint}")
            continue
        problems += [f"{here}: value {w!r} is both stated and withdrawn" for w in row["values"]
                     if any(v is not None and withdraws(row["type"], w, v, prio)
                            for v, prio in there)]
    for n, rec in enumerate(site.dns_records):
        key = (record_fqdn(rec["name"], found.zone), rec["type"])
        if rec.get("mode") == "single" and len(set(stated.get(key, []))) > 1:
            problems.append(f"dns-records.yml record {n} ({rec['name']} {rec['type']}): mode "
                            "single, but the model states more than one value there")
    return problems


def provider_problems(site: Site) -> list[str]:
    problems = []
    providers = site.info.providers
    for name, spec in providers.items():
        kind = spec.get("type")
        if kind not in PROVIDER_FIELDS:
            continue
        where = f"site {site.info.name} provider {name}"
        required, optional = PROVIDER_FIELDS[kind]
        missing = [k for k in required if k not in spec]
        unknown = sorted(set(spec) - {"type"} - set(required) - set(optional))
        if missing:
            problems.append(f"{where}: missing {', '.join(missing)}")
        if unknown:
            problems.append(f"{where}: unknown key(s) {', '.join(unknown)} (a {kind} states "
                            f"{', '.join((*required, *optional))})")
        if kind == "acme":
            if providers.get(spec.get("dns"), {}).get("type") != "public-dns":
                problems.append(f"{where}: dns {spec.get('dns')} is no public-dns provider")
            if ACME_AGREEMENT in spec and spec[ACME_AGREEMENT] is not True:
                problems.append(f"{where}: {ACME_AGREEMENT} is true or left out: a site that does "
                                "not agree to the CA's terms drops this acme provider and every "
                                "service with tls acme")
            if spec.get("challenge", "dns-01") not in CHALLENGES:
                problems.append(f"{where}: challenge is one of {', '.join(sorted(CHALLENGES))}")
            if spec.get("dns_hook") == "dns_hetzner":
                problems.append(f"{where}: dns_hook dns_hetzner speaks the retired DNS console "
                                "API and the ACME client no longer ships it; name "
                                "dns_hetznercloud, whose dns-env record is HETZNER_TOKEN, a "
                                "Cloud API token")
        if kind == "web-hosting" and spec.get("transport") not in TRANSPORTS:
            problems.append(f"{where}: transport is one of {', '.join(sorted(TRANSPORTS))}")
        if kind == "web-hosting":  # the deploy role's sftp or rsync login
            c = Check()
            c.offsite_login(spec, "account", where, default=None)
            if not DOTTED.fullmatch(str(spec.get("host", ""))):
                c.add(f"{where}: host is a DNS name")
            if not RELATIVE.fullmatch(str(spec.get("docroot", ""))):
                c.add(f"{where}: docroot is a relative path of plain segments")
            for kept in spec.get("keep") or ():
                if not isinstance(kept, str) or not re.fullmatch(_SEGMENT, kept):
                    c.add(f"{where}: keep entry {kept!r} is one plain name")
            lines = spec.get("known_hosts")
            if lines is not None and not (isinstance(lines, list) and lines and all(
                    isinstance(line, str) and len(line.split()) >= 3
                    and line.split()[0] in (spec.get("host"), f"[{spec.get('host')}]:22")
                    for line in lines)):
                c.add(f"{where}: known_hosts is a list of the host's key lines, each "
                      f"`{spec.get('host')} <type> <key>` (ssh-keyscan prints them)")
            problems += c.problems
        if kind == "cloud" and "api_base" in spec:
            base = spec["api_base"]
            if not (isinstance(base, str)
                    and (HTTPS_URL.fullmatch(base) or LOOPBACK_URL.fullmatch(base))):
                # The account's token goes there from the controller, the booking service and
                # the zone host.
                problems.append(f"{where}: api_base {base!r} is not an https URL; the account's "
                                "token is sent to it (http only to a loopback address)")
        if kind == "mesh" and "api" in spec and not (
                isinstance(spec["api"], str) and HTTPS_URL.fullmatch(spec["api"])):
            problems.append(f"{where}: api {spec['api']!r} is an https URL, the API base")
        if kind == "mesh" and "api" not in spec and spec.get("management") and not (
                isinstance(spec["management"], str)
                and spec["management"].startswith("https://")):
            # The API base derives from it (`mesh_api`) and the admin token goes there.
            problems.append(f"{where}: management {spec['management']!r} is not an https URL; "
                            "the admin token is sent to the API base derived from it, so state "
                            "an https `api`, or an https `management`")
        if kind == "mesh":
            for key, family in (("prefix", 4), ("prefix6", 6)):
                if key in spec:
                    c = Check()
                    prefix_of(c, spec[key], f"{where} {key}", family)
                    problems += c.problems
            if "members" in spec and not (
                    isinstance(spec["members"], str) and spec["members"].strip()
                    and not spec["members"].startswith(MARK)):
                problems.append(f"{where}: members is the name of one group of the mesh's "
                                f"management, one the product does not own (no {MARK} prefix)")
        if kind == "mesh":
            taken = {f"route-{seg}" for seg in routing_peers(site, name)}
            problems += [f"{where}: flow {flow.name} has the name of the group of the routing "
                         f"peers of segment {flow.name[len('route-'):]} ({MARK}{flow.name}) in "
                         "the management; rename the flow"
                         for flow in site.flows if flow.name in taken]
        if kind == "mesh" and "dns" in spec:
            c = Check()
            if c.mapping(spec["dns"], f"{where} dns", ("domain",)):
                c.text(spec["dns"], "domain", f"{where} dns", pattern=DOTTED)
            problems += c.problems
        if kind == "public-dns" and not isinstance(spec.get("deletes", False), bool):
            problems.append(f"{where}: deletes is true or false")
    return problems + hosted_problems(site) + relay_problems(site)


def _source_problems(raw: Any, where: str) -> list[str]:
    """A site's source: the repository, the ref, the make target that builds
    it and the directory the build leaves (the clone's root as `.`)."""
    c = Check()
    if c.mapping(raw, where, ("git",), SOURCE_KEYS[1:]):
        c.text(raw, "git", where, pattern=GIT_URL)
        c.text(raw, "ref", where, default="main", pattern=GIT_REF)
        c.text(raw, "build", where, default=None, pattern=re.compile(_SEGMENT))
        c.text(raw, "dist", where, default=".", pattern=RELATIVE)
    return c.problems


def _reach(addresses: list[Address], proxy: str, host: str,
           segments: list[str]) -> Address | None:
    """The provider's address the proxy reaches it on: on a segment both hold."""
    held = {a.segment for a in host_addresses(addresses, proxy)}
    return next((a for a in host_addresses(addresses, host)
                 if a.segment in segments and a.segment in held), None)


def check_edge(site: Site, addresses: list[Address]) -> list[str]:
    problems = provider_problems(site)
    cat = site.catalogue
    issuers = [s for s in site.services.values() if s.type == "acme-issuer"]
    acme = [n for n, p in site.info.providers.items() if p.get("type") == "acme"]
    defaults: dict[str, str] = {}
    # (proxy, stated port) -> the publications on it with their listen segment
    ports: dict[tuple[str, int], list[tuple[str, str | None]]] = {}
    for svc in site.services.values():
        where = f"service {svc.name}"
        stype = cat.service_types.get(svc.type)
        if stype is None:
            continue
        if svc.tls == "acme" and not acme:
            problems.append(f"{where}: tls acme, but site.yml has no acme provider")
        if svc.tls == "acme" and svc.delivery is None and not issuers:
            problems.append(f"{where}: tls acme, but no acme-issuer service delivers it; or "
                            "say {mode: acme, delivery: self}")
        if svc.type == "reverse-proxy":
            for name, target in svc.params.get("redirects", {}).items():
                if not DOTTED.fullmatch(name):
                    problems.append(f"{where}: redirect {name!r} is not a name")
                elif not (isinstance(target, str) and DOTTED.fullmatch(target)):
                    problems.append(f"{where}: redirect {name}: target {target!r} is not a "
                                    "name")
        if svc.type == "static-site":
            for name, spec in svc.params.get("sites", {}).items():
                if not isinstance(spec, dict) or not set(spec) <= set(SITE_KEYS) or (
                        "auth" not in spec):
                    problems.append(f"{where}: site {name} is {{auth, target?, "
                                    "keep_releases?, source?}}")
                elif "target" in spec and site.info.providers.get(spec["target"], {}).get(
                        "type") != "web-hosting":
                    problems.append(f"{where}: site {name} target {spec['target']} is no "
                                    "web-hosting provider")
                elif "source" in spec:
                    problems += _source_problems(spec["source"], f"{where} site {name} source")
        for pub in svc.publish:
            here = f"{where} publication {pub.names[0]}"
            if stype.tls_front and pub.via == "self":
                problems.append(f"{here}: type {svc.type} serves plain HTTP; publish it "
                                f"through a proxy that terminates TLS: {_front_hint(svc, pub)}")
                continue
            if (pub.endpoint or "http") in stype.private_endpoints:
                problems.append(f"{here}: endpoint {pub.endpoint} of type {svc.type} is never "
                                "published")
                continue
            if pub.via == "self":
                proxy_host = svc.provider_host
            else:
                proxy = site.services.get(pub.via)
                if proxy is None or not is_proxy(site, proxy):
                    problems.append(f"{here}: via {pub.via} is no proxy service (a type with "
                                    "proxy: true)")
                    continue
                if proxy.provider_host is None:
                    problems.append(f"{here}: proxy {pub.via} is provided by a class; a "
                                    "publication names one host")
                    continue
                proxy_host = proxy.provider_host
                if pub.default:
                    other = defaults.setdefault(pub.via, svc.name)
                    if other != svc.name:
                        problems.append(f"{here}: proxy {pub.via} serves {other} by default "
                                        "already")
            ep_name = pub.endpoint or "http"
            ep = next((e for e in svc.endpoints if e.name == ep_name), None)
            if ep is None or ep.ports is None:
                problems.append(f"{here}: endpoint {ep_name} is no port endpoint of the "
                                "service; name it")
                continue
            if pub.auth[0] == "none" and not (stype.own_auth or pub.listen):
                problems.append(f"{here}: auth none needs a type that authenticates its own "
                                "users or a listen restriction (publishing adds no "
                                "authentication)")
            if pub.auth[0] == "oidc":
                if not stype.oidc_gate:
                    problems.append(f"{here}: auth oidc needs a type that gates on its serving "
                                    "host (oidc_gate); the proxy adds no authentication")
                for group in pub.auth[1]:
                    if group not in site.identity.groups:
                        problems.append(f"{here}: oidc group {group} is no identity group")
            if pub.auth[0] == "network":
                for seg in pub.auth[1].segments:
                    if seg not in site.segments:
                        problems.append(f"{here}: network segment {seg} is no segment")
                for name in pub.auth[1].foreign:
                    if name not in site.foreign:
                        problems.append(f"{here}: network foreign {name} is no foreign row "
                                        "of policy.yml")
                for name in pub.auth[1].mesh:
                    if not (site.info.providers.get(name) or {}).get("prefix"):
                        problems.append(f"{here}: network mesh {name} is no mesh provider "
                                        "that states a prefix")
            if pub.listen is not None and not any(
                    a.segment == pub.listen for a in host_addresses(addresses, proxy_host or "")):
                problems.append(f"{here}: listen {pub.listen}: the proxy holds no address "
                                "there")
            if pub.via == "self":
                if pub.port is not None:
                    problems.append(f"{here}: port {pub.port}: a publication via self is "
                                    f"served on its endpoint {ep_name}'s port; state it there")
                continue
            if pub.port is not None:
                problems += _own_port(site, pub, here)
                ports.setdefault((pub.via, pub.port), []).append((here, pub.listen))
            for host in providers(site, svc.name):
                rec = _reach(addresses, proxy_host, host,
                             endpoint_segments(addresses, ep, host))
                if host != proxy_host and rec is None:
                    problems.append(f"{here}: proxy {proxy_host} holds no address on a "
                                    f"segment {host} serves {ep_name} on")
                elif (pub.upstream_tls == "none" and host != proxy_host
                      and site.segments[rec.segment].role != "backend"):
                    problems.append(f"{here}: a plain upstream runs on a backend segment or "
                                    "on the proxy itself; say upstream_tls (plain: the segment "
                                    "carries it in clear and the site accepts that)")
    for (proxy, port), held in ports.items():
        first, listen = held[0]
        problems += [f"{later}: port {port} of proxy {proxy} is {first}'s, on listen {listen}; "
                     f"this one listens on {other}: one port of a proxy, one listen set"
                     for later, other in held[1:] if other != listen]
    problems += _fronted_flows(site)
    if not problems:
        for cert in certificates(site):
            if cert.delivery == "share" and certificate_share(site, cert.host) is None:
                problems.append(f"certificate of {cert.host}: delivered by share, but no "
                                f"dataset is mounted on {cert.issuer} at the issuer's store")
    return problems


def _own_port(site: Site, pub: Publication, here: str) -> list[str]:
    """A publication on a port of its own through a proxy: bound to one address (`listen`),
    for the sources its `auth: network` names (the pass derives from them), and on no port
    an endpoint of the proxy holds on every address."""
    problems = []
    if pub.listen is None:
        problems.append(f"{here}: port {pub.port} needs listen: a publication on its own port "
                        "is bound to one address of the proxy")
    if pub.auth[0] != "network":
        problems.append(f"{here}: port {pub.port} needs auth network: the pass to it derives "
                        "from the sources that names")
    proxy = site.services[pub.via]
    problems += [f"{here}: port {pub.port} is where proxy {proxy.name}'s endpoint {e.name} "
                 "listens on every address; take a port the proxy has no endpoint on"
                 for e in proxy.endpoints if e.ports is not None and e.proto == "tcp"
                 and e.ports.first <= pub.port <= e.ports.last]
    return problems


def _front_hint(svc: Any, pub: Any) -> str:
    """The rows a site writes instead of a plain publication."""
    names = ", ".join(pub.names)
    return (f"a service of type reverse-proxy (fundament.edge.nginx_reverse_proxy) on "
            f"{svc.provider_host or 'its host'}, or a site's own proxy type, and "
            f"{{names: [{names}], via: <that service>, auth: {pub.auth[0]}}}")


def _fronted_flows(site: Site) -> list[str]:
    """No declared flow opens a TLS-fronted or private endpoint to a foreign
    source or to every address: the proxy's derived flow is the one way in."""
    problems: list[str] = []
    cat = site.catalogue
    for flow in site.flows:
        if flow.target.kind != "service" or flow.action != "allow":
            continue
        public = flow.source.kind == "foreign" or (
            flow.source.kind == "group" and flow.source.name == ANY)
        svc = site.services.get(flow.target.name)
        stype = cat.service_types.get(svc.type) if svc is not None else None
        if not public or stype is None or not (stype.tls_front or stype.private_endpoints):
            continue
        hint = (_front_hint(svc, svc.publish[0]) if svc.publish
                else "a publication through a proxy that terminates TLS")
        private = "".join(f", {e}" for e in stype.private_endpoints)
        problems.append(f"flow {flow.name}: opens {svc.name} (type {svc.type}) to "
                        f"{flow.source.name}: its plain HTTP{private}; the way in from "
                        f"there is the proxy's: {hint}")
    return problems

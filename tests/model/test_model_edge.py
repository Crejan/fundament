"""Edge (R3.11): publications, TLS modes and deliveries, providers, dns-records.yml,
certificates, public records, certificate probes, and what they contribute."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    all_flows,
    cert_probes,
    certificates,
    command_accounts,
    flows_to,
    names,
    public_records,
    publications,
)
from fundament_model.edge import Certificate, Probe, Record, Route


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_publications_of_a_proxy(site):
    pub, idp = publications(site, "proxy")
    assert (pub.service, pub.names, pub.aliases) == ("wiki", ("wiki.example.org",),
                                                     ("docs.example.org",))
    # The wiki runs on the proxy's own host: the upstream is loopback, plain is fine.
    assert pub.routes == (Route("/", "http://127.0.0.1:8443", "general",
                                ({"path": "/admin", "return": 404},)),)
    assert (pub.auth, pub.trusts_proxy) == (("oidc", ("staff",)), True)
    # The IdP's type defaults: its admin console answers 404 off an admin-bound
    # publication, its credential endpoints sit in the auth rate class.
    assert (idp.service, idp.locations, idp.rate_paths) == (
        "login", ({"path": "/admin", "return": 404},), (("/realms", "auth"),))
    assert idp.routes[0].upstream == "http://198.51.100.2:8080"  # plain on the backend
    with pytest.raises(ModelError, match="no reverse-proxy service wiki"):
        publications(site, "wiki")


def test_published_names_join_the_internal_names(site):
    jump = {n.fqdn for n in names(site, "jump")}
    assert {"wiki.example.org", "docs.example.org"} <= jump
    assert "pages.example.org" in {n.fqdn for n in names(site, "spoke1")}


def test_certificates_with_redirects_and_derived_deliveries(site):
    assert certificates(site) == [
        Certificate("jump", "wiki.example.org",
                    ("docs.example.org", "id.example.org", "old-wiki.example.org"),
                    "share", "acme1", ("nginx.service",)),
        Certificate("spoke1", "pages.example.org", (), "push", "acme1",
                    ("static-site.service",))]


def test_self_delivery_is_declared(copy):
    copy.replace("services.yml", "  provided_by: {host: spoke1}\n  tls: acme",
                 "  provided_by: {host: spoke1}\n  tls: {mode: acme, delivery: self}")
    cert = next(c for c in certificates(copy.load()) if c.host == "spoke1")
    assert (cert.delivery, cert.issuer) == ("self", None)


def test_a_push_consumer_carries_the_receiver_account(site):
    (acct,) = [a for a in command_accounts(site, "spoke1") if a.name == "cert-push"]
    assert (acct.name, acct.sources) == ("cert-push", ("192.0.2.42/32",
                                                       "2001:db8:0:10::42/128"))
    flow = next(f for f in all_flows(site) if f.name == "command-cert-push-spoke1-acme1")
    assert (flow.source.name, flow.target.name) == ("acme1", "sshd")


def test_public_records(site, second):
    records = public_records(site)
    assert records.zone == "example.org" and records.deletes is False
    assert records.records == (
        Record("wiki", "A", ("198.51.100.194",)), Record("docs", "A", ("198.51.100.194",)),
        Record("id", "A", ("198.51.100.194",)),
        Record("old-wiki", "A", ("198.51.100.194",)), Record("vpn", "A", ("198.51.100.194",)),
        Record("nodes-gw", "A", (), dynamic="anchor1"),  # the estate's anchor endpoint
        Record("@", "MX", ("10 mail.example.net.",), 3600, 10),
        Record("www", "CNAME", ("wiki.example.org.",)))
    assert records.remove == (("legacy", "A"),)
    assert public_records(second) is None


def test_cert_probes(site):
    assert cert_probes(site) == [Probe("id.example.org", 443), Probe("wiki.example.org", 443)]


def test_a_proxy_reaches_an_upstream_on_another_host(copy):
    copy.replace("services.yml", "  type: wiki\n  provided_by: {host: jump}",
                 "  type: wiki\n  provided_by: {host: store}")
    copy.replace("services.yml", "      endpoint: https\n", "      endpoint: https\n"
                 "      upstream_tls: internal-ca\n")
    site = copy.load()
    pub = publications(site, "proxy")[0]
    assert pub.routes[0].upstream == "https://192.0.2.66:8443"
    # The wiki, now off the proxy's host, reaches the IdP's public front as a client.
    oidc = next(f for f in all_flows(site) if f.origin == "oidc")
    assert (oidc.name, oidc.source.name, oidc.target.name, oidc.hosts, oidc.endpoints) == (
        "oidc-wiki", "store", "proxy", ("jump",), ("https",))
    flow = next(f for f in all_flows(site) if f.origin == "proxy")
    assert (flow.name, flow.source.name, flow.hosts, flow.endpoints) == (
        "proxy-proxy-wiki", "jump", ("store",), ("https",))
    assert any(r.flow == "proxy-proxy-wiki" for r in flows_to(site, "store"))


def test_a_plain_upstream_runs_on_a_backend_segment_or_loopback(copy):
    copy.replace("services.yml", "  type: wiki\n  provided_by: {host: jump}",
                 "  type: wiki\n  provided_by: {host: store}")
    fails(copy, "service wiki publication wiki: a plain upstream runs on a backend segment "
                "or on the proxy itself; say upstream_tls")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("services.yml", "      auth: {oidc: {groups: [staff]}}\n", "",
     "service wiki publication 0: missing auth"),
    ("services.yml", "auth: {oidc: {groups: [staff]}}", "auth: none",
     "auth none needs a type that authenticates its own users or a listen restriction"),
    ("services.yml", "auth: {oidc: {groups: [staff]}}", "auth: open",
     "auth is none, {oidc: {groups}}, {basic: {slot}} or {network: {segments}}"),
    ("services.yml", "groups: [staff]}}", "groups: [crew]}}", "oidc group crew is no identity"),
    ("services.yml", "      via: proxy\n", "      via: files\n",
     "via files is no reverse-proxy service"),
    ("services.yml", "      endpoint: https\n", "      endpoint: smtp\n",
     "endpoint smtp is no port endpoint of the service"),
    ("services.yml", "listen: remote}", "listen: guest}",
     "listen guest: the proxy holds no address there"),
    ("services.yml", "  tls: acme\n  exposure", "  tls: {mode: acme, delivery: push}\n  "
     "exposure", "the mapping form is {mode: acme, delivery: self}"),
    ("services.yml", "  tls: acme\n  exposure", "  tls: letsencrypt\n  exposure",
     "tls 'letsencrypt' is not one of"),
    ("services.yml", "target: webspace", "target: dns-host",
     "site handbook target dns-host is no web-hosting provider"),
    ("site.yml", "dns: dns-host,", "dns: webspace,", "dns webspace is no public-dns provider"),
    ("site.yml", "transport: sftp", "transport: ftp", "transport is one of rsync, sftp"),
    ("site.yml", "zone: example.org, driver: rfc2136", "zone: example.org",
     "provider dns-host: missing driver"),
    ("dns-records.yml", "type: CNAME", "type: ALIAS", "type 'ALIAS' is not one of"),
    ("storage.yml", "    mounts: [{host: acme1, path: /srv/certificates}]\n",
     "    mounts: [{host: acme1, path: /srv/store}]\n",
     "certificate of jump: delivered by share, but no dataset is mounted on acme1"),
])
def test_edge_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_acme_needs_a_provider(copy):
    copy.replace("site.yml", '  certs: {type: acme, directory: "https://acme.example.net/'
                 'directory", dns: dns-host,\n          wildcard: [office]}\n', "")
    fails(copy, "service proxy: tls acme, but site.yml has no acme provider")


def test_redirect_names_resolve_like_published_names(site):
    assert "old-wiki.example.org" in {n.fqdn for n in names(site, "jump")}
    assert Record("old-wiki", "A", ("198.51.100.194",)) in public_records(site).records


@pytest.mark.parametrize("redirects, problem", [
    ("{old-wiki: Wiki Home}", "redirect old-wiki: target 'Wiki Home' is not a name"),
    ("{Old_Wiki: wiki}", "redirect 'Old_Wiki' is not a name"),
    ("{old-wiki: nowhere}", "redirect old-wiki: target nowhere is no name the proxy "
                            "publishes"),
])
def test_redirects_map_names_to_names(copy, redirects, problem):
    copy.replace("services.yml", "params: {redirects: {old-wiki: wiki}}",
                 f"params: {{redirects: {redirects}}}")
    fails(copy, f"service proxy: {problem}")

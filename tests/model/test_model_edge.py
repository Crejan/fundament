"""Edge (R3.11): publications, TLS modes and deliveries, providers, dns-records.yml,
certificates, public records, certificate probes, and what they contribute."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    all_flows,
    certificates,
    flows_to,
    names,
    public_records,
    publications,
)
from fundament_model.edge import Certificate, Record, Route


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_publications_of_a_proxy(site):
    pub, handbook, idp, _seats = publications(site, "proxy")
    assert (pub.service, pub.names, pub.aliases) == ("wiki", ("wiki.example.org",),
                                                     ("docs.example.org",))
    # The wiki runs on the proxy's own host: the upstream is loopback, plain is fine.
    assert pub.routes == (Route("/", "http://127.0.0.1:8443", "general",
                                ({"path": "/admin", "return": 404},)),)
    assert (pub.auth, pub.trusts_proxy) == (("none", None), True)
    # The gate is the serving host's; the proxy reaches it on the backend, plainly.
    assert (handbook.auth, handbook.routes[0].upstream) == (
        ("oidc", ("team",)), "http://198.51.100.2:8445")
    # The IdP's type defaults: its admin console answers 404 off an admin-bound
    # publication, its credential endpoints sit in the auth rate class.
    assert (idp.service, idp.locations, idp.rate_paths) == (
        "login", ({"path": "/admin", "return": 404},), (("/realms", "auth"),))
    assert idp.routes[0].upstream == "http://198.51.100.2:8080"  # plain on the backend
    with pytest.raises(ModelError, match="no proxy service wiki"):
        publications(site, "wiki")


def test_published_names_join_the_internal_names(site):
    jump = {n.fqdn for n in names(site, "jump")}
    assert {"wiki.example.org", "docs.example.org"} <= jump
    assert "pages.example.org" in {n.fqdn for n in names(site, "spoke1")}


def test_certificates_with_redirects_and_derived_deliveries(site):
    assert certificates(site) == [
        Certificate("jump", "wiki.example.org",
                    ("docs.example.org", "handbook.example.org", "id.example.org",
                     "seats.example.org", "old-wiki.example.org"),
                    "share", "acme1", ("nginx.service",)),
        Certificate("spoke1", "pages.example.org", (), "push", "acme1",
                    ("nginx.service",))]


def test_public_records(site, second):
    records = public_records(site)
    assert records.zone == "example.org" and records.deletes is False
    assert records.records == (
        Record("wiki", "A", ("198.51.100.194",)), Record("docs", "A", ("198.51.100.194",)),
        Record("handbook", "A", ("198.51.100.194",)), Record("id", "A", ("198.51.100.194",)),
        Record("seats", "A", ("198.51.100.194",)), Record("old-wiki", "A", ("198.51.100.194",)),
        Record("vpn", "A", ("198.51.100.194",)),
        Record("nodes-gw", "A", (), dynamic="anchor1"),  # the estate's anchor endpoint
        Record("@", "MX", ("10 mail.example.net.",), 3600, 10),
        Record("www", "CNAME", ("wiki.example.org.",)))
    assert records.remove == (("legacy", "A", ()),)
    assert public_records(second) is None


@pytest.mark.parametrize(("rows", "problem"), [
    ("{name: www, type: CNAME}",
     "dns-records.yml remove 1 (www CNAME): withdraws a record the model states; drop the row"),
    ("{name: example.org., type: mx}", "remove 1 (example.org. MX): withdraws a record the "
     "model states; drop the row, or name in `values` what goes"),
    ("{name: wiki, type: A}", "remove 1 (wiki A): withdraws a record the model states"),
    ('{name: "@", type: MX, values: [mx.example.com, MAIL.example.net]}',
     "remove 1 (@ MX): value 'MAIL.example.net' is both stated and withdrawn"),
    ("{name: legacy, type: A, values: [192.0.2.9]}",
     "remove 1: values name single records of TXT, MX, CAA, SRV, NS"),
])
def test_check_refuses_a_withdrawal_of_what_the_model_states(copy, rows, problem):
    copy.append("dns-records.yml", f"  - {rows}\n")
    fails(copy, problem)


def test_values_withdraw_beside_a_stated_record_where_the_provider_deletes(copy):
    from fundament_model.edge import public_dns_inputs

    copy.append("dns-records.yml", '  - {name: "@", type: MX, values: ["20 mail.example.net"]}\n')
    assert public_dns_inputs(copy.load())["remove"] == []
    copy.replace("site.yml", "driver: rfc2136", "driver: rfc2136, deletes: true")
    assert public_dns_inputs(copy.load())["remove"] == [
        {"name": "legacy", "type": "A"},
        {"name": "@", "type": "MX", "values": ["20 mail.example.net"]}]


def test_a_records_mode_reaches_the_driver(copy):
    from fundament_model.edge import public_dns_inputs

    copy.replace("dns-records.yml", "values: [wiki.example.org.]",
                 "values: [wiki.example.org.], mode: single")
    rows = public_dns_inputs(copy.load())["records"]
    assert next(r for r in rows if r["name"] == "www")["mode"] == "single"
    copy.replace("dns-records.yml", "prio: 10}", "prio: 10, mode: single}")
    copy.replace("dns-records.yml", "records:\n",
                 'records:\n  - {name: "@", type: MX, values: [mx.example.com.], prio: 20}\n')
    fails(copy, "record 1 (@ MX): mode single, but the model states more than one value there")


def test_the_dashboards_type_authenticates_its_own_users(site, copy):
    """Like the idp, the dashboard server signs its users in itself, so it publishes
    at a path behind the proxy's TLS with `auth: none` and no second gate."""
    assert site.catalogue.service_types["dashboards"].own_auth is True
    copy.append("services.yml", "boards:\n  type: dashboards\n  provided_by: {host: store}\n"
                "  segments: [backend]\n  publish:\n    - names: [boards]\n      path: /boards\n"
                "      via: proxy\n      endpoint: http\n      auth: none\n")
    pub = next(p for p in publications(copy.load(), "proxy") if p.service == "boards")
    assert (pub.auth, pub.routes[0].path) == (("none", None), "/boards")


def test_a_cloud_vms_public_name_is_a_dynamic_record_at_no_attachment(copy):
    """A cloud VM holds no public attachment; its `public` extra name is the
    provider's answer, a dynamic record the driver's play writes, answered by no resolver."""
    from fundament_model.edge import public_dns_inputs

    copy.append("hosts/spoke1.yml", "names:\n  - {name: book, public: true}\n")
    site = copy.load()
    assert Record("book", "A", (), dynamic="spoke1") in public_records(site).records
    assert public_dns_inputs(site, "spoke1")["names"] == ["book.example.org"]
    assert "book.example.org" not in {n.fqdn for n in names(site, "spoke1")}
    copy.replace("hosts/spoke1.yml", "{name: book, public: true}",
                 "{name: book, public: true, at: nodes}")
    fails(copy, "cloud_vm spoke1 name book: a public name of a cloud VM is the provider's "
                "address; it sits at no attachment and in no zone")


def test_a_self_published_name_on_a_public_host_is_answered_publicly(copy):
    """A publication under a cloud VM's public name derives no site name: the resolvers
    recurse to the public record. The VM's tunnel name and a `listen` publication stay."""
    from fundament_model import opnsense
    from fundament_model.query import live_names

    copy.replace("segments.yml", "  role: vpn\n", "  role: vpn\n  zone: remote\n")
    copy.append("hosts/spoke1.yml", "names:\n  - {name: book, public: true}\n")
    copy.replace("services.yml", "    - {names: [pages], via: self, auth: none, listen: remote}\n",
                 "    - {names: [pages], via: self, auth: none, listen: remote}\n"
                 "    - {names: [book], via: self, auth: {oidc: {groups: [team]}}}\n")
    site = copy.load()
    overrides = {i["fields"]["hostname"] + "." + i["fields"]["domain"]
                 for i in opnsense.hosts(site, "t", "p")}
    live = {n.fqdn for n in live_names(site)}
    assert "book.example.org" not in live | overrides
    assert Record("book", "A", (), dynamic="spoke1") in public_records(site).records
    assert {"spoke1.remote.example.org", "pages.example.org"} <= live & overrides
    copy.replace("hosts/spoke1.yml", "names:\n  - {name: book, public: true}\n", "")
    site = copy.load()
    assert next(n for n in live_names(site) if n.fqdn == "book.example.org").owner == "spoke1"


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
    ("services.yml", "      auth: none\n      rate_limit", "      rate_limit",
     "service wiki publication 0: missing auth"),
    ("services.yml", "auth: {oidc: {groups: [team]}}", "auth: none",
     "auth none needs a type that authenticates its own users or a listen restriction"),
    ("services.yml", "auth: {oidc: {groups: [team]}}", "auth: open",
     "auth is none, {oidc: {groups}}, {basic: {slot}} or {network: {segments, foreign}}"),
    ("services.yml", "      auth: none\n      rate_limit",
     "      auth: {oidc: {groups: [team]}}\n      rate_limit",
     "auth oidc needs a type that gates on its serving host"),
    ("services.yml", "groups: [team]}}", "groups: [crew]}}", "oidc group crew is no identity"),
    ("services.yml", "      via: proxy\n", "      via: files\n",
     "via files is no proxy service (a type with proxy: true)"),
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
    ("site.yml", "{type: public-dns, driver: rfc2136}", "{type: public-dns}",
     "provider dns-host: missing driver"),
    ("dns-records.yml", "type: CNAME", "type: ALIAS", "type 'ALIAS' is not one of"),
    ("storage.yml", "    mounts: [{host: acme1, path: /srv/certificates}]\n",
     "    mounts: [{host: acme1, path: /srv/store}]\n",
     "certificate of jump: delivered by share, but no dataset is mounted on acme1"),
    ("site.yml", "dns_hook: dns_nsupdate", "dns_hook: dns_hetzner", "name dns_hetznercloud"),
])
def test_edge_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_acme_needs_a_provider(copy):
    copy.replace("site.yml", '  certs: {type: acme, directory: "https://acme.example.net/'
                 'directory", dns: dns-host, dns_hook: dns_nsupdate,\n'
                 '          wildcard: [office], register_account_and_agree_to_terms: true}\n', "")
    fails(copy, "service proxy: tls acme, but site.yml has no acme provider")


def test_redirect_names_resolve_like_published_names(site):
    assert "old-wiki.example.org" in {n.fqdn for n in names(site, "jump")}
    assert Record("old-wiki", "A", ("198.51.100.194",)) in public_records(site).records


@pytest.mark.parametrize("redirects, problem", [
    ("{old-wiki: Wiki Home}", "redirect old-wiki: target 'Wiki Home' is not a name"),
    ("{Old_Wiki: wiki}", "redirect 'Old_Wiki' is not a name"),
])
def test_redirects_map_names_to_names(copy, redirects, problem):
    copy.replace("services.yml", "params: {redirects: {old-wiki: wiki}}",
                 f"params: {{redirects: {redirects}}}")
    fails(copy, f"service proxy: {problem}")


def test_a_publication_at_a_path_under_the_proxys_own_name(copy):
    """cli-iface: the proxy serves its own name, so a publication at a `path` under it is
    admitted; without the path, or as an alias, the name is the host's and refused."""
    block = ("boards:\n  type: dashboards\n  provided_by: {host: store}\n  segments: [backend]\n"
             "  publish:\n    - names: [jump]\n      path: /boards\n      via: proxy\n"
             "      endpoint: http\n      auth: none\n")
    copy.append("services.yml", block)
    site = copy.load()
    pub = next(p for p in publications(site, "proxy") if p.service == "boards")
    assert pub.names == ("jump.example.org",) and pub.routes[0].path == "/boards"
    assert [n.owner for n in names(site, "jump") if n.fqdn == "jump.example.org"] == ["jump"]
    copy.replace("services.yml", "      path: /boards\n", "")
    fails(copy, "duplicate name jump.example.org: container jump on office (plain) and "
                "service boards publication jump")
    copy.replace("services.yml", "    - names: [jump]\n", "    - names: [boards]\n"
                 "      aliases: [jump]\n      path: /boards\n")
    fails(copy, "duplicate name jump.example.org")


# The IdP's plain ports reach the world only through a TLS front ----------------

@pytest.mark.parametrize("rel, old, new, problem", [
    ("services.yml", "{names: [id], via: proxy, endpoint: http, auth: none}",
     "{names: [id], via: self, auth: none}",
     "service login publication id: type idp serves plain HTTP; publish it through a proxy "
     "that terminates TLS"),
    ("services.yml", "{names: [id], via: proxy, endpoint: http, auth: none}",
     "{names: [id], via: proxy, endpoint: management, auth: none}",
     "service login publication id: endpoint management of type idp is never published"),
    ("policy.yml", "flows:\n",
     "flows:\n  public-login: {from: {foreign: partner}, to: {service: login}, action: allow}\n",
     "flow public-login: opens login (type idp) to partner: its plain HTTP, management; the "
     "way in from there is the proxy's: "),
])
def test_an_idp_without_its_tls_front_is_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_pushed_certificate_reaches_where_the_chat_server_reads_it(copy):
    from fundament_model.bindings import bind_acme_issuer, bind_cert_receive
    from fundament_model.people import grants_on

    copy.append("services.yml", "chat:\n  type: zulip\n  provided_by: {host: spoke1}\n"
                "  segments: [remote]\n  tls: acme\n"
                "  publish:\n    - {names: [chat], via: self, endpoint: https, auth: none, "
                "listen: remote}\n")
    copy.replace("people.yml", "wiki-account: true}", "wiki-account: true, chat: false}")
    copy.replace("people.yml", "wiki-account: false}", "wiki-account: false, chat: false}")
    copy.append("hosts/spoke1.yml", "params:\n  fundament.edge.zulip.zulip_admin_email: "
                "chat-admin@example.org\n"
                "  fundament.edge.zulip.zulip_enable_push_and_agree_to_terms: false\n")
    key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOdl2FUmF7jzWqd3GpD4c0hWk1Q4b3s0NMNgYlFvC3Lc issuer"
    (copy.root / "public" / "account" / "cert-push").mkdir(parents=True)
    (copy.root / "public" / "account" / "cert-push" / "ssh-key.pub").write_text(key + "\n")
    site = copy.load()
    bound = bind_cert_receive(site, "spoke1")
    assert (bound["cert_receive_mode"], bound["cert_receive_reload"]) == ("push",
                                                                          ["nginx.service"])
    assert "chat.example.org" in bound["cert_receive_names"]
    assert bound["cert_receive_places"] == [{"key": "/etc/ssl/private/zulip.key",
                                             "chain": "/etc/ssl/certs/zulip.combined-chain.crt"}]
    assert bound["cert_receive_key"] == key
    push = bind_acme_issuer(site, "acme1")["acme_issuer_push"]
    assert [(p["primary"], p["user"]) for p in push] == [("pages.example.org", "cert-push")]
    # The receiver's sudo grant follows the account onto the consumer, not the issuer.
    assert [g.name for g in grants_on(site, "spoke1") if g.name == "cert-install"]
    assert not [g.name for g in grants_on(site, "acme1") if g.name == "cert-install"]
    # No identity role renders grants on spoke1 (outside the realm): admin_keys writes the
    # drop-in there, and nowhere an identity role does.
    from fundament_model.bindings import bind_admin_keys

    assert "cert-install" in [g["name"] for g in bind_admin_keys(site, "spoke1")
                              ["admin_keys_grants"]]
    assert bind_admin_keys(site, "desk1")["admin_keys_grants"] == []  # a realm member
    assert bind_admin_keys(site, "dir1")["admin_keys_grants"] == []  # the directory server


def test_a_push_consumer_without_the_caller_key_is_a_finding(copy):
    copy.append("services.yml", "chat:\n  type: zulip\n  provided_by: {host: spoke1}\n"
                "  segments: [remote]\n  tls: acme\n"
                "  publish:\n    - {names: [chat], via: self, endpoint: https, auth: none, "
                "listen: remote}\n")
    copy.replace("people.yml", "wiki-account: true}", "wiki-account: true, chat: false}")
    copy.replace("people.yml", "wiki-account: false}", "wiki-account: false, chat: false}")
    copy.append("hosts/spoke1.yml", "params:\n  fundament.edge.zulip.zulip_admin_email: "
                "chat-admin@example.org\n"
                "  fundament.edge.zulip.zulip_enable_push_and_agree_to_terms: false\n")
    found = [f for f in copy.load().findings if "cert-push/ssh-key.pub is missing" in f]
    assert found and "fundament secret init account/cert-push/ssh-key" in found[0]


def test_the_chat_servers_volume_needs_no_device(copy):
    from fundament_model.bindings import bind_zulip

    copy.append("services.yml", "chat:\n  type: zulip\n  provided_by: {host: spoke1}\n"
                "  segments: [remote]\n  publish:\n    - {names: [chat], via: self, "
                "endpoint: https, auth: none, listen: remote}\n")
    copy.replace("people.yml", "wiki-account: true}", "wiki-account: true, chat: false}")
    copy.replace("people.yml", "wiki-account: false}", "wiki-account: false, chat: false}")
    bound = bind_zulip(copy.load(), "spoke1")
    assert (bound["zulip_data_device"], bound["zulip_data_size"]) == ("", 100)
    copy.replace("storage.yml", "size: 100,", "size: 100, device: /dev/sdb,")
    assert bind_zulip(copy.load(), "spoke1")["zulip_data_device"] == "/dev/sdb"


def test_a_proxy_on_the_site_ca_reads_what_the_receiver_writes(copy):
    from fundament_model.bindings import bind_cert_receive, bind_nginx_reverse_proxy

    copy.replace("services.yml", "  segments: [office]\n  tls: acme\n",
                 "  segments: [office]\n  tls: internal-ca\n")
    site = copy.load()
    places = bind_cert_receive(site, "jump")["cert_receive_places"]
    proxy = bind_nginx_reverse_proxy(site, "jump")
    key = f"{proxy['nginx_reverse_proxy_cert_dir']}/{proxy['nginx_reverse_proxy_cert_key_file']}"
    assert places == [{"key": key,
                       "chain": f"{proxy['nginx_reverse_proxy_cert_dir']}/fullchain.pem"}]


def test_the_idp_front_outside_the_realm_takes_a_pushed_certificate(copy):
    from fundament_model.bindings import bind_acme_issuer, bind_admin_keys, bind_cert_receive
    from fundament_model.people import realm_member

    copy.replace("services.yml", "  provided_by: {host: store}\n  segments: [backend]\n"
                 "  params:\n    realm: example\n",
                 "  provided_by: {host: spoke1}\n  segments: [remote]\n"
                 "  params:\n    realm: example\n")
    copy.replace("services.yml", "{names: [id], via: proxy,", "{names: [id], via: front,")
    copy.append("services.yml", "front:\n  type: reverse-proxy\n  provided_by: {host: spoke1}\n"
                "  segments: [remote]\n  tls: acme\n")
    site = copy.load()
    assert not realm_member(site, "spoke1")
    bound = bind_cert_receive(site, "spoke1")
    assert bound["cert_receive_mode"] == "push"
    assert "id.example.org" in bound["cert_receive_names"]
    assert {"key": "/etc/nginx/ssl/key.pem",
            "chain": "/etc/nginx/ssl/fullchain.pem"} in bound["cert_receive_places"]
    # The issuer pushes it at its converge: nothing by hand.
    assert bound["cert_receive_names"][0] in [
        p["primary"] for p in bind_acme_issuer(site, "acme1")["acme_issuer_push"]]
    assert "cert-install" in [g["name"] for g in bind_admin_keys(site, "spoke1")
                              ["admin_keys_grants"]]


def test_a_command_accounts_grant_is_never_a_directory_rule(copy):
    from fundament_model.bindings import bind_admin_keys, bind_freeipa_server

    site = copy.load()
    rules = bind_freeipa_server(site, "dir1")["freeipa_server_grants"]
    # IPA holds neither account: a rule naming one fails to bind. admin_keys writes them,
    # inside the realm too.
    assert not {"cert-install", "anchor-apply"} & set(rules) and "journal" in rules
    assert [g["name"] for g in bind_admin_keys(site, "anchor1")["admin_keys_grants"]] == [
        "anchor-apply", "journal"]


def test_an_anchor_without_the_caller_key_is_a_finding(copy):
    (copy.root / "public" / "account" / "anchor-sync" / "ssh-key.pub").unlink()
    found = [f for f in copy.load().findings if "anchor-sync/ssh-key.pub is missing" in f]
    assert found and "fundament secret init account/anchor-sync/ssh-key" in found[0]


# A publication on a port of its own: an admin console beside the IdP's public publication. ---

PUBLIC_ID = "    - {names: [id], via: proxy, endpoint: http, auth: none}\n"
CONSOLE = ("    - {names: [id-admin], via: proxy, endpoint: http, listen: office, port: 9443,\n"
           "       auth: {network: {segments: [remote]}}}\n")


def test_a_publication_with_listen_on_its_own_port_derives_that_pass_only_for_its_pool(copy):
    """The console is served on its own port at the proxy's listen address, the pool its
    network auth names gets the pass there and nothing else, and every address the site hands
    out carries the port; the public publication keeps the proxy's https port."""
    from fundament_cli.doc.links import Entries
    from fundament_cli.doc.places import web_rows
    from fundament_model.bindings import bind_keycloak, bind_nginx_reverse_proxy
    from fundament_model.policy_lock import lock_lines

    copy.replace("services.yml", PUBLIC_ID, PUBLIC_ID + CONSOLE)
    site = copy.load()
    servers = {s["server_name"]: s for s in
               bind_nginx_reverse_proxy(site, "jump")["nginx_reverse_proxy_vhosts"]}
    console, public = servers["id-admin.example.org"], servers["id.example.org"]
    assert (console["listen_ip"], console["listen_port"]) == ("192.0.2.67", 9443)
    assert not {"listen_ip", "listen_port"} & set(public)
    # The pass: the pool to the listen address on that port, at the router and on the proxy.
    passes = [line for line in lock_lines(site) if "implicit publication" in line]
    assert passes == [
        "host jump allow tcp/9443 from 198.51.100.128/26,2001:db8:0:40::/64 flow "
        "publication-login-id-admin-remote implicit publication",
        "router fw allow tcp/9443 in remote from 198.51.100.128/26 to 192.0.2.67/32 flow "
        "publication-login-id-admin-remote implicit publication",
        "router fw allow tcp/9443 in remote from 2001:db8:0:40::/64 to 2001:db8:0:20::a/128 "
        "flow publication-login-id-admin-remote implicit publication"]
    assert bind_keycloak(site, "store")["keycloak_hostname_admin"] == (
        "https://id-admin.example.org:9443")
    urls = {r["url"] for r in web_rows(site, Entries(site).at("where.md"))}
    assert {"https://id-admin.example.org:9443/", "https://id.example.org/"} <= urls


@pytest.mark.parametrize("console, problem", [
    (CONSOLE.replace("9443", "443"),
     "publication id-admin: port 443 is where proxy proxy's endpoint https listens on every "
     "address"),
    (CONSOLE + CONSOLE.replace("id-admin", "id-audit").replace("office", "uplink"),
     "service login publication id-audit: port 9443 of proxy proxy is service login "
     "publication id-admin's, on listen office; this one listens on uplink"),
    (CONSOLE.replace("listen: office, ", ""), "port 9443 needs listen"),
    (CONSOLE.replace("{network: {segments: [remote]}}", "none"), "port 9443 needs auth network"),
])
def test_a_port_of_a_proxy_serves_one_listen_set(copy, console, problem):
    copy.replace("services.yml", PUBLIC_ID, PUBLIC_ID + console)
    fails(copy, problem)


def _issuer_on_an_incus_host(copy) -> None:
    """The example site with acme1 a guest of the Incus host anchor1: every consumer is
    pushed to."""
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("virt.yml", "images:\n", "images:\n  debian-incus: {kind: incus-image, os: "
                 "debian-12, arch: amd64, source: 'images:debian/12', cloud_init: none}\n")
    copy.replace("storage.yml", "  tank/certs:\n    mounts: [{host: acme1, path: "
                 "/srv/certificates}]\n", "")
    data = copy.data("hosts/acme1.yml")
    data["placement"] = {"parent": "anchor1", "vmid": 204}
    data["classes"] = ["managed"]
    data["os"] = "debian-12"
    copy.write("hosts/acme1.yml", data)


def test_an_issuer_on_a_cloud_host_delivers_to_hosts_outside_its_node(copy, site):
    """The issuer is a guest of an Incus host: nothing there starts a container with `pct` or
    mounts a node's dataset, so it stays up with a timer of its own and every consumer, a guest
    of its own host included, is pushed to."""
    from fundament_model.bindings import bind_acme_issuer, issuer_guests
    from fundament_model.edge import delivery

    _issuer_on_an_incus_host(copy)
    # A guest beside the issuer, on the Incus host it shares.
    copy.write("hosts/ict1.yml", {
        "kind": "container", "os": "debian-12", "classes": ["managed"],
        "interfaces": [{"name": "net0", "type": "ethernet", "mac": "02:00:00:00:0a:09"}],
        "placement": {"parent": "anchor1", "vmid": 901}})
    copy.append("attachments/admin.yml", "43: {owner: ict1, interface: net0}\n")
    moved = copy.load()
    assert {c.host: c.delivery for c in certificates(moved)} == {"jump": "push",
                                                                 "spoke1": "push"}
    assert delivery(moved, "ict1", None) == "push"
    bound = bind_acme_issuer(moved, "acme1")
    assert bound["acme_issuer_standalone"] is True
    assert {p["primary"] for p in bound["acme_issuer_push"]} == {"wiki.example.org"}
    assert issuer_guests(moved, "anchor1") == []
    # A Proxmox node keeps its timer, the power off and the share for the guests beside it.
    assert bind_acme_issuer(site, "acme1")["acme_issuer_standalone"] is False
    assert issuer_guests(site, "hv1") == ["acme1"]
    assert delivery(site, "jump", None) == "share"


def test_an_issuer_leaves_out_planned_consumers_and_serves_the_rest(copy):
    from fundament_model.bindings import bind_acme_issuer

    _issuer_on_an_incus_host(copy)

    def served(bound):
        return ({c["primary"] for c in bound["acme_issuer_certificates"]},
                {p["primary"] for p in bound["acme_issuer_push"]},
                [(c["host"], c["why"]) for c in bound["acme_issuer_left_out"]])

    everyone = {"wiki.example.org", "pages.example.org"}
    certified, pushed, left_out = served(bind_acme_issuer(copy.load(), "acme1"))
    assert (certified, left_out) == (everyone, []) and "wiki.example.org" in pushed
    before = (copy.root / "hosts" / "spoke1.yml").read_text()
    for word in ("planned", "parked"):
        (copy.root / "hosts" / "spoke1.yml").write_text(f"{before.rstrip()}\n{word}: true\n")
        assert served(bind_acme_issuer(copy.load(), "acme1")) == (
            {"wiki.example.org"}, pushed - {"pages.example.org"}, [("spoke1", word)])
    # The host is installed and loses the word: the next run issues and pushes again.
    (copy.root / "hosts" / "spoke1.yml").write_text(before)
    assert served(bind_acme_issuer(copy.load(), "acme1")) == (everyone, pushed, [])



def test_acme_account_is_not_registered_without_the_sites_agreement(copy, preflight_refusals):
    """The client registers at the CA on its first issue, so the run must stop at the pre-flight,
    phase 0's first action, before any task of the issuer's host."""
    issuer = copy.data("hosts/acme1.yml")  # the fixture's issuer converges no role of its own
    issuer.update(classes=["managed"], os="debian-12")
    copy.write("hosts/acme1.yml", issuer)
    stated = copy.load()
    assert bind_issuer(stated)["acme_issuer_register_account_and_agree_to_terms"] is True
    assert not [r for r in preflight_refusals(stated, copy.root, "acme1")
                if "register_account_and_agree_to_terms" in r]

    copy.replace("site.yml", ", register_account_and_agree_to_terms: true}", "}")
    site = copy.load()  # not set is a finding: the site loads and its other hosts converge
    line = next(f for f in site.findings if "register_account_and_agree_to_terms" in f)
    assert "https://acme.example.net/directory" in line and "meta.termsOfService" in line
    stopped = [r for r in preflight_refusals(site, copy.root, "acme1")
               if "register_account_and_agree_to_terms" in r]
    assert stopped and line in stopped[0]
    assert not [r for r in preflight_refusals(site, copy.root, "jump")
                if "register_account_and_agree_to_terms" in r]

    copy.replace("site.yml", 'dns_hook: dns_nsupdate,\n          wildcard: [office]}',
                 "dns_hook: dns_nsupdate,\n          wildcard: [office], "
                 "register_account_and_agree_to_terms: false}")
    fails(copy, "register_account_and_agree_to_terms is true or left out")


def bind_issuer(site):
    from fundament_model.bindings import bind_acme_issuer

    return bind_acme_issuer(site, "acme1")

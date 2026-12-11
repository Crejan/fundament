"""The policy modes: site.yml `policy` per kind of implicit (derived) flow, policy.yml
`implicit_off`, and what a declared flow does beside an implicit one."""

from __future__ import annotations

import ipaddress
import re

import pytest

from fundament_model import ModelError, all_flows, flows_between_segments, flows_to
from fundament_model.derived import DEFAULT_MODES, KINDS, implicit_flows, proposed, rendered_flows
from fundament_model.entities import Ref
from fundament_model.relations import proposal
from fundament_model.sources import ref_sources


def _rules(site) -> list:
    return [r for h in sorted(site.hosts) for r in flows_to(site, h)] + flows_between_segments(
        site)


def _policy(findings) -> list[str]:
    return [f for f in findings if f.startswith(("policy", "policy.yml"))]


def test_the_default_mode_changes_nothing(site, copy):
    copy.append("site.yml", "policy: {kinds: {scrape: auto, listener: auto}}\n")
    explicit = copy.load()
    assert _rules(explicit) == _rules(site)
    assert explicit.findings == site.findings and not _policy(site.findings)


def test_a_manual_kind_renders_no_rule_of_its_kind_and_reports_it(site, copy):
    copy.append("site.yml", "policy: {kinds: {scrape: manual}}\n")
    manual = copy.load()
    assert any(r.origin == "scrape" for r in _rules(site))
    assert not any(r.origin == "scrape" for r in _rules(manual))
    assert [f.name for f in all_flows(manual)] == [f.name for f in all_flows(site)]
    assert _policy(manual.findings) == ["policy: kind scrape is manual, 3 relations have no flow"]


def test_manual_keeps_dhcp_and_egress(copy):
    copy.append("site.yml", "policy: {mode: manual}\n")
    manual = copy.load()
    assert {f.origin for f in rendered_flows(manual) if f.origin} == {"dhcp", "egress"}


@pytest.mark.parametrize("setting, problem", [
    ("{kinds: {dhcp: manual}}", "policy kinds dhcp: dhcp is always auto: its broadcast rules"),
    ("{kinds: {egress: check}}", "policy kinds egress: egress is always auto"),
    ("{kinds: {nfs: check}}", "policy kinds nfs: no such kind; the kinds are dhcp, pxe, "
     "dns, ntp, gateway-echo, scrape, command-account, proxy, idp-federation, oidc, dns-zone, "
     "ca, share, jump, syslog, directory, license, forward, forward-internet, publication, "
     "listener, cluster, pve-management, egress"),
    ("{mode: off}", "policy: mode False is not a non-empty string"),
])
def test_a_kind_or_mode_the_product_does_not_offer_is_refused(copy, setting, problem):
    copy.append("site.yml", f"policy: {setting}\n")
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_check_kind_names_the_row_that_admits_each_relation(copy):
    copy.append("site.yml", "policy: {kinds: {proxy: check}}\n")
    found = _policy(copy.load().findings)
    assert found == [
        "policy: kind proxy is check, implicit proxy-proxy-handbook is not applied; the row "
        "that admits it: explicit-proxy-proxy-handbook: {from: {host: jump}, to: {service: "
        'handbook}, action: allow, description: "The proxy proxy reaches handbook."}',
        "policy: kind proxy is check, implicit proxy-proxy-login is not applied; the row "
        "that admits it: explicit-proxy-proxy-login: {from: {host: jump}, to: {service: "
        'login, endpoints: [http]}, action: allow, description: "The proxy proxy reaches '
        'login."}']
    copy.append("policy.yml", "  " + found[0].split("admits it: ")[1] + "\n")
    site = copy.load()
    assert _policy(site.findings) == found[1:]
    assert "explicit-proxy-proxy-handbook" in {r.flow for r in _rules(site)}


def test_implicit_off_drops_exactly_one_flow_and_an_unknown_name_is_a_finding(site, copy):
    copy.replace("policy.yml", "implicit_off: [share-homes]",
                 "implicit_off: [share-homes, scrape-store-node-metrics, scrape-nowhere]")
    off = copy.load()
    assert {f.name for f in rendered_flows(site)} - {f.name for f in rendered_flows(off)} == {
        "scrape-store-node-metrics"}
    assert len(rendered_flows(off)) == len(rendered_flows(site)) - 1
    assert _policy(off.findings) == [
        "policy.yml implicit_off: scrape-nowhere names no implicit flow; nothing is off"]


def test_a_declared_twin_loads_with_a_finding_and_renders_once(copy):
    # a group alias of the segment says the same as egress-guest.
    copy.append("policy.yml", "  guests-out: {from: visitors, to: internet, action: allow}\n")
    site = copy.load()
    assert _policy(site.findings) == [
        "policy: flow guests-out equals implicit egress-guest (egress); delete guests-out; "
        "that changes nothing admitted"]
    names = [f.name for f in rendered_flows(site)]
    assert "guests-out" in names and "egress-guest" not in names


def test_a_declared_flow_within_an_implicit_one_renders_beside_it(copy):
    copy.append("policy.yml", "  desk-out: {from: {host: desk1}, to: internet, action: allow}\n")
    site = copy.load()
    assert _policy(site.findings) == [
        "policy: flow desk-out lies within implicit egress-office (egress); delete desk-out; "
        "that changes nothing admitted"]
    assert {"desk-out", "egress-office"} <= {f.name for f in rendered_flows(site)}


def test_a_twin_finding_says_what_deleting_the_row_changes(copy_two):
    """A hand row from two segments lies within the licence forward from any, and stands in
    for the seat's licence flow too. Deleting it, the seat's flow renders itself, one host
    instead of the segments: the appliance's filter still passes the forward's `any`, its
    tunnel source NAT narrows. The site is re-derived without the row to say so."""
    copy_two.replace("policy.yml", "  roamers: {segments: [roam]}\n",
                     "  roamers: {segments: [roam]}\n  desks: {segments: [office, backend]}\n")
    copy_two.replace("policy.yml", "  clients-metrics: {from: clients, to: {service: "
                                   "spoke-metrics}, action: allow}\n", "")
    copy_two.append("policy.yml", "  lab-licence: {from: desks, to: {service: cloud-license}, "
                                  "action: allow}\n")
    assert _policy(copy_two.load().findings) == [
        "policy: flow lab-licence lies within implicit forward-cloud-license-any "
        "(forward-internet); keep lab-licence: deleting it narrows the tunnel source NAT of "
        "appliance fw, as implicit license-cloud-license-jump (license) renders in its place"]


def test_twin_deletion_effect_names_a_lost_node_tunnel_destination(copy):
    """A hand row from the node segment to a service its hub forwards from `any`: the row lies
    within the forward's implicit flow, and every host and appliance rule admits the same
    without it (the hub keeps the source, `any` holds the node pool). But a node tunnel takes
    the flows whose source names its segment, and `any` names none: deleting the row takes the
    service's address out of the booked nodes' routes, so the finding keeps the row."""
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514, from: {segment: office}",
                 "via: anchor1, segment: admin, port: 16514, from: any")
    copy.append("policy.yml", "  nodes-logs: {from: {segment: nodes}, to: {service: logs, "
                              "endpoints: [plain]}, action: allow}\n")
    assert [f for f in _policy(copy.load().findings) if "flow nodes-logs " in f] == [
        "policy: flow nodes-logs lies within implicit forward-logs-any (forward-internet); "
        "keep nodes-logs: deleting it takes 192.0.2.66/32 out of the node tunnel of estate lab"]


def test_a_deny_that_blocks_all_of_an_implicit_flow_is_a_finding_until_acknowledged(copy):
    copy.append("policy.yml", "  no-node-scrape: {from: {host: store}, to: {service: "
                              "node-metrics}, action: deny}\n")
    assert _policy(copy.load().findings) == [
        "policy: flow no-node-scrape blocks all of implicit scrape-store-node-metrics "
        "(scrape); list scrape-store-node-metrics in implicit_off if meant"]
    copy.replace("policy.yml", "implicit_off: [share-homes]",
                 "implicit_off: [share-homes, scrape-store-node-metrics]")
    assert not _policy(copy.load().findings)


def test_the_finding_and_the_proposed_row_are_one_text(copy):
    """The check finding and policy.proposed.yml render from `relations.proposal`; a row
    that admits more than its flow says so in both."""
    copy.append("site.yml", "policy: {kinds: {scrape: check}}\n")
    site = copy.load()
    rows = {row.flow.name: row for row in proposed(site)}
    found = {f.split()[6]: f for f in _policy(site.findings) if "kind scrape is check" in f}
    assert rows.keys() == found.keys() and len(rows) == 3
    for name, row in rows.items():
        assert f"the row that admits it: {row.text}" in found[name]
        assert bool(row.wider) == ("wider than it" in found[name])


def test_a_host_address_on_a_segment_is_that_one_address(site, copy):
    """{host, segment}: one host's addresses on one segment, where {host} is all of them."""
    whole = {s.network for s in ref_sources(site, Ref("host", "store"))}
    one = {s.network for s in ref_sources(site, Ref("address", "store/office"))}
    assert one and one < whole
    copy.append("policy.yml", "  store-out: {from: {host: store, segment: office}, "
                              "to: internet, action: allow}\n")
    flow = next(f for f in copy.load().flows if f.name == "store-out")
    assert flow.source == Ref("address", "store/office")
    copy.replace("policy.yml", "{host: store, segment: office}", "{host: store, segment: guest}")
    with pytest.raises(ModelError, match="flow store-out from: store has no address on guest"):
        copy.load()
    # The same word in a WireGuard peer's allowed, refused the same way.
    copy.replace("policy.yml", "{host: store, segment: guest}", "{host: store, segment: office}")
    for entry, problem in (("{host: nobody, segment: office}", "no such host nobody"),
                           ("{host: store, segment: guest}", "store has no address on guest")):
        copy.replace("hosts/fw.yml", "{host: spoke1, allowed: [remote",
                     f"{{host: spoke1, allowed: [remote, {entry}")
        with pytest.raises(ModelError, match=f"peer spoke1 allowed: {problem}"):
            copy.load()
        copy.replace("hosts/fw.yml", f"allowed: [remote, {entry}", "allowed: [remote")


def test_a_service_target_narrows_to_some_hosts_endpoints_and_segments(copy):
    """`to: {service, hosts, endpoints, segments}` admits exactly that part of the service,
    as a derived flow's narrowing does; a name outside the service is refused."""
    copy.append("policy.yml", "  desk-scrape: {from: {host: desk1}, to: {service: node-metrics, "
                              "hosts: [hv1, store], endpoints: [metrics], segments: [office]}, "
                              "action: allow}\n")
    narrowed = copy.load()
    rules = {h: [r for r in flows_to(narrowed, h) if r.flow == "desk-scrape"]
             for h in narrowed.hosts}
    assert {h for h, found in rules.items() if found} == {"hv1", "store"}
    office = narrowed.segments["office"]
    assert all(any(ipaddress.ip_network(d).subnet_of(p) for p in (office.prefix, office.prefix6)
                   if p is not None and p.version == r.family)
               for found in rules.values() for r in found for d in r.destinations)
    copy.replace("policy.yml", "hosts: [hv1, store]", "hosts: [hv1, fw]")
    with pytest.raises(ModelError, match="flow desk-scrape to: node-metrics is not provided "
                                         "on fw"):
        copy.load()


def test_no_proposed_row_admits_more_than_its_implicit_flow(site, second):
    """Every implicit flow has a row that states it exactly, but those that hold one host's
    address on a segment on given ports, which no row can name: the gateway echo, a cluster's
    traffic between its members, Proxmox's own ports on a node."""
    for s in (site, second):
        rows = {f.name: proposal(s, f) for f in all_flows(s) if f.origin}
        unstated = {f.origin for f in all_flows(s) if f.origin and rows[f.name] is None}
        assert unstated == {"gateway-echo", "pve-management"} | (
            {"cluster"} if s.virt.clusters else set())
        assert [n for n, row in rows.items() if row is not None and row.wider] == []


def test_every_kind_defaults_to_auto_and_a_site_mode_beats_a_kind_default(copy, monkeypatch):
    """The default table: every kind auto, the internet-facing ones too. `policy mode` set
    by the site applies over it."""
    assert DEFAULT_MODES == {kind: "auto" for kind in KINDS}
    monkeypatch.setitem(DEFAULT_MODES, "proxy", "check")
    assert "proxy" not in {f.origin for f in rendered_flows(copy.load())}
    copy.append("site.yml", "policy: {mode: auto}\n")
    assert "proxy" in {f.origin for f in rendered_flows(copy.load())}


def test_a_class_source_is_every_address_of_its_hosts(site, copy):
    """W3, `from: {class: <name>}`: the hosts with the class, implied ones followed; an
    unknown class is refused; the Aerleon export names it `class-<name>`."""
    from fundament_model.aerleon import aerleon_export
    from fundament_model.query import hosts_with_class

    members = hosts_with_class(site, "directory-client")
    whole = {s.network for h in members for s in ref_sources(site, Ref("host", h))}
    assert members and {s.network for s in ref_sources(
        site, Ref("class", "directory-client"))} == whole
    copy.append("policy.yml", "  members-out: {from: {class: directory-client}, to: internet, "
                              "action: allow}\n")
    assert "class-directory-client" in aerleon_export(copy.load()).definitions["networks"]
    copy.replace("policy.yml", "{class: directory-client}", "{class: nowhere}")
    with pytest.raises(ModelError, match="flow members-out from: no such class nowhere"):
        copy.load()


def test_a_consumer_relation_admits_its_clients_class_on_the_endpoints_it_uses(site, second):
    """syslog, directory and license: the clients by their class (or the seat's host), the
    sink on its transport's endpoint, the directory on its type's client endpoints."""
    flows = {f.origin: f for s in (second, site) for f in all_flows(s)
             if f.origin in ("syslog", "directory", "license")}
    assert (flows["syslog"].source, flows["syslog"].endpoints) == (
        Ref("class", "managed"), ("plain",))
    assert (flows["directory"].source, flows["directory"].endpoints) == (
        Ref("class", "directory-client"),
        ("kerberos-tcp", "kerberos-udp", "kpasswd-tcp", "ldaps", "https"))
    assert (flows["license"].source, flows["license"].target) == (
        Ref("host", "jump"), Ref("service", "cloud-license"))


def test_an_internet_relation_is_applied_unless_the_site_sets_its_kind_apart(copy):
    """publication, listener and a forward from beyond the site are auto like every kind; a
    forward through the appliance and a public self-publication render on the host alone. A
    site that sets one kind to check gets a finding with the row and nothing rendered."""
    copy.replace("services.yml", "{names: [pages], via: self, auth: none, listen: remote}",
                 "{names: [pages], via: self, auth: {oidc: {groups: [team]}}}")
    copy.append("hosts/spoke1.yml", "names:\n  - {name: pages, public: true}\n")
    site = copy.load()
    states = {i.flow.name: (i.mode, i.state, i.flow.at) for i in implicit_flows(site)
              if i.flow.origin in ("forward-internet", "publication", "listener")}
    assert states == {
        "forward-proxy-any": ("auto", "applied", ("host",)),
        "forward-pages-partner": ("auto", "applied", ("host",)),
        "publication-pages": ("auto", "applied", ("host",)),
        "listener-wg-listen": ("auto", "applied", ("router", "host"))}
    assert not _policy(site.findings)
    assert not [r for r in flows_between_segments(site) if r.flow == "publication-pages"]
    copy.append("site.yml", "policy: {kinds: {publication: check}}\n")
    checked = copy.load()
    assert "publication-pages" not in {f.name for f in rendered_flows(checked)}
    assert _policy(checked.findings) == [
        "policy: kind publication is check, implicit publication-pages is not applied; the "
        "row that admits it: explicit-publication-pages: {from: any, to: {service: pages}, "
        'action: allow, at: [host], description: "pages is public under pages."}']


def test_a_forward_admits_its_source_at_the_provider(copy):
    """A forward limited to a segment is auto: without a covering row its source is admitted
    on the provider's forwarded endpoint, and the forward finding goes."""
    copy.replace("policy.yml", "  office-logs:\n    from: {segment: office}\n",
                 "  office-logs:\n    from: {host: desk1}\n")
    site = copy.load()
    assert "forward-logs-office" in {f.name for f in rendered_flows(site)}
    assert not [f for f in site.findings if "the forward publishes a port" in f]


def test_a_wireguard_listener_without_its_service_is_a_finding(copy):
    copy.replace("services.yml", "wg-listen:\n  type: wireguard\n  provided_by: {host: fw}\n"
                                 "  segments: [uplink]\n", "")
    assert [f for f in copy.load().findings if "listens on" in f] == [
        "host fw: interface wg0 listens on udp 51820 and no service of type wireguard runs "
        "on fw; no listener flow states it until one does"]

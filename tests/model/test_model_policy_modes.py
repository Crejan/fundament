"""The policy modes: site.yml `policy` per kind of implicit (derived) flow, policy.yml
`implicit_off`, and what a declared flow does beside an implicit one."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, all_flows, flows_between_segments, flows_to
from fundament_model.derived import rendered_flows


def _rules(site) -> list:
    return [r for h in sorted(site.hosts) for r in flows_to(site, h)] + flows_between_segments(
        site)


def _policy(findings) -> list[str]:
    return [f for f in findings if f.startswith(("policy", "policy.yml"))]


def test_the_default_mode_changes_nothing(site, copy):
    copy.append("site.yml", "policy: {mode: auto, kinds: {scrape: auto}}\n")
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
    ("{kinds: {share: check}}", "policy kinds share: no such kind; the kinds are dhcp, pxe, "
     "dns, ntp, gateway-echo, scrape, command-account, proxy, idp-federation, oidc, dns-zone, "
     "ca, egress"),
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
        "handbook}, action: allow}",
        "policy: kind proxy is check, implicit proxy-proxy-login is not applied; the row "
        "that admits it: explicit-proxy-proxy-login: {from: {host: jump}, to: {service: "
        "login}, action: allow}"]
    copy.append("policy.yml", "  " + found[0].split("admits it: ")[1] + "\n")
    site = copy.load()
    assert _policy(site.findings) == found[1:]
    assert "explicit-proxy-proxy-handbook" in {r.flow for r in _rules(site)}


def test_implicit_off_drops_exactly_one_flow_and_an_unknown_name_is_a_finding(site, copy):
    copy.append("policy.yml", "implicit_off: [scrape-store-node-metrics, scrape-nowhere]\n")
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
        "policy: flow guests-out equals implicit egress-guest (egress); delete guests-out"]
    names = [f.name for f in rendered_flows(site)]
    assert "guests-out" in names and "egress-guest" not in names


def test_a_declared_flow_within_an_implicit_one_renders_beside_it(copy):
    copy.append("policy.yml", "  desk-out: {from: {host: desk1}, to: internet, action: allow}\n")
    site = copy.load()
    assert _policy(site.findings) == [
        "policy: flow desk-out lies within implicit egress-office (egress); delete desk-out"]
    assert {"desk-out", "egress-office"} <= {f.name for f in rendered_flows(site)}


def test_a_deny_that_blocks_all_of_an_implicit_flow_is_a_finding_until_acknowledged(copy):
    copy.append("policy.yml", "  no-node-scrape: {from: {host: store}, to: {service: "
                              "node-metrics}, action: deny}\n")
    assert _policy(copy.load().findings) == [
        "policy: flow no-node-scrape blocks all of implicit scrape-store-node-metrics "
        "(scrape); list scrape-store-node-metrics in implicit_off if meant"]
    copy.append("policy.yml", "implicit_off: [scrape-store-node-metrics]\n")
    assert not _policy(copy.load().findings)

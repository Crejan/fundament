"""dns-zone: what the zone's host and the resolvers render from the model - NSD's config, the
Unbound drop-in, the appliance's forwards - and the zone's flow and token scope."""

from __future__ import annotations

from pathlib import Path

import pytest

from fundament_model import host_slots, load_site
from fundament_model.bindings import bind_dns_zone, bind_unbound_stub_zones
from fundament_model.derived import all_flows
from fundament_model.opnsense import items

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections" / "ansible_collections" / "fundament" / "network" / "roles"


def _render(path: Path, **variables) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    return Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template(path.read_text()))


def _defaults(role: str) -> dict:
    import yaml

    return yaml.safe_load((ROLES / role / "defaults" / "main.yml").read_text())


def test_nsd_answers_on_the_zones_address_only(second):
    bound = bind_dns_zone(second, "hv2")
    text = _render(ROLES / "dns_zone" / "templates" / "nsd.conf.j2",
                   **{**_defaults("dns_zone"), **bound})
    assert [line.strip() for line in text.splitlines() if "ip-address" in line] == [
        "ip-address: 198.51.100.12"]
    assert 'name: "nodes.example.net"' in text and 'name: "devices.example.net"' in text


def test_each_zone_has_settings_for_its_adapter(second):
    import json

    bound = bind_dns_zone(second, "hv2")
    assert bound["dns_zone_token"].ref == "site/provider/nimbus/lookup/token"
    assert "site/provider/nimbus/lookup/token" in host_slots(second, "hv2")
    assert "site/provider/nimbus/lookup/token" not in host_slots(second, "hv1")
    rendered = {z["service"]: json.loads(_render(
        ROLES / "dns_zone" / "templates" / "settings.json.j2", **{**_defaults("dns_zone"), **bound},
        item=z)) for z in bound["dns_zone_zones"]}
    assert rendered["cloud-names"]["source"] == {
        "api_base": "", "token_file": "/etc/fundament/dns-zone/cloud-names.token"}
    assert rendered["lab-names"]["source"]["records"][0] == {
        "name": "probe-a", "type": "A", "value": "192.0.2.70"}
    assert rendered["lab-names"]["zone_file"] == "/var/lib/nsd/fundament/devices.example.net.zone"


def test_a_linux_resolver_stubs_each_zone(second):
    text = _render(ROLES / "unbound_stub_zones" / "templates" / "zones.conf.j2",
                   **bind_unbound_stub_zones(second, "hv1"))
    assert 'domain-insecure: "nodes.example.net"' in text
    assert 'local-zone: "nodes.example.net." transparent' in text
    # Only the static zone answers private addresses.
    assert 'private-domain: "devices.example.net"' in text
    assert 'private-domain: "nodes.example.net"' not in text
    assert 'stub-zone:\n  name: "devices.example.net"\n  stub-addr: 198.51.100.12' in text
    assert bind_unbound_stub_zones(second, "hv2")["unbound_stub_zones_zones"] == []


def test_the_resolver_reaches_the_zone_host(second):
    flows = {f.name: f for f in all_flows(second)}
    flow = flows["dns-zone-cloud-names-hv1"]
    assert flow.hosts == ("hv2",) and flow.endpoints == ("dns-udp", "dns-tcp")


@pytest.fixture
def appliance_resolver(tmp_path):
    import shutil

    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example-two",
                    tmp_path / "example-two")
    services = tmp_path / "example-two" / "services.yml"
    text = services.read_text()
    old = "resolver:\n  type: dns\n  provided_by: {host: hv1}"
    assert old in text
    services.write_text(text.replace(old, "resolver:\n  type: dns\n  provided_by: {host: fw}"))
    return load_site(tmp_path / "example-two")


def test_the_appliance_forwards_each_zone(appliance_resolver):
    out = items(appliance_resolver, "fw", "[t]", "", ["unbound_forward"])["unbound_forward"]
    assert [i["fields"] | {"description": ""} for i in out] == [
        {"enabled": "1", "type": "forward", "domain": zone, "server": "198.51.100.12",
         "port": "53", "verify": "", "forward_tcp_upstream": "0", "forward_first": "0",
         "description": ""}
        for zone in ("nodes.example.net", "devices.example.net")]
    assert "dns-zone-cloud-names-fw" in {f.name for f in all_flows(appliance_resolver)}


def test_the_appliances_own_zone_query_is_one_outbound_rule(appliance_resolver):
    from fundament_model.opnsense import rules_and_aliases

    rules, _ = rules_and_aliases(appliance_resolver, "fw", "[t]", "")
    mine = [r["fields"] for r in rules
            if r["description"].startswith("[t] dns-zone-cloud-names-fw ")]
    assert mine and {r["direction"] for r in mine} == {"out"}
    assert len(mine) == len({(r["ipprotocol"], r["protocol"]) for r in mine})

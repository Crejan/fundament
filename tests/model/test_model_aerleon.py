"""The Aerleon export of the fixture site against the expected YAML beside it."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, aerleon_export
from fundament_model.aerleon import render

EXPECTED = Path(__file__).resolve().parent / "fixtures" / "aerleon"


def expected(rel: str):
    return yaml.safe_load((EXPECTED / rel).read_text())


def test_definitions(site):
    assert aerleon_export(site).definitions == expected("def/example.yaml")


def test_policies(site):
    policies = aerleon_export(site).policies
    names = sorted(p.stem for p in (EXPECTED / "pol").glob("*.yaml"))
    assert sorted(policies) == names
    for name in names:
        assert policies[name] == expected(f"pol/{name}.yaml"), name


def test_render_writes_what_aclgen_reads(site):
    files = render(aerleon_export(site), site)
    assert sorted(files) == ["def/example.yaml", "pol/forward-fw.yaml", "pol/host-desk1.yaml",
                             "pol/host-fw.yaml", "pol/host-hv1.yaml", "pol/host-jump.yaml",
                             "pol/host-store.yaml"]
    assert yaml.safe_load(files["pol/forward-fw.yaml"]) == expected("pol/forward-fw.yaml")


def test_targets_fill_family_and_filter_name(site):
    targets = {"input": {"packetfilter": "{name} in {family}"}}
    jump = aerleon_export(site, targets).policies["host-jump"]
    assert [f["header"]["targets"] for f in jump["filters"]] == [
        {"packetfilter": "host-jump-4 in inet"}, {"packetfilter": "host-jump-6 in inet6"}]


def test_a_port_range_stays_a_range(copy):
    copy.append("services.yml", "relay:\n  type: media-relay\n  provided_by: {host: store}\n"
                "  segments: [office]\n")
    services = aerleon_export(copy.load()).definitions["services"]
    assert services["relay-udp"] == [{"port": 3478, "protocol": "udp"},
                                     {"port": "49152-49407", "protocol": "udp"}]


def test_reject_is_refused_for_nftables_and_kept_for_pf(copy):
    copy.replace("policy.yml", "action: deny", "action: reject")
    site = copy.load()
    with pytest.raises(ModelError, match="flow visitors-not-admin: reject has no rendering "
                                         "on nftables"):
        aerleon_export(site)
    pf = {"input": {"packetfilter": "{name} in {family}"},
          "forward": {"packetfilter": "{name} in {family}"}}
    term = aerleon_export(site, pf).policies["forward-fw"]["filters"][0]["terms"][0]
    assert (term["name"], term["action"]) == ("visitors-not-admin-guest", "reject")

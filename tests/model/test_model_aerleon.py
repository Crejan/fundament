"""The Aerleon export of the fixture site against the expected YAML beside it."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, aerleon_export
from fundament_model.aerleon import render

EXPECTED = Path(__file__).resolve().parent / "fixtures" / "aerleon"
# The export of revision 2, frozen: revision 3 adds entities and flows, and every
# term, network and service set revision 2 wrote must come out unchanged.
REVISION_2 = Path(__file__).resolve().parent / "fixtures" / "aerleon-rev2"
# Sets whose members revision 3 changed on purpose, with the reason.
CHANGED_SETS: dict[str, str] = {
    "host-hv1": "the hypervisor holds an office address to bridge its guests there (R3.6)",
    "service-node-metrics": "the hypervisor's office address and the new managed hosts",
}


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


def test_revision_2_output_is_kept_where_no_flow_changed(site):
    export = aerleon_export(site)
    old = yaml.safe_load((REVISION_2 / "def/example.yaml").read_text())
    for table in ("networks", "services"):
        for name, value in old[table].items():
            if name not in CHANGED_SETS:
                assert export.definitions[table][name] == value, name
    for path in sorted((REVISION_2 / "pol").glob("*.yaml")):
        before = yaml.safe_load(path.read_text())
        after = export.policies[path.stem]
        assert after["filename"] == before["filename"]
        for was, now in zip(before["filters"], after["filters"], strict=True):
            assert now["header"] == was["header"]
            kept = {t["name"] for t in was["terms"]}
            assert [t for t in now["terms"] if t["name"] in kept] == was["terms"], path.stem


def test_render_writes_what_aclgen_reads(site):
    files = render(aerleon_export(site), site)
    assert sorted(files) == sorted(str(p.relative_to(EXPECTED))
                                   for p in EXPECTED.rglob("*.yaml"))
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

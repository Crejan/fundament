"""Discovery: one liveness filter for both lease readings, lease data never unchecked in a
shell script, Redfish wins over SSH, and the model's MACs are not new machines."""

import json

import pytest
from intake_fakes import NOW, FakeSource, lease

from fundament_intake import discover
from fundament_intake.leases import (
    Probe,
    Reservation,
    parse_kea_action,
    parse_lease_csv,
    probe_script,
)
from fundament_model import load_site

CSV = """address,hwaddr,client_id,valid_lifetime,expire,subnet_id,fqdn_fwd,fqdn_rev,hostname,state
192.0.2.50,02:00:00:00:0a:10,,3600,{live},1,0,0,box,0
192.0.2.51,,,3600,{live},1,0,0,declined,1
192.0.2.52,02:00:00:00:0a:20,,0,{live},1,0,0,released,0
192.0.2.53,02:00:00:00:0a:30,,3600,{old},1,0,0,expired,0
192.0.2.50,02:00:00:00:0a:10,,3600,{live},1,0,0,box-renewed,0
""".format(live=NOW + 100, old=NOW - 100)


def test_one_filter_for_both_readings():
    leases = parse_lease_csv(CSV, NOW)
    assert [(x.ip, x.hostname) for x in leases] == [("192.0.2.50", "box-renewed")]
    rows = [{"address": "192.0.2.51", "hwaddr": "", "expire": NOW + 9, "valid_lifetime": 1}]
    assert parse_kea_action(json.dumps({"rows": rows}), NOW) == []
    assert parse_kea_action("not json", NOW) == []


def test_probe_script_takes_addresses_only():
    assert "nc -z -w 1 192.0.2.50 22" in probe_script(["192.0.2.50"])
    with pytest.raises(ValueError):
        probe_script(["192.0.2.50; reboot"])


@pytest.mark.parametrize("probe, age, kind", [
    (Probe(True, True, True), 9999, "bmc"), (Probe(True, False, False), 30, "bmc?"),
    (Probe(True, False, False), 9999, "os"), (Probe(False, False, False), 30, "unknown")])
def test_classify(probe, age, kind):
    assert discover.classify(probe, age) == kind


def test_candidates_are_new_to_the_model(site_dir):
    site = load_site(site_dir)
    assert discover.searched_segments(site) == ("admin", "office")
    source = FakeSource(
        [lease("192.0.2.50", "02:00:00:00:0a:10"),            # new, in the admin pool
         lease("192.0.2.51", "02:00:00:00:01:02"),            # hv1's BMC, on another index
         lease("192.0.2.52", "02:00:00:00:03:01"),            # desk1's lan0, reserved on office
         lease("192.0.2.130", "02:00:00:00:0b:01")],          # the guest segment: not searched
        [Reservation("02:00:00:00:0a:99", "192.0.2.60", "hand-made")],
        {"192.0.2.50": Probe(True, True, True)})
    d = discover.discover(site, source, NOW, all_leases=True)
    assert [(c.ip, c.kind) for c in d.candidates] == [("192.0.2.50", "bmc")]
    assert [(m.ip, m.owner, m.reserved_ip) for m in d.misplaced] == [
        ("192.0.2.51", "hv1", "192.0.2.11"), ("192.0.2.52", "desk1", "192.0.2.84")]
    assert d.provider == "fw"

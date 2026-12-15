"""The Hetzner zone reconcile plan (plugins/filter/hetzner_dns.py): the IONOS
contract over record sets. Only what the remove list names is deleted, a single-valued type
replaces its set, a multi-valued type keeps its live siblings, a second run plans nothing."""
import pytest
from ansible.errors import AnsibleFilterError
from ansible_collections.fundament.cloud.plugins.filter.hetzner_dns import hetzner_dns_plan

ZONE = "example.org"
SEED = "verification=abc"


def live(record=ZONE, rtype="TXT", ttl=3600, value=(SEED,)):
    return {"record": record, "prefix": "" if record == ZONE else record[:-len(ZONE) - 1],
            "type": rtype, "ttl": ttl, "value": list(value)}


def test_an_unnamed_live_set_is_in_no_bucket_and_a_sibling_is_kept():
    spf = "v=spf1 include:_spf.example.net ~all"
    plan = hetzner_dns_plan([{"name": "@", "type": "TXT", "content": SEED}],
                            [live(value=(spf,)), live("old." + ZONE, "A", value=("203.0.113.9",))],
                            ZONE)
    assert plan["to_remove"] == [] and plan["unchanged"] == []
    assert plan["to_set"] == [{"record": ZONE, "type": "TXT", "ttl": 3600, "value": [spf, SEED]}]


def test_a_second_run_plans_nothing_and_quotes_are_no_difference():
    plan = hetzner_dns_plan([{"name": "@", "type": "TXT", "content": SEED}],
                            [live(value=(f'"{SEED}"',))], ZONE)
    assert plan["to_set"] == [] and len(plan["unchanged"]) == 1


def test_a_single_valued_type_replaces_its_set_and_warns_on_several():
    plan = hetzner_dns_plan([{"name": "www", "type": "A", "content": "203.0.113.10"}],
                            [live("www." + ZONE, "A", value=("203.0.113.9", "203.0.113.8"))],
                            ZONE)
    assert plan["to_set"] == [{"record": "www." + ZONE, "type": "A", "ttl": 3600,
                               "value": ["203.0.113.10"]}]
    assert plan["warnings"] == ["www.example.org A: 2 live values, single-value mode replaces "
                                "the set"]


def test_a_ttl_change_sets_the_set_and_a_priority_joins_the_value():
    plan = hetzner_dns_plan([{"name": "@", "type": "MX", "content": "mail.example.net.",
                              "prio": 10, "ttl": 600}],
                            [live(rtype="MX", value=("10 mail.example.net.",))], ZONE)
    assert plan["to_set"] == [{"record": ZONE, "type": "MX", "ttl": 600,
                               "value": ["10 mail.example.net."]}]


def test_only_the_remove_list_deletes_and_a_declared_set_cannot_be_removed():
    plan = hetzner_dns_plan([], [live("legacy." + ZONE, "A", value=("203.0.113.9",))], ZONE,
                            remove=[{"name": "legacy", "type": "A"}, {"name": "gone", "type": "A"}])
    assert plan["to_remove"] == [{"record": "legacy." + ZONE, "type": "A"}]
    with pytest.raises(AnsibleFilterError, match="declared and removed"):
        hetzner_dns_plan([{"name": "legacy", "type": "A", "content": "203.0.113.9"}], [], ZONE,
                         remove=[{"name": "legacy", "type": "A"}])


def test_a_second_single_value_is_refused():
    with pytest.raises(AnsibleFilterError, match="declared twice"):
        hetzner_dns_plan([{"name": "www", "type": "A", "content": "203.0.113.9"},
                          {"name": "www", "type": "A", "content": "203.0.113.10"}], [], ZONE)


def test_a_withdrawn_value_goes_and_its_stated_sibling_stays():
    spf = "v=spf1 include:_spf.example.com ~all"
    held = [live(value=(SEED, spf, "added by hand")),
            live(rtype="MX", value=("10 mx.example.com.", "10 mail.example.net.")),
            live("sub." + ZONE, "NS", value=("ns.example.com.",)),
            live("keep." + ZONE, "NS", value=("ns.example.com.", "ns.example.net."))]
    records = [{"name": "@", "type": "TXT", "content": SEED},
               {"name": "@", "type": "MX", "content": "mail.example.net.", "prio": 10}]
    remove = [{"name": "@", "type": "TXT", "values": [spf]},
              {"name": "@", "type": "MX", "values": ["mx.example.com"]},
              {"name": "sub", "type": "NS", "values": ["ns.example.com"]},
              {"name": "keep", "type": "NS", "values": ["ns.example.com"]}]
    plan = hetzner_dns_plan(records, held, ZONE, remove=remove)
    assert {(s["record"], s["type"]): s["value"] for s in plan["to_set"]} == {
        (ZONE, "TXT"): [SEED, "added by hand"], (ZONE, "MX"): ["10 mail.example.net."],
        ("keep." + ZONE, "NS"): ["ns.example.net."]}
    assert plan["to_remove"] == [{"record": "sub." + ZONE, "type": "NS"}]  # left empty
    after = [live(s["record"], s["type"], value=s["value"]) for s in plan["to_set"]]
    again = hetzner_dns_plan(records, after, ZONE, remove=remove)
    assert again["to_set"] == [] and again["to_remove"] == []
    with pytest.raises(AnsibleFilterError, match="declared and removed"):
        hetzner_dns_plan(records, [], ZONE,
                         remove=[{"name": "@", "type": "MX", "values": ["mail.example.net"]}])


def test_an_srv_priority_stated_apart_joins_the_value():
    plan = hetzner_dns_plan([{"name": "_sip._tcp", "type": "SRV",
                              "content": "5 5060 sip.example.org.", "prio": 10}], [], ZONE)
    assert plan["to_set"][0]["value"] == ["10 5 5060 sip.example.org."]


def test_a_zone_reconcile_names_what_it_would_change():
    held = [live("www." + ZONE, "A", ttl=300, value=("192.0.2.10",)),
            live(rtype="MX", value=("5 mx.example.net.",)),
            live("old." + ZONE, "A", value=("203.0.113.9",))]
    records = [{"name": "www", "type": "A", "content": "192.0.2.10"},
               {"name": "@", "type": "MX", "content": "mx.example.net.", "prio": 10},
               {"name": "new", "type": "A", "content": "192.0.2.20"}]
    plan = hetzner_dns_plan(records, held, ZONE, remove=[{"name": "old", "type": "A"}])
    assert plan["report"] == [
        "update www.example.org A: ttl 300 -> 3600",
        "update example.org MX: value + 10 mx.example.net.",  # the live sibling stays
        "add new.example.org A ttl 3600: 192.0.2.20",
        "delete old.example.org A: 203.0.113.9",
    ]

"""The traps of the OPNsense converge, moved from the role's source, and the derivation."""

from __future__ import annotations

import re
from collections import Counter

import pytest
from ansible.errors import AnsibleFilterError
from ansible_collections.fundament.network.plugins.filter import opnsense as f

from fundament_model import opnsense as model
from fundament_model.bindings import bind_opnsense_captive_portal
from fundament_model.policy import flows_between_segments

UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def test_a_derived_uuid_is_one_the_upsert_accepts():
    assert UUID4.fullmatch(model.opnsense_uuid("any seed"))
    assert model.opnsense_uuid("a") == model.opnsense_uuid("a") != model.opnsense_uuid("b")


def test_a_select_map_flattens_to_what_is_selected():
    assert f.flatten({"a": {"selected": 1}, "b": {"selected": 0}, "c": {"selected": "1"}}) == "a,c"


def test_order_and_separator_of_a_multi_value_are_not_drift():
    current = {"interface": {"opt2": {"selected": 1}, "lan": {"selected": 1}},
               "content": "10.0.0.0/8,192.0.2.0/24"}
    assert f.opnsense_diff({"interface": "lan,opt2", "content": "10.0.0.0/8\n192.0.2.0/24"},
                           current) == {}
    assert f.opnsense_diff({"content": "10.0.0.0/8"}, current) != {}


def test_the_plan_creates_updates_and_never_deletes():
    items = [{"uuid": "new", "fields": {"a": "1"}}, {"uuid": "old", "fields": {"a": "1"}},
             {"uuid": "same", "fields": {"a": "1"}}]
    plan = f.opnsense_plan(items, {"old": {"a": "2"}, "same": {"a": "1"}, "gone": {"a": "1"}})
    assert ([e["uuid"] for e in plan["to_create"]], [e["uuid"] for e in plan["to_update"]],
            [e["uuid"] for e in plan["unchanged"]]) == (["new"], ["old"], ["same"])


def test_http_200_with_result_failed_is_a_failure_naming_fields_not_values():
    result = {"status": 200, "item": {"uuid": "u", "description": "d"}, "url": "https://x",
              "user": "KEY", "password": "SECRET",
              "json": {"result": "failed", "validations": {"rule.source_net": "bad 10.0.0.1"}}}
    report = f.opnsense_failures([result], [200], "saved")
    assert report[0]["rejected_fields"] == ["rule.source_net"]
    text = str(report)
    assert "SECRET" not in text and "KEY" not in text and "10.0.0.1" not in text


def test_a_patch_never_creates():
    with pytest.raises(ValueError, match="never creates"):
        f.opnsense_patch_plan([{"uuid": "u", "fields": {"a.b": "1"}}],
                              [{"status": 200, "json": {}}], "subnet4")


def test_a_patch_writes_only_its_fields_nested():
    plan = f.opnsense_patch_plan(
        [{"uuid": "u", "description": "d", "fields": {"a.b": "1", "c": "2"}}],
        [{"status": 200, "json": {"subnet4": {"a": {"b": "0"}, "c": "2", "other": "x"}}}],
        "subnet4")
    assert plan["to_patch"][0]["body"] == {"subnet4": {"a": {"b": "1"}, "c": "2"}}
    assert list(plan["to_patch"][0]["changes"]) == ["a.b"]


def test_the_takeover_deletes_what_stands_in_the_way_before_it_writes():
    row = {"uuid": "mine", "description": "d",
           "fields": {"hw_address": "aa", "ip_address": "1.1.1.1"}}
    items = {"reservation": [row]}
    found = f.opnsense_foreign(items, {"reservation": [
        {"uuid": "hand", "hw_address": "AA", "ip_address": "2.2.2.2", "hostname": "h"},
        {"uuid": "other", "hw_address": "bb", "ip_address": "3.3.3.3", "hostname": "o"},
        {"uuid": "mine", "hw_address": "aa", "ip_address": "1.1.1.1", "hostname": "m"}]})
    assert [e["uuid"] for e in found["takeover"]] == ["hand"]
    assert [e["uuid"] for e in found["foreign"]] == ["other"]
    assert [(s["op"], s["uuid"]) for s in f.opnsense_takeover_steps(items, found)] == [
        ("del", "hand"), ("set", "mine")]


def test_a_reservation_follows_the_hand_made_subnet_of_its_prefix():
    items = {"reservation": [{"uuid": "r", "fields": {"subnet": "derived"}}]}
    found = [{"uuid": "hand", "subnet": "192.0.2.0/26"}]
    out = f.opnsense_resolve_subnets(items, {"derived": "192.0.2.0/26"}, found)
    assert out["reservation"][0]["fields"]["subnet"] == "hand"
    with pytest.raises(AnsibleFilterError, match="192.0.2.0/26"):
        f.opnsense_resolve_subnets(items, {"derived": "192.0.2.0/26"}, [])


def test_a_template_zip_is_the_same_upload_each_time():
    assert f.zip_b64("<html>", "index.html") == f.zip_b64("<html>", "index.html")


def test_every_item_of_the_fixture_has_its_own_uuid_and_a_description(site):
    items = model.items(site, "fw", "[t]", "", ["alias", "rule", "host", "subnet4", "reservation"])
    for rows in items.values():
        assert rows
        assert not [u for u, n in Counter(r["uuid"] for r in rows).items() if n > 1]
        assert all(r["fields"]["description"] for r in rows)


def test_the_rules_keep_the_policy_order(site):
    rules, _ = model.rules_and_aliases(site, "fw", "[t]", "")
    assert [int(r["fields"]["sequence"]) for r in rules] == list(range(1, len(rules) + 1))
    assert len(rules) <= len(flows_between_segments(site, own="fw"))
    assert {r["fields"]["action"] for r in rules} <= {"pass", "block", "reject"}


def test_hand_made_subnets_take_patches_and_owned_ones_do_not(site):
    assert model.patches(site, "fw", ["subnet4", "reservation"]) == {}
    patched = model.patches(site, "fw", ["host", "reservation"])["subnet4"]
    assert {"next_server", "option_data.boot_file_name", "match-client-id"} == set(
        patched[0]["fields"])


def test_a_portal_is_bound_from_its_segment(site):
    portals = bind_opnsense_captive_portal(site, "fw")["opnsense_captive_portal_portals"]
    assert portals["welcome"]["client_id"] == "portal-guest"

"""The IONOS zone reconcile plan (plugins/filter/ionos_dns.py).

The contract these pin down: only what the remove list names is deleted, a single-valued type is
updated in place, a multi-valued type is added beside its siblings, and a second
run of an already-correct set plans nothing.
"""
import pytest
from ansible.errors import AnsibleFilterError
from ansible_collections.fundament.cloud.plugins.filter.ionos_dns import ionos_dns_plan

ZONE = "example.org"
SEED = "anthropic-domain-verification-cya3ct=hpFX2gON0X3ob2zFLGDd30zbo"


def live(**kw):
    r = {"id": "r1", "name": ZONE, "type": "TXT", "content": SEED,
         "ttl": 3600, "prio": 0, "disabled": False}
    r.update(kw)
    return r


# --- the no-delete contract ---------------------------------------------------

def test_unnamed_live_records_are_in_no_bucket():
    others = [live(id="spf", content="v=spf1 include:_spf.example.com ~all"),
              live(id="mx", type="MX", content="mx00.ionos.de", prio=10),
              live(id="legacy", name="old." + ZONE, type="A", content="203.0.113.9")]
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}],
                          others, ZONE)
    assert [c["content"] for c in plan["to_add"]] == [SEED]
    assert plan["to_change"] == [] and plan["unchanged"] == []
    assert set(plan) == {"to_add", "to_change", "unchanged", "warnings", "to_remove"}


def test_no_bucket_is_named_after_a_dict_method():
    # Jinja resolves plan.<name> to the dict attribute first, so a bucket called
    # `update` would make the role's loop iterate a bound method, silently.
    plan = ionos_dns_plan([], [], ZONE)
    assert not [k for k in plan if hasattr({}, k)]


def test_the_seed_txt_is_added_beside_an_existing_apex_txt():
    spf = live(id="spf", content="v=spf1 -all")
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}], [spf], ZONE)
    assert len(plan["to_add"]) == 1
    assert plan["to_add"][0] == {"name": ZONE, "type": "TXT", "content": SEED,
                                 "ttl": 3600, "prio": 0, "disabled": False}
    assert plan["to_change"] == []


# --- idempotence --------------------------------------------------------------

def test_second_run_plans_nothing():
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}], [live()], ZONE)
    assert plan["to_add"] == [] and plan["to_change"] == []
    assert len(plan["unchanged"]) == 1


def test_ttl_only_difference_updates_rather_than_duplicates():
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED, "ttl": 300}],
                          [live()], ZONE)
    assert plan["to_add"] == []
    assert [(u["id"], u["body"]["ttl"]) for u in plan["to_change"]] == [("r1", 300)]


def test_a_disabled_live_record_is_re_enabled():
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}],
                          [live(disabled=True)], ZONE)
    assert plan["to_change"][0]["body"]["disabled"] is False


# --- per-type semantics -------------------------------------------------------

def test_single_valued_a_record_is_updated_in_place():
    a = {"id": "a1", "name": "vpn." + ZONE, "type": "A",
         "content": "203.0.113.1", "ttl": 3600, "prio": 0, "disabled": False}
    plan = ionos_dns_plan([{"name": "vpn", "type": "A", "content": "203.0.113.2"}], [a], ZONE)
    assert plan["to_add"] == []
    assert plan["to_change"][0]["id"] == "a1"
    assert plan["to_change"][0]["body"]["content"] == "203.0.113.2"


def test_mode_override_makes_a_txt_single_valued():
    old = live(id="t1", name="_probe." + ZONE, content="old")
    entry = {"name": "_probe", "type": "TXT", "content": "new", "mode": "single"}
    plan = ionos_dns_plan([entry], [old], ZONE)
    assert plan["to_add"] == []
    assert plan["to_change"][0]["id"] == "t1"


def test_mode_override_makes_an_a_record_multi_valued():
    a = {"id": "a1", "name": ZONE, "type": "A", "content": "203.0.113.1",
         "ttl": 3600, "prio": 0, "disabled": False}
    entry = {"name": "@", "type": "A", "content": "203.0.113.2", "mode": "multi"}
    plan = ionos_dns_plan([entry], [a], ZONE)
    assert plan["to_change"] == []
    assert plan["to_add"][0]["content"] == "203.0.113.2"


def test_several_live_records_under_a_single_valued_declaration_warn():
    twins = [{"id": "a1", "name": ZONE, "type": "A", "content": "203.0.113.1",
              "ttl": 3600, "prio": 0, "disabled": False},
             {"id": "a2", "name": ZONE, "type": "A", "content": "203.0.113.2",
              "ttl": 3600, "prio": 0, "disabled": False}]
    plan = ionos_dns_plan([{"name": "@", "type": "A", "content": "203.0.113.1"}], twins, ZONE)
    assert len(plan["warnings"]) == 1
    assert "2 live records" in plan["warnings"][0]


def test_mx_priority_change_is_an_update_not_an_add():
    mx = live(id="mx1", type="MX", content="mx00.ionos.de", prio=10)
    plan = ionos_dns_plan([{"name": "@", "type": "MX", "content": "mx00.ionos.de", "prio": 20}],
                          [mx], ZONE)
    assert plan["to_add"] == []
    assert plan["to_change"][0]["body"]["prio"] == 20


# --- name and content normalisation -------------------------------------------

@pytest.mark.parametrize("name", ["@", "", ZONE, ZONE + ".", "  @  "])
def test_apex_spellings_all_resolve_to_the_zone(name):
    plan = ionos_dns_plan([{"name": name, "type": "TXT", "content": SEED}], [], ZONE)
    assert plan["to_add"][0]["name"] == ZONE


@pytest.mark.parametrize("name,expected", [
    ("vpn", "vpn." + ZONE),
    ("vpn." + ZONE, "vpn." + ZONE),
    ("a.b." + ZONE + ".", "a.b." + ZONE),
])
def test_relative_and_absolute_names_agree(name, expected):
    plan = ionos_dns_plan([{"name": name, "type": "A", "content": "203.0.113.1"}], [], ZONE)
    assert plan["to_add"][0]["name"] == expected


def test_a_quoted_live_txt_matches_a_bare_declaration():
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}],
                          [live(content=f'"{SEED}"')], ZONE)
    assert plan["to_add"] == [] and plan["to_change"] == []


def test_txt_is_submitted_exactly_as_authored():
    plan = ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED}], [], ZONE)
    assert plan["to_add"][0]["content"] == SEED


def test_cname_trailing_dot_and_case_are_not_a_difference():
    c = {"id": "c1", "name": "site.gateway." + ZONE, "type": "CNAME",
         "content": "VPN." + ZONE + ".", "ttl": 3600, "prio": 0, "disabled": False}
    plan = ionos_dns_plan([{"name": "site.gateway", "type": "CNAME", "content": "vpn." + ZONE}],
                          [c], ZONE)
    assert plan["to_change"] == [] and plan["to_add"] == []


# --- authoring errors ---------------------------------------------------------

@pytest.mark.parametrize("entry", [
    {"type": "TXT", "content": SEED},
    {"name": "@", "content": SEED},
    {"name": "@", "type": "TXT"},
    "not-a-mapping",
])
def test_incomplete_entries_are_rejected(entry):
    with pytest.raises(AnsibleFilterError):
        ionos_dns_plan([entry], [], ZONE)


def test_an_unknown_mode_is_rejected():
    with pytest.raises(AnsibleFilterError):
        ionos_dns_plan([{"name": "@", "type": "TXT", "content": SEED, "mode": "merge"}], [], ZONE)


def test_the_same_single_valued_name_declared_twice_is_rejected():
    entries = [{"name": "vpn", "type": "A", "content": "203.0.113.1"},
               {"name": "vpn." + ZONE, "type": "A", "content": "203.0.113.2"}]
    with pytest.raises(AnsibleFilterError):
        ionos_dns_plan(entries, [], ZONE)


def test_two_txt_values_at_one_name_are_both_planned():
    entries = [{"name": "@", "type": "TXT", "content": SEED},
               {"name": "@", "type": "TXT", "content": "v=spf1 -all"}]
    plan = ionos_dns_plan(entries, [], ZONE)
    assert len(plan["to_add"]) == 2


def test_only_the_remove_list_deletes():
    live = [{"id": "a1", "name": "old." + ZONE, "type": "A", "content": "192.0.2.1"},
            {"id": "a2", "name": "keep." + ZONE, "type": "A", "content": "192.0.2.2"}]
    plan = ionos_dns_plan([], live, ZONE, remove=[{"name": "old", "type": "A"}])
    assert plan["to_remove"] == ["a1"]

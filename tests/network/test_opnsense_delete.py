"""The properties of the appliance converge's delete pass, on the one pure function that decides
it. The guest has no appliance: what only a box shows (that a delete answers `deleted`, that an
alias in use is refused, that `apply` takes) is the operator's first run, not a test here."""

from __future__ import annotations

from ansible_collections.fundament.network.plugins.filter import opnsense_delete as d

TAG = "[fundament]"
WAY_IN = {"addresses": ["192.0.2.1"], "ports": [22, 443]}


def rule(uuid, label, **fields):
    row = {"uuid": uuid, "description": label, "action": "pass", "direction": "in",
           "protocol": "TCP", "destination_net": "any", "destination_port": "8080"}
    return {**row, **fields}


def alias(uuid, name, label, content="192.0.2.0/24"):
    return {"uuid": uuid, "name": name, "description": label, "content": content}


def plan(rules=(), aliases=(), derived=(), tag=TAG, prefix="", owner="", named=(), other=None):
    found = {"rule": list(rules), "alias": list(aliases), **(other or {})}
    items = {"rule": [{"uuid": u} for u in derived], "alias": []}
    return d.opnsense_delete_plan(found, items, tag, prefix, WAY_IN, list(named), owner)


def uuids(entries):
    return [e["uuid"] for e in entries]


def test_a_marked_stale_rule_is_in_the_delete_set_and_a_derived_one_is_not():
    result = plan([rule("old", f"{TAG} flow a"), rule("now", f"{TAG} flow b")], derived=["now"])
    assert uuids(result["delete"]) == ["old"]


def test_a_converge_never_deletes_an_unmarked_item():
    result = plan([rule("hand", "a rule from the GUI"), rule("near", "[fundament-other] x"),
                   rule("none", "")],
                  [alias("a1", "hand_net", "made by hand")])
    assert result["delete"] == []
    assert uuids(result["unmarked"]) == ["hand", "near", "none", "a1"]


def test_a_converge_never_deletes_an_automatic_or_a_legacy_rule():
    result = plan([rule("auto", f"{TAG} x", is_automatic=True),
                   rule("old", f"{TAG} y", legacy=True)])
    assert result["delete"] == [] and uuids(result["kept"]) == ["old"]
    assert result["automatic"] == 1


def test_an_alias_a_remaining_rule_names_is_kept_and_a_free_one_is_deleted():
    aliases = [alias("a1", "used_net", f"{TAG} used"), alias("a2", "free_net", f"{TAG} free"),
               alias("a3", "inner", f"{TAG} inner"), alias("a4", "outer", f"{TAG} outer",
                                                           "inner")]
    hand = rule("hand", "by hand", source_net="used_net")
    result = plan([hand], aliases)
    assert uuids(result["delete"]) == ["a2", "a4", "a3"]
    assert uuids(result["kept"]) == ["a1"]
    # An unmarked alias that names a stale one keeps it as well.
    keeper = alias("a5", "keeper", "by hand", "free_net")
    assert "a2" not in uuids(plan([hand], aliases + [keeper])["delete"])


def test_a_stale_rule_that_names_an_alias_goes_with_it():
    result = plan([rule("old", f"{TAG} x", source_net="used_net")],
                  [alias("a1", "used_net", f"{TAG} used")])
    assert uuids(result["delete"]) == ["old", "a1"]


def test_a_converge_never_deletes_its_own_way_in():
    way = [rule("ssh", f"{TAG} to box", destination_net="(self)", destination_port="22"),
           rule("gui", f"{TAG} to box net", destination_net="own_net", destination_port="443"),
           rule("range", f"{TAG} range", destination_net="192.0.2.0/24",
                destination_port="400-500"),
           rule("any", f"{TAG} any port", destination_net="(self)", destination_port="")]
    elsewhere = [rule("web", f"{TAG} web", destination_net="(self)", destination_port="8080"),
                 rule("wan", f"{TAG} internet", destination_net="any", destination_port=""),
                 rule("udp", f"{TAG} udp", protocol="UDP", destination_net="(self)",
                      destination_port="22"),
                 rule("out", f"{TAG} out", direction="out", destination_net="(self)",
                      destination_port="22"),
                 rule("block", f"{TAG} block", action="block", destination_net="(self)",
                      destination_port="22")]
    aliases = [alias("n1", "own_net", "by hand", "192.0.2.1/32")]
    result = plan(way + elsewhere, aliases)
    assert sorted(uuids(result["refused"])) == sorted(["ssh", "gui", "range", "any"])
    assert sorted(uuids(result["delete"])) == sorted(["web", "wan", "udp", "out", "block"])
    named = plan(way, aliases, named=["ssh"])
    assert uuids(named["delete"]) == ["ssh"] and "ssh" not in uuids(named["refused"])


def test_a_run_narrowed_to_one_owner_deletes_nothing():
    result = plan([rule("old", f"{TAG} x")], owner="a-host")
    assert result["delete"] == [] and result["pass_refused"]


def test_a_seed_prefix_under_the_default_tag_deletes_nothing_but_a_tag_of_its_own_may():
    stale = [rule("old", f"{TAG} x")]
    refused = plan(stale, prefix="b-")
    assert refused["delete"] == [] and "tag of the site's own" in refused["pass_refused"]
    own = plan([rule("old", "[site-b] x")], prefix="b-", tag="[site-b]")
    assert uuids(own["delete"]) == ["old"]


def test_the_digest_changes_with_the_set_and_a_write_run_follows_only_the_one_it_was_given():
    first = plan([rule("old", f"{TAG} x")])
    second = plan([rule("old", f"{TAG} x"), rule("older", f"{TAG} y")])
    assert first["digest"] != second["digest"]
    assert d.opnsense_delete_steps(first, "") == []
    assert d.opnsense_delete_refusal(second, first["digest"])
    assert d.opnsense_delete_steps(second, first["digest"]) == []
    steps = d.opnsense_delete_steps(second, second["digest"])
    assert [s["uuid"] for s in steps] == ["old", "older"] and {s["op"] for s in steps} == {"del"}

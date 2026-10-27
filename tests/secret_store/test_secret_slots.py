"""Slots: the collect-all parser, the gate rules and derived refs."""

from fundament_secrets import Slot, parse_slot, slot_ref


def parse(data):
    problems: list[str] = []
    return parse_slot(data, "where", problems), problems


def test_a_stop_slot():
    slot, problems = parse({"key": "bmc-login", "kind": "record", "gate": "stop"})
    assert problems == []
    assert slot == Slot("bmc-login", "record", "stop", True)


def test_every_problem_is_collected():
    slot, problems = parse({"key": "Bad Key", "kind": "yaml", "gate": "soon",
                            "required": "yes", "extra": 1})
    assert slot is None
    assert len(problems) == 5
    assert all(p.startswith("where: ") for p in problems)


def test_missing_keys_and_not_a_mapping():
    assert parse([])[0] is None
    slot, problems = parse({})
    assert slot is None and len(problems) == 3


def test_generate_needs_a_generator_and_mint_forbids_one():
    _, problems = parse({"key": "k", "kind": "text", "gate": "generate"})
    assert any("names its generator" in p for p in problems)
    _, problems = parse({"key": "k", "kind": "blob", "gate": "mint", "generator": "x"})
    assert any("no generator" in p for p in problems)


def test_replace_is_a_boolean_of_a_mint_slot():
    slot, problems = parse({"key": "k", "kind": "blob", "gate": "mint", "replace": True})
    assert problems == [] and slot.replace is True
    assert parse({"key": "k", "kind": "blob", "gate": "mint"})[0].replace is False
    _, problems = parse({"key": "k", "kind": "blob", "gate": "stop", "replace": True})
    assert problems == ["where: replace applies to a mint slot only (a play writes nothing "
                        "else)"]
    _, problems = parse({"key": "k", "kind": "blob", "gate": "mint", "replace": "yes"})
    assert problems == ["where: replace 'yes' is not a boolean"]


def test_derived_refs():
    slot = Slot("tls/key", "blob", "stop", True)
    assert slot_ref("host", "h1", slot) == "host/h1/tls/key"
    assert slot_ref("site", None, slot) == "site/tls/key"

"""Decision 53, ruling 8: `put --replace` of a pinned slot (the automation key) is refused
before the prompt, naming the rotation procedure; every host trusts the stored public half,
so a swap in one step locks the runner out. A create and an rm stay open."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from secret_fakes import SLOTS, build_store, derived

from fundament_secrets import cli
from fundament_secrets.errors import SlotPinned
from fundament_secrets.generators import openssh_ed25519
from fundament_secrets.slots import parse_slot

REF = "site/automation-key"
SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"


def _key(seed: int) -> bytes:
    return openssh_ed25519(bytes([seed]) * 32, "auto")[0]


@pytest.fixture
def store(tmp_path):
    return build_store(tmp_path / "site", slots=(*SLOTS, derived(
        REF, "blob", "generate", generator="ssh-key", pinned=True)))


def test_the_store_refuses_a_replace_of_a_pinned_slot_and_keeps_both_halves(store):
    store.put(REF, _key(1))
    half, before = store.public_path(REF).read_text(), store.get(REF)
    with pytest.raises(SlotPinned) as err:
        store.put(REF, _key(2), replace=True)
    message = str(err.value)
    assert "fundament secret rm site/automation-key" in message
    # The commands it names parse as written.
    for command in message.split("`")[1::2]:
        words = command.split()
        assert words[:2] == ["fundament", "secret"], command
        cli.parser().parse_args(words[2:])
    assert "/etc/ssh/admin_keys/root" in str(err.value)
    assert store.get(REF) == before and store.public_path(REF).read_text() == half


def test_rm_then_put_stays_open(store):
    store.put(REF, _key(1))
    first = store.get(REF)
    store.delete(REF)
    store.put(REF, _key(2))
    assert store.get(REF) != first and store.exists(REF)


def test_the_cli_refuses_before_asking_for_the_ref(store, tmp_path, monkeypatch, capsys):
    store.put(REF, _key(1))
    before = store.get(REF)
    src = tmp_path / "k"
    src.write_bytes(_key(2))
    monkeypatch.setattr(cli, "open_store", lambda site: store)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no terminal: a prompt would fail
    code = cli.main(["put", REF, "--from-file", str(src), "--replace"])
    err = capsys.readouterr().err
    assert code == 2 and "pinned, --replace refused" in err and "typed back" not in err
    assert store.get(REF) == before


def test_an_unpinned_slot_still_replaces(store):
    store.put("host/h1/ssh-host-key", _key(1))
    assert store.put("host/h1/ssh-host-key", _key(2), replace=True) is True


@pytest.mark.parametrize("value, ok", [(True, True), (False, True), ("yes", False)])
def test_pinned_is_a_boolean(value, ok):
    problems: list[str] = []
    slot = parse_slot({"key": "k", "kind": "blob", "gate": "stop", "pinned": value}, "w",
                      problems)
    assert (slot is not None and slot.pinned is value) if ok else problems


def test_the_catalogue_pins_the_automation_key():
    from fundament_model import load_site
    from fundament_model.secret_slots import derive

    slots, _, _ = derive(load_site(SITES / "example"))
    assert {d.ref: d.slot.pinned for d in slots}[REF] is True
    assert not any(d.slot.pinned for d in slots if d.ref != REF)

"""identity.onboard on a directory site: what the step takes from the model, what a second run
leaves alone, and where the first password may go. None of this is evidence that FreeIPA
behaves as expected; that is the hand check."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model import host_slots, load_site
from fundament_model.bindings import bind_directory_person
from fundament_model.people import person_profile

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "collections" / "ansible_collections" / "fundament" / "identity"
TASKS = IDENTITY / "roles" / "directory_person" / "tasks" / "main.yml"
SITE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
OMIT = "__omit__"
WRITES = ("freeipa.ansible_freeipa.ipauser", "freeipa.ansible_freeipa.ipagroup")


@pytest.fixture(scope="module")
def site():
    return load_site(SITE)


def _tasks() -> list[dict]:
    from ansible.parsing.dataloader import DataLoader

    return DataLoader().load_from_file(str(TASKS), trusted_as_template=True)


def _render(value, **variables):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    return Templar(loader=DataLoader(), variables={"omit": OMIT, **variables}).template(
        trust_as_template(value) if isinstance(value, str) else value)


def test_directory_person_table_holds_enabled_persons_with_their_profile_groups(site):
    bound = bind_directory_person(site, "dir1")
    persons = bound["directory_person_persons"]
    assert set(persons) == {p.login for p in site.persons.values() if p.enabled}
    alice = site.persons["alice"]
    assert persons["alice"] == {
        "first": alice.given, "last": alice.family, "gecos": alice.gecos,
        "mail": alice.mail or f"alice@{site.info.base_domain}", "uid": alice.uid or 0,
        "keys": list(alice.keys), "groups": list(person_profile(site, "alice").groups),
        "password_ref": "person/alice/initial-password"}
    # Refs only: the admin password is a lazy lookup, no value of the store is in the table.
    assert type(bound["directory_person_admin_password"]).__name__ == "Lookup"


def test_a_second_run_sets_no_password_uid_expiry_or_membership(site):
    tasks = _tasks()
    names = [next((m for m in WRITES if m in t), "") for t in tasks]
    asserts = [i for i, t in enumerate(tasks) if "ansible.builtin.assert" in t]
    writes = [i for i, m in enumerate(names) if m]
    assert writes and max(asserts) < min(writes), "every refusal comes before the first write"

    row = bind_directory_person(site, "dir1")["directory_person_persons"]["alice"]
    row = {**row, "uid": 4242}
    existing = {"directory_person_exists": True, "directory_person_row": row,
                "directory_person_held": [], "directory_person_seed_groups": False,
                "ansible_check_mode": False}
    create, expiry, groups = (t for t, m in zip(tasks, names, strict=True) if m)
    # An existing entry: the store is never read (the lookup would fail here), no uid.
    assert _render(create[WRITES[0]]["password"], **existing) == OMIT
    assert _render(create[WRITES[0]]["uid"], **existing) == OMIT
    assert _render(f"{{{{ {expiry['when']} }}}}", **existing) is False
    assert _render(groups["loop"], **existing) == []
    # The creating run pins the uid and seeds every profile group.
    fresh = {**existing, "directory_person_exists": False}
    assert _render(create[WRITES[0]]["uid"], **fresh) == 4242
    assert _render(groups["loop"], **fresh) == row["groups"]


def test_the_first_password_reaches_no_host_but_the_directory_server(site):
    ref = "person/alice/initial-password"
    assert {h for h in site.hosts if ref in host_slots(site, h)} == {"dir1"}
    plays = yaml.safe_load((IDENTITY / "playbooks" / "onboard.yml").read_text())
    carriers = [p["hosts"] for p in plays if "fundament.identity.directory_person" in str(p)]
    assert carriers == ["type_identity"]

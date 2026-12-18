"""identity.offboard under the real ansible-playbook, and what only its files can state.

The run: a hosted site, a person it has no row for. The hosted directory fails (no store opens,
no provider is asked), the dashboards' host fails (nothing listens, no secret is read). The
second is still ended, and the run fails naming both. The broker's holder runs against a
stand-in of its `page`. What a real directory, IdP or broker does is the hand check of
doc/operate/offboard-person.md.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from stand_in import stand_in

from fundament_model import leaver, load_site

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "collections/ansible_collections/fundament/identity"
PLAYBOOK = IDENTITY / "playbooks/offboard.yml"
LEAVER = IDENTITY / "playbooks/tasks/leaver"
SITES = ROOT / "tests/model/fixtures/sites"
SITE = SITES / "example-hosted"
PAGE = "/usr/local/bin/page"
# The broker's verbs as its source says them, one behaviour per person asked: `quill` is
# blocked; `stranger` is in neither its site file nor a delegation; `unsaved` is blocked in
# memory by a broker that cannot write its register; for `late` no broker answers any more.
# `idle` (in its site file) and `delegator` (a delegation alone) are known and never blocked.
BROKER_FILES = {
    "/etc/page/site.json": {"v": 1, "persons": [{"name": n} for n in
                                                ("quill", "idle", "unsaved", "late")]},
    "/var/lib/page/register.json": {"v": 1, "delegations": [{"person": "delegator"}]},
    # systemd's copy of the unit's key, written at each start: later than the site file.
    "/run/credentials/page.service/tls.key": {},
}
BROKER = """#!/bin/sh
here=${0%/*}
if [ "$2" = late ] || [ -e "$here/down" ]; then
    touch "$here/down"
    echo "page $1: no broker answers" >&2
    exit 3
fi
case "$1 $2" in
    "status ")
        if [ -e "$here/degraded" ]; then
            printf '%s\\n' "conditions (the exit code is the gravest; this is the complete list):" \
                "  5  the broker is degraded (permission-denied): the register cannot be stored"
        else
            echo "conditions: none"
        fi
        names=$(paste -sd, "$here/blocked" 2>/dev/null | sed 's/,/, /g')
        echo "blocked persons: ${names:-none}"
        echo "blocked keys: none"
        if [ -e "$here/degraded" ]; then exit 5; fi ;;
    "block stranger")
        echo "block refused: unknown-person" >&2
        exit 1 ;;
    "block unsaved")
        echo unsaved >> "$here/blocked"
        touch "$here/degraded"
        why="permission-denied (unsaved is in force in the broker's memory)"
        echo "blocked, NOT stored: $why" >&2
        exit 4 ;;
    "block "*)
        echo "$2" >> "$here/blocked"
        echo "blocked and stored: $2" ;;
esac
"""


def _playbook(tmp_path: Path, playbook: Path, *extra: str, **env: str
              ) -> subprocess.CompletedProcess[str]:
    """The real ansible-playbook, on the controller alone."""
    python = {"ansible_connection": "local", "ansible_python_interpreter": sys.executable,
              "ansible_become": False}
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": {"docs": python}}}))
    (tmp_path / "home").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"), **env}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(inventory),
         str(playbook), *extra],
        cwd=tmp_path, capture_output=True, text=True, env=env, check=False, timeout=300)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    return done


def test_offboard_goes_on_after_a_failed_holder_and_exits_nonzero(tmp_path: Path):
    # The provider knows a person by the address their names give, so the row stays, left.
    site = tmp_path / "example-hosted"
    shutil.copytree(SITE, site)
    persons = yaml.safe_load((site / "persons.yml").read_text())
    persons["ann"] |= {"enabled": False, "left": "2026-12-01"}
    (site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    done = _playbook(tmp_path, PLAYBOOK, "-e", "person=ann", "-e", f"fundament_site_dir={site}")
    said = done.stdout + done.stderr
    assert done.returncode != 0, said
    last = said[said.rindex("TASK [Fail with every holder not ended]"):]
    assert "hosted directory on localhost" in last, said
    assert "dashboards dashboards on docs" in last, said


def test_a_broker_row_ends_only_by_a_stored_block_or_a_person_it_does_not_know(tmp_path: Path):
    """A person the broker does not know has nothing to block, and the note says so. For one
    it knows only a stored block counts: a block in memory alone and a silent broker are each
    "not ended" with its words, and the status row stays open."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"}}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    persons = yaml.safe_load((site / "persons.yml").read_text())
    persons["carol"] |= {"enabled": False, "left": "2026-12-01"}
    (site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    ends = leaver.ends(load_site(site), "carol")
    broker = next(e for e in ends if e["file"] == "approval_broker")
    assert (broker["host"], broker["by"]) == ("jump", "carol")

    # The real task files, with the stand-in at the broker's paths: the offboarding's ask, then
    # status's, per person; status's alone for the two never blocked.
    tasks = tmp_path / "tasks"
    shutil.copytree(LEAVER.parent, tasks)
    program = stand_in(tmp_path / "broker" / "page", BROKER)
    copy = tasks / "leaver" / "approval_broker.yml"
    assert PAGE in copy.read_text()
    text = copy.read_text().replace(PAGE, program)
    for number, (path, content) in enumerate(BROKER_FILES.items()):
        held = tmp_path / "broker" / Path(path).name
        held.write_text(json.dumps(content))
        os.utime(held, (1000 + number, 1000 + number))
        assert path in text
        text = text.replace(path, str(held))
    copy.write_text(text)
    # In this order: `unsaved` leaves the broker degraded, `late` leaves it down.
    asks = [(who, end) for who in ("quill", "stranger") for end in (True, False)]
    asks += [("idle", False), ("delegator", False)]
    asks += [(who, end) for who in ("unsaved", "late") for end in (True, False)]
    playbook = tmp_path / "ask.yml"
    playbook.write_text(yaml.safe_dump([{"hosts": "docs", "gather_facts": False, "tasks": [
        {"ansible.builtin.include_tasks": str(tasks / "leaver.yml"),
         "loop": [{"ask": {**broker, "by": who, "target": "docs"}, "end": end}
                  for who, end in asks],
         "loop_control": {"loop_var": "run"},
         "vars": {"ask": "{{ run.ask }}", "leaver_end": "{{ run.end }}"}}]}]))
    done = _playbook(tmp_path, playbook, ANSIBLE_SHOW_CUSTOM_STATS="1")
    said = done.stdout + done.stderr
    assert done.returncode == 0, said
    line = next(x for x in said.splitlines() if x.strip().startswith("docs: {"))
    stated = json.loads(line.split("docs: ", 1)[1])

    # A failed end states no status of its own, so of unsaved and late the rows are status's.
    rows = stated["person_status"]
    assert [(r["state"], r["detail"]) for r in rows[:2]] == [("nothing", "blocked")] * 2, said
    unknown = ("nothing", "the broker does not know the person: nothing to block")
    assert [(r["state"], r["detail"]) for r in rows[2:4]] == [unknown] * 2, said
    *known, unsaved, late = rows[4:]
    assert unsaved["state"] == "held" and "cannot store its register" in unsaved["detail"]
    assert late["state"] == "not asked" and "no broker answers" in late["detail"]
    assert [(r["state"], r["detail"]) for r in known] == [("held", "not blocked")] * 2, said
    failed = [row["failed"] for row in stated["person_offboard"]]
    assert len(failed) == 2, said
    assert "page block exit 4: blocked, NOT stored: permission-denied" in failed[0]
    assert "page block exit 3: page block: no broker answers" in failed[1]


# The directory's tools as the task files read them in raw mode: `nobody` holds no certificate,
# `quill` holds two until they are revoked, and of `mute`'s one the CA cannot answer. `gone` is
# deleted and named no certificate; `kept` is preserved, so only a search beside the users' base
# finds its entry, and the CA names two.
IPA = """#!/bin/sh
here=${0%/*}
case "${0##*/} $1" in
    "kinit -c") cat >/dev/null; echo "$2" >> "$here/tickets"; echo ticket > "$2" ;;
    "kdestroy -c") : > "$2" ;;
    "ldapsearch -LLL")
        case "$*" in
            *"(uid=gone)"*) ;;
            *"-b cn=users,cn=accounts,dc="*"(uid=kept)"*) ;;
            *) echo "dn: uid=somebody" ;;
        esac ;;
    "ipa cert-find")
        case "$2" in
            --user=nobody|--user=gone) echo "0 certificates matched"; exit 1 ;;
            --user=mute) echo "  serial_number: 99" ;;
            *) printf '  serial_number: %s\\n' 11 12 ;;
        esac
        echo "Number of entries returned" ;;
    "ipa cert-show")
        if [ "$2" = 99 ]; then echo "ipa: ERROR: the CA does not answer" >&2; exit 1; fi
        echo "  serial_number: $2"
        if grep -qx "$2" "$here/revoked" 2>/dev/null; then echo "  revocation_reason: 0"; fi ;;
    "ipa cert-revoke") echo "$2" >> "$here/revoked" ;;
    *) exit 2 ;;
esac
"""


def _directory_ca(tmp_path: Path):
    """The directory CA's real task file against the stand-ins: a run of asks, each a login and
    whether the offboarding ends it, and what the run stated."""
    ask = next(a for a in leaver.asks(load_site(SITES / "example"), "alice")
               if a["file"] == "directory_certificate")
    tasks = tmp_path / "tasks"
    shutil.copytree(LEAVER.parent, tasks)
    copy = tasks / "leaver" / "directory_certificate.yml"
    lookup = "lookup('fundament.core.secret', 'service/' ~ ask.service ~ '/admin-password')"
    assert lookup in copy.read_text()
    copy.write_text(copy.read_text().replace(lookup, "'no-password'"))
    bin_ = tmp_path / "bin"
    for tool in ("ipa", "kinit", "kdestroy", "ldapsearch"):
        stand_in(bin_ / tool, IPA)
    path = f"{bin_}{os.pathsep}{os.environ['PATH']}"

    def run(asks: list[tuple[str, bool]], *extra: str) -> dict:
        playbook = tmp_path / "ask.yml"
        playbook.write_text(yaml.safe_dump([{"hosts": "docs", "gather_facts": False, "tasks": [
            {"ansible.builtin.include_tasks": str(tasks / "leaver.yml"),
             "loop": [{"ask": {**ask, "by": who, "target": "docs"}, "end": end}
                      for who, end in asks],
             "loop_control": {"loop_var": "run"},
             "vars": {"ask": "{{ run.ask }}", "leaver_end": "{{ run.end }}"}}]}]))
        done = _playbook(tmp_path, playbook, *extra, ANSIBLE_SHOW_CUSTOM_STATS="1", PATH=path)
        said = done.stdout + done.stderr
        assert done.returncode == 0, said
        line = next(x for x in said.splitlines() if x.strip().startswith("docs: {"))
        return json.loads(line.split("docs: ", 1)[1])

    return run, bin_


def _states(stated: dict) -> list[tuple[str, str]]:
    return [(r["state"], r["detail"]) for r in stated["person_status"]]


def test_a_revoked_certificate_is_not_held_at_the_directory_ca(tmp_path: Path):
    """Status reads the CA in check mode, where a task not marked a read does not run and its
    silence would read as nothing held; it revokes nothing and leaves no ticket. After the
    offboarding's revocation the row is nothing; a serial the CA cannot answer for is not
    asked."""
    run, bin_ = _directory_ca(tmp_path)
    asks = [("quill", False), ("nobody", False), ("mute", False)]
    held, nothing, mute = _states(run(asks, "--check"))
    assert held == ("held", "serial 11; serial 12")
    assert nothing == ("nothing", "")
    assert mute[0] == "not asked" and "could not answer for one" in mute[1]
    assert not (bin_ / "revoked").exists()
    assert _states(run([("quill", True)])) == [("nothing", "")]
    assert (bin_ / "revoked").read_text().split() == ["11", "12"]
    tickets = (bin_ / "tickets").read_text().split()
    assert len(tickets) == 4 and not any(Path(t).exists() for t in tickets)


def test_a_deleted_or_preserved_person_is_not_asked_at_the_directory_ca(tmp_path: Path):
    """Until the hand check has shown what the CA's tools print for such an entry, no answer of
    theirs counts for a login without a live one: not where no certificate is named, nor where
    two are. The offboarding revokes what is named and still does not end the holder."""
    run, bin_ = _directory_ca(tmp_path)
    gone, kept = _states(run([("gone", False), ("kept", False)], "--check"))
    assert gone[0] == kept[0] == "not asked"
    assert "no live entry of gone" in gone[1] and "11, 12" in kept[1]
    ended = run([("gone", True), ("kept", True)])
    assert ["no live entry" in row["failed"] for row in ended["person_offboard"]] == [True] * 2
    assert "person_status" not in ended
    assert (bin_ / "revoked").read_text().split() == ["11", "12"]


def _names(path: Path) -> list[str]:
    return [t["name"] for t in yaml.safe_load(path.read_text())]


def test_no_passkey_session_or_consent_survives_or_the_run_fails():
    """The part of the property a file can state: the order of the ends, a read after them that
    also asks the engine's database where the API lists no user, and a failure for what is
    left. That the engine really drops them is the hand check."""
    ends = _names(LEAVER / "idp_end.yml")
    order = ["Clear the user cache", "Disable the local user", "Delete each passkey",
             "End the sessions", "Delete each grant"]
    assert [ends.index(n) for n in order] == sorted(ends.index(n) for n in order)
    tasks = yaml.safe_load((LEAVER / "idp.yml").read_text())
    names = [t["name"] for t in tasks]
    assert names.index("End the person at the IdP") < names.index("Read the passkeys")
    assert names.index("Read the passkeys") < names.index("Read the sessions and the grants")
    db = tasks[names.index("Read the engine's database for a user the API does not list")]
    assert "length == 0" in db["when"]
    last = tasks[-1]
    assert "ansible.builtin.fail" in last and "leaver_end" in str(last["when"])
    assert all(word in str(last["when"]) for word in ("passkeys", "sessions", "grants"))


def test_the_locked_user_filter_is_compared_by_the_converge():
    role = IDENTITY / "roles/keycloak"
    tasks = yaml.safe_load((role / "tasks/converge_federation.yml").read_text())
    wanted = next(t for t in tasks
                  if t.get("name") == "Compute the desired configuration")
    filter_var = "keycloak_federation_user_filter"
    assert filter_var in wanted["ansible.builtin.set_fact"]["kc_federation_wanted"][
        "customUserSearchFilter"][0]
    push = next(t for t in tasks if t.get("name") == "Push the configuration when it drifted")
    assert "combine(kc_federation_wanted)) != kc_federation.config" in str(push["when"])
    value = yaml.safe_load((role / "vars/main.yml").read_text())[filter_var]
    assert value == "(!(nsAccountLock=TRUE))"
    assert filter_var in (role / "templates/realm.json.j2").read_text()

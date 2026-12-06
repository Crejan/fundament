"""`fundament part pack --site SITE/PART` and the freshness `fundament check` reads from its record:
the traps, on a copy of the invented site example-home in which bench-1 holds the homes and
the part's case a pool of its own. bench-1 travels, so both loads hold a host of that name, at
two addresses. The run is replaced, as in the build's tests: a play is the operator's, nothing
here reaches a host or a store, and nothing is sent."""

from __future__ import annotations

import shutil
import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from secret_fakes import home_at

from fundament_cli import check as check_cmd
from fundament_cli import pack as pack_module
from fundament_cli import part as part_module
from fundament_cli.converge import play, ssh
from fundament_cli.converge.cli import Context
from fundament_model import address, load_site

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
HOME = SITES / "example-home"
PART = "example-away"
KEY = "example-home.example.org+example-away"
ROLE = ROOT / "collections" / "ansible_collections" / "fundament" / "storage" / "roles" / "pack"
STORAGE = ("pools:\n  tank: {{host: {host}, key: prompt}}\n"
           "datasets:\n  tank/homes: {{parent: true, homes: {{quota: 20G}}}}\n"
           "  tank/homes/bench-runner: {{}}\n")


@pytest.fixture
def away(tmp_path: Path, monkeypatch):
    """A home of the test's own; the site's copy with a pool on each side and the host key's
    half of the two pool hosts, each in its own load's directory and each a key of its own
    (two fixture sites' CA keys, lent as host keys); what the pack starts, in place of the
    run."""
    top = tmp_path.resolve()
    home_at(monkeypatch, top)
    monkeypatch.delenv(play.AGENT_SESSION, raising=False)  # the pack is the operator's
    site = Path(shutil.copytree(HOME, top / "checkout" / HOME.name))
    (site / "storage.yml").write_text(STORAGE.format(host="bench-1"))
    with (site / "parts" / f"{PART}.yml").open("a") as part:
        part.write("storage:\n" + textwrap.indent(STORAGE.format(host="case"), "  "))
    keys = {}
    for host, lent, public in (("bench-1", "example-home", site / "public"),
                               ("case", "example-two", site / "public" / "parts" / PART)):
        line = (SITES / lent / "public" / "site" / "ca" / "ssh.pub").read_text()
        keys[host] = " ".join(line.split()[2:4])
        half = public / "host" / host / "ssh-host-key.pub"
        half.parent.mkdir(parents=True)
        half.write_text(keys[host])
    ran: list[tuple[str, ...]] = []
    monkeypatch.setattr(part_module, "run",
                        lambda command, args: ran.append((command, *args)) or 0)
    state = top / ".local" / "state" / "fundament" / KEY
    return {"site": site, "where": str(site / PART), "ran": ran, "state": state, "keys": keys}


def _findings(argument: str, capsys) -> list[str]:
    check_cmd.main(["--site", argument])
    return capsys.readouterr().out.splitlines()


def test_a_part_is_stale_when_it_was_not_sent_since_the_site_changed(away, capsys):
    """`fundament check` reads what the pack recorded in the part's run state. Nothing sent
    yet: the home the part's file names was never sent. Once the record holds it, no line.
    Then the site changes under it, either way: the file names a home no pack sent, by name;
    the archive the part holds is older than the time within which the site writes a newer
    one. The site's own check says which, behind the part's name. A record that cannot be
    read says so, and the part is not fresh."""
    site, where, record = away["site"], away["where"], away["state"] / "pack.json"
    never = "finding: home {}: never sent to part example-away"
    assert any(line.startswith(never.format("fay")) for line in _findings(where, capsys))
    sent = datetime.now(UTC).strftime(pack_module.TIME)
    held = {"home/fay": {"snapshot": "fundament-pack_2026-01-01T00-00-00Z", "sent": sent}}
    away["state"].mkdir(parents=True)
    pack_module.keep(record, held)
    assert not [line for line in _findings(where, capsys) if "never sent" in line]

    part = site / "parts" / f"{PART}.yml"
    part.write_text(part.read_text().replace("homes: [fay]", "homes: [fay, bench-runner]"))
    lines = _findings(str(site), capsys)
    assert [line for line in lines if "never sent" in line] == [
        "part example-away: " + never.format("bench-runner")
        + "; `fundament part pack --site SITE/example-away` sends it"]

    old = (datetime.now(UTC) - timedelta(days=9)).strftime(pack_module.TIME)
    pack_module.keep(record, held | {"archive": {
        "name": "ipa-full-2026-01-01-04-30-00", "written": old, "sent": old,
        "renewed_within": "8d", "renewed_seconds": 8 * 86400}})
    lines = _findings(where, capsys)
    assert (f"finding: the directory archive: part example-away holds "
            f"ipa-full-2026-01-01-04-30-00, written {old}, and site example-home writes a "
            "newer one within 8d; `fundament part pack --site SITE/example-away` sends it") in lines

    record.write_text("{")
    lines = _findings(where, capsys)
    assert [line for line in lines if "cannot be read" in line and "not known to be fresh"
            in line and line.startswith("finding: part example-away: what was sent to it")]
    assert not [line for line in lines if "never sent" in line]


def test_check_asks_no_pack_of_a_share_without_a_dataset_and_names_a_created_target(away, capsys):
    """Two lines `fundament check` got wrong of a part's pack: it asked one for a share that
    names no dataset, which no pack sends, and said nothing of a listed share whose dataset
    the part's own node creates empty, which refuses the pack whole."""
    site, where = away["site"], away["where"]
    row = "  {}: {{service: nfs, {}clients: {{segment: office}}, sec: sys}}\n"
    service = "nfs: {{type: nfs, provided_by: {{host: {}}}, segments: [office]}}\n"
    with (site / "storage.yml").open("a") as storage:
        storage.write("  tank/keys: {}\nshares:\n"
                      + row.format("keys", "dataset: tank/keys, export: /tank/keys, ")
                      + row.format("loose", "export: /srv/loose, "))
    with (site / "services.yml").open("a") as services:
        services.write(service.format("bench-1"))
    part = site / "parts" / f"{PART}.yml"
    stated = part.read_text().replace("homes: [fay]", "homes: [fay]\nshares: [keys, loose]")
    part.write_text(stated.replace("  datasets:\n", "  datasets:\n    tank/keys: {}\n")
                    + "services:\n  " + service.format("case"))
    lines = _findings(where, capsys)
    assert [line.split(":")[1].strip() for line in lines if "never sent" in line] == [
        "home fay", "share keys"]
    [created] = [line for line in lines if "creates its dataset" in line]
    assert created.startswith("finding: part example-away: share keys: the converge of case "
                              "creates its dataset tank/keys")

    part.write_text(part.read_text().replace("tank/keys: {}", "tank/keys: {received: true}"))
    assert not [line for line in _findings(where, capsys) if "creates its dataset" in line]


def test_a_homes_parent_is_never_packed_as_a_share(away, capsys):
    """A share of a homes parent holds homes, which travel by the part's `homes`, each its own
    dataset: listing it under `shares` is no demand for a send of the parent."""
    site, where = away["site"], away["where"]
    row = ("  {}: {{service: nfs, dataset: {}, export: /{}, clients: {{segment: office}}, "
           "sec: sys}}\n")
    service = "nfs: {{type: nfs, provided_by: {{host: {}}}, segments: [office]}}\n"
    with (site / "storage.yml").open("a") as storage:
        storage.write("  tank/keys: {}\nshares:\n" + row.format("keys", "tank/keys", "tank/keys")
                      + row.format("homes", "tank/homes", "tank/homes"))
    with (site / "services.yml").open("a") as services:
        services.write(service.format("bench-1"))
    part = site / "parts" / f"{PART}.yml"
    stated = part.read_text().replace("homes: [fay]", "homes: [fay]\nshares: [keys, homes]")
    part.write_text(stated.replace("  datasets:\n", "  datasets:\n    tank/keys: {}\n")
                    + "services:\n  " + service.format("case"))
    lines = _findings(where, capsys)
    assert [line.split(":")[1].strip() for line in lines if "never sent" in line] == [
        "home fay", "share keys"]
    assert not [line for line in lines if "share homes" in line
                and ("never sent" in line or "creates its dataset" in line)]


def test_the_pack_names_both_ends_by_address_or_key(away, capsys):
    """A twin carries its original's name, and here bench-1 is a host of both loads, so no
    name connects anything: the command hands the run the part's path and no host; the
    runner hands the play each end by the address its own load connects to (the site's
    bench-1, never the address that name has in the part), under a word no model host is
    called, and pins it in a block of its own on the host key its own load commits, offering
    its own load's identity."""
    site, where = away["site"], away["where"]
    home, part = load_site(site), load_site(site / PART)
    names = {*home.hosts, *part.hosts}
    assert part_module.main(["pack", "--site", where]) == 1  # the run was replaced and sent nothing
    [(command, flag, path, playbook, *rest)] = away["ran"]
    assert (command, flag, path, playbook) == ("play", "--site", where, "storage.pack_part")
    assert not names & {word for arg in rest for word in arg.replace("=", " ").split()}
    err = capsys.readouterr().err
    assert "from host bench-1 of site example-home at 192.0.2.138" in err
    assert "to host case of part example-away at 198.51.100.134" in err

    run = site.parent / "run"
    run.mkdir()
    ends, binding = play.pack_binding(Context(part, None, site, site / PART, "", "", run, run))
    source, target = ends
    assert away["keys"]["bench-1"] != away["keys"]["case"]
    assert (source.alias, source.address, source.key, source.load) == (
        "pack_source", "192.0.2.138", away["keys"]["bench-1"], site)
    assert (target.alias, target.address, target.key, target.load) == (
        "pack_target", "198.51.100.134", away["keys"]["case"], site / PART)
    for end, alias in ((binding["source"], "pack_source"), (binding["target"], "pack_target")):
        assert end["name"] == alias and alias not in names
        assert not names & {end["name"], end["address"], end["user"]}
    assert binding["datasets"] == [
        {"key": "home/fay", "source": "tank/homes/fay", "target": "tank/homes/fay"}]
    there = address(part, "bench-1", "office")
    assert there == "198.51.100.238" and there not in repr((ends, binding))

    blocks = "\n".join(ssh.end_blocks(run, ends)).splitlines()
    assert [line for line in blocks if line.startswith(("Host ", "  HostKeyAlias "))] == [
        "Host 192.0.2.138", "  HostKeyAlias pack_source",
        "Host 198.51.100.134", "  HostKeyAlias pack_target"]
    assert f'  IdentityFile "{site}/public/site/automation-key.pub"' in blocks
    assert f'  IdentityFile "{site}/public/parts/{PART}/site/automation-key.pub"' in blocks
    ssh.pin_ends(run, ends)
    for end, host in ((source, "bench-1"), (target, "case")):
        assert f'  UserKnownHostsFile "{ssh.end_hosts(run, end)}"' in blocks
        assert ssh.end_hosts(run, end).read_text() == f"{end.alias} {away['keys'][host]}\n"


def _tasks(name: str) -> list[dict]:
    return yaml.safe_load((ROLE / "tasks" / name).read_text())


def test_a_dataset_without_a_common_snapshot_is_refused_before_anything_is_received():
    """By the play's structure, not by a run: the role asks both ends everything first, with
    files that only read (a task there asserts, notes, includes or runs a command that lists
    or gets, and reports no change); the refusal of a dataset that shares no snapshot comes
    before the first file that sends; and the receive stands in such a file alone."""
    main = _tasks("main.yml")
    order = [task["name"] for task in main]
    included = {task["name"]: task["ansible.builtin.include_tasks"] for task in main
                if "ansible.builtin.include_tasks" in task}
    refusal = order.index("Refuse a dataset the target holds without a snapshot of the "
                          "source's")
    asks = {"archive_plan.yml", "dataset_plan.yml"}
    sends = {"archive_send.yml", "dataset_send.yml"}
    assert set(included.values()) == asks | sends
    for name, file in included.items():
        assert (order.index(name) < refusal) == (file in asks), name
    assert "diverged" in main[refusal]["vars"]["pack_diverged"]

    builtin = "ansible.builtin."
    reads = {("zfs", "list"), ("zfs", "get"), ("findmnt", "-n"), ("find",), ("date",)}
    for file in (*asks, "ready.yml"):
        for task in _tasks(file):
            modules = {key.removeprefix(builtin) for key in task if key.startswith(builtin)}
            assert modules < {"command", "shell", "assert", "set_fact", "include_tasks",
                              "debug"}, task["name"]
            if modules & {"command", "shell"}:
                assert task["changed_when"] is False, task["name"]
            if "command" in modules:
                argv = task[f"{builtin}command"]["argv"]
                assert {tuple(argv[:1]), tuple(argv[:2])} & reads, task["name"]
    received = [file for file in (*asks, *sends, "ready.yml", "main.yml")
                if "'recv'" in (ROLE / "tasks" / file).read_text()]
    assert received == ["dataset_send.yml"]

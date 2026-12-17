"""`fundament check`: the load's problems at once (exit 2), then the findings, the
site roles' check and the release pin as findings (exit 1), nothing to report (exit 0)."""

from __future__ import annotations

import importlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from fundament_cli import acknowledged, layout
from fundament_cli import check as check_cmd
from fundament_cli.converge import release
from fundament_model import load_site
from fundament_model.policy_lock import LOCK_FILE, lock_text
from fundament_model.secret_site import view
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
HOME = ROOT / "tests" / "model" / "fixtures" / "sites" / "example-home"
PART = "example-away"
ROLE = Path("collections", "ansible_collections", "example", "site", "roles")
MAKE = shutil.which("make")


def _without_the_findings_the_fixture_cannot_clear(monkeypatch) -> None:
    inventory = importlib.import_module("fundament_model.inventory")
    monkeypatch.setattr(inventory, "FINDING_SOURCES", tuple(
        s for s in inventory.FINDING_SOURCES
        if s not in (inventory.unread_slots, inventory.unkeyed_appliances,
                     inventory.offsite_findings)))


@pytest.fixture(scope="module")
def made_site(tmp_path_factory) -> Path:
    """The site below, made once per worker: its keys and its two loads are most of what a case
    spends, and the cases only read it or break one file of a copy."""
    top = tmp_path_factory.mktemp("made") / "example"  # the directory names the site
    inventory = importlib.import_module("fundament_model.inventory")
    with pytest.MonkeyPatch.context() as patch:
        _without_the_findings_the_fixture_cannot_clear(patch)
        shutil.copytree(EXAMPLE, top)
        node = "  fundament.virt.proxmox_firewall.proxmox_firewall_"
        with (top / "hosts" / "hv1.yml").open("a") as handle:
            handle.write(f'params:\n{node}enable: node\n{node}hand_check: "2026-12-01"\n')
        half = top / "public" / "site" / "automation-key.pub"
        half.parent.mkdir(parents=True, exist_ok=True)
        half.write_bytes(SshKey().generate({})[1].public_half + b"\n")
        for host in inventory.host_key_findings(load_site(top)):
            path = top / "public" / "host" / host / "ssh-host-key.pub"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(SshKey().generate({})[1].public_half + b"\n")
        with (top / "hosts" / "desk1.yml").open("a") as handle:
            handle.write("parked: true\n")
        loaded = load_site(top)
        (top / LOCK_FILE).write_text(lock_text(loaded))
        (top / "doc" / layout.SOURCES_FILE).write_text(
            "| Ref | Source |\n|---|---|\n" + "".join(
                f"| `{d.ref}` | a vendor |\n" for d in view(loaded, top).slots
                if d.slot.gate == "stop"))
    return top


@pytest.fixture
def site(tmp_path: Path, monkeypatch, made_site: Path) -> Path:
    """The fixture site without its findings: the automation key's and the managed hosts'
    host key public halves written, the laptop no rule reaches (the unreachable-host
    contract's) parked, the policy.lock written, the node's firewall switched on with the
    hand check's date beside it, and neither the unread slots, the appliance's missing
    subscription nor the off-site provider's example name asked for."""
    _without_the_findings_the_fixture_cannot_clear(monkeypatch)
    shutil.copytree(made_site, tmp_path / "example")
    return tmp_path / "example"


def test_a_site_with_nothing_to_report_is_exit_0(site, capsys):
    """The fixture pins the release this tree is: a bump of fundament-cli moves the pin."""
    assert check_cmd.main(["--site", str(site)]) == 0
    out, err = capsys.readouterr()
    assert out == "" and err.splitlines() == [release.identity(), "check example: ok"]


def test_the_loads_findings_are_listed_and_exit_1(capsys):
    """The bare fixture lacks the public half: it loads, with a finding."""
    assert check_cmd.main(["--site", str(EXAMPLE)]) == 1
    out, err = capsys.readouterr()
    lines = out.splitlines()
    assert lines and all(line.startswith(("finding: ", "layout: ")) for line in lines)
    assert any("automation-key.pub is missing" in line for line in lines)
    assert err.splitlines()[-1] == f"check example: {len(lines)} finding(s)"


def test_a_missing_lock_is_a_finding(site, capsys):
    (site / LOCK_FILE).unlink()
    assert check_cmd.main(["--site", str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("finding: policy.lock is missing; `fundament flows --baseline`")


def test_a_lock_the_model_differs_from_is_a_finding(site, capsys):
    lock = site / LOCK_FILE
    lock.write_text("".join(line for line in lock.read_text().splitlines(True)
                            if " flow scrape " not in line))
    assert check_cmd.main(["--site", str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("finding: policy.lock: 10 rules added, 0 removed, 0 sources changed")


def test_every_model_problem_at_once_is_exit_2(site, capsys):
    (site / "segments.yml").unlink()
    (site / "site.yml").write_text((site / "site.yml").read_text() + "prefix: x\n")
    assert check_cmd.main(["--site", str(site)]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "model: site example: unknown key(s) prefix" in err
    assert "model: site example: no segments.yml" in err
    assert "check example: refused (" in err


def test_roles_out_writes_the_site_roles_catalogue(site, tmp_path, capsys):
    out_file = tmp_path / "cache" / "roles.yml"
    assert check_cmd.main(["--site", str(site), "--roles-out", str(out_file)]) == 0
    assert "example.site." in out_file.read_text()


def test_a_role_the_converge_refuses_is_a_finding(site, tmp_path, capsys):
    role = next(p for p in (site / ROLE).iterdir() if p.is_dir())
    (role / "tasks").mkdir(exist_ok=True)
    (role / "tasks" / "main.yml").write_text("- ansible.builtin.shell: id\n")
    out_file = tmp_path / "roles.yml"
    assert check_cmd.main(["--site", str(site), "--roles-out", str(out_file)]) == 1
    out, err = capsys.readouterr()
    assert out.startswith("role: ") and "shell" in out
    assert err.splitlines()[-1] == "check example: 1 finding(s)"
    assert not out_file.exists()


def test_another_release_is_a_finding_naming_both(site, monkeypatch, capsys):
    monkeypatch.setattr(release, "installed", lambda: "0.8.1")
    assert check_cmd.main(["--site", str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith('release: site.yml release "0.8.0", installed fundament 0.8.1 (')
    assert "another release than 0.8.0" in out


def test_the_hand_written_layout_is_listed_never_refused(site, capsys):
    """A site without the README and the four pages under doc/ gets one line each and exit 1;
    in secrets-sources.md a stop slot without a row and a row without a slot get one line
    each."""
    sources = site / "doc" / layout.SOURCES_FILE
    rows = sources.read_text()
    shutil.rmtree(site / "doc")
    (site / "README.md").unlink()
    assert check_cmd.main(["--site", str(site)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(" is missing: ")[0] for line in lines] == [
        f"layout: {name}" for name, _ in layout.LAYOUT]
    assert lines[0] == (
        "layout: README.md is missing: what the site is, its basic commands, where things are "
        f"and where state lives instead ({layout.PAGE})")
    assert all("operate/site-pages.md" in line for line in lines)
    (site / "doc").mkdir()
    for name, _ in layout.LAYOUT:
        (site / name).write_text("# x\n")
    first = rows.splitlines()[2]
    sources.write_text(rows.replace(first + "\n", "") + "| `site/nowhere` | a carton |\n")
    assert check_cmd.main(["--site", str(site)]) == 1
    ref = first.split("`")[1]
    assert capsys.readouterr().out.splitlines() == [
        f"layout: doc/secrets-sources.md has no row for slot {ref} (gate stop): where its "
        f"value comes from ({layout.PAGE})",
        "layout: doc/secrets-sources.md row site/nowhere names no slot of the site"]


def test_site_makefile_is_the_release_template(site, capsys):
    """One layout line for a Makefile that differs and one for a missing one, each naming the
    command that prints the release's text; its output is the fix."""
    makefile = site / layout.MAKEFILE
    makefile.write_text(makefile.read_text() + "deploy:\n\tfundament converge\n")
    assert check_cmd.main(["--site", str(site)]) == 1
    fix = (f"`fundament check --makefile-template > Makefile` in the site directory writes the "
           f"release's ({layout.MAKEFILE_PAGE})")
    assert capsys.readouterr().out.splitlines() == [
        f"layout: Makefile differs from the release's site Makefile; {fix}"]
    makefile.unlink()
    assert check_cmd.main(["--site", str(site)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        f"layout: Makefile is missing: help, init, check, doc and slots for the site; {fix}"]
    assert check_cmd.main(["--makefile-template"]) == 0
    makefile.write_text(capsys.readouterr().out)
    assert check_cmd.main(["--site", str(site)]) == 0


def _make(target: str, site: Path, bin_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run([MAKE, target], cwd=site, capture_output=True, text=True,
                          env={"PATH": f"{bin_dir}:/usr/bin:/bin"}, check=False)


@pytest.mark.skipif(MAKE is None, reason="make is not on PATH")
def test_site_makefile_init_runs_only_the_controller_check(tmp_path):
    """init writes nothing: without fundament on PATH it names the install and stops; with
    it, the one command it runs is the read-only controller check."""
    site = (tmp_path / "site").resolve()
    site.mkdir()
    shutil.copy(layout.MAKEFILE_TEMPLATE, site / layout.MAKEFILE)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    done = _make("init", site, bin_dir)
    assert done.returncode != 0 and "make install" in done.stderr
    calls = tmp_path / "calls"
    (bin_dir / "fundament").write_text(f'#!/bin/sh\necho "$@" >> "{calls}"\n')
    (bin_dir / "fundament").chmod(0o755)
    assert _make("init", site, bin_dir).returncode == 0
    assert calls.read_text().splitlines() == ["controller check"]


@pytest.mark.skipif(MAKE is None, reason="make is not on PATH")
def test_site_makefile_check_runs_flows_after_findings(tmp_path):
    """`fundament check` exits 1 on any line, acknowledged ones too: flows still runs, and
    the exit is the check's."""
    site = (tmp_path / "site").resolve()
    site.mkdir()
    shutil.copy(layout.MAKEFILE_TEMPLATE, site / layout.MAKEFILE)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls"
    (bin_dir / "fundament").write_text(
        f'#!/bin/sh\necho "$@" >> "{calls}"\ntest "$1" != check\n')
    (bin_dir / "fundament").chmod(0o755)
    assert _make("check", site, bin_dir).returncode != 0
    assert calls.read_text().splitlines() == ["check", "flows"]


@pytest.mark.parametrize("argv", [["--rolesout", "x"], ["a", "b"]])
def test_usage_is_exit_2(argv, capsys):
    assert check_cmd.main(argv) == 2


def test_the_site_is_optional_and_a_relative_one_follows_the_working_directory(
        site, monkeypatch, capsys):
    """As converge takes it; nothing above a site.yml is a refusal, exit 2."""
    monkeypatch.chdir(site / "hosts")
    assert check_cmd.main([]) == 0
    assert check_cmd.main(["--site", ".."]) == 0
    assert "check example: ok" in capsys.readouterr().err
    monkeypatch.chdir(site.parent)
    assert check_cmd.main([]) == 2
    err = capsys.readouterr().err
    assert f"no site.yml at or above {site.parent}" in err and "check -: refused" in err


def test_no_such_directory_is_refused(tmp_path, capsys):
    assert check_cmd.main(["--site", str(tmp_path / "nowhere")]) == 2
    assert "no such directory" in capsys.readouterr().err


def test_an_acknowledged_finding_prints_apart_and_still_exits_1(site, capsys):
    """acknowledged.yml silences nothing: the line prints as `acknowledged:` with its reason,
    the exit stays 1, an entry no line matches is news, and an entry without a reason refuses
    the check."""
    (site / LOCK_FILE).unlink()
    shutil.rmtree(site / "doc")
    assert check_cmd.main(["--site", str(site)]) == 1
    lines = capsys.readouterr().out.splitlines()
    taken, kept = lines[0], lines[1]
    ack = site / acknowledged.FILE
    ack.write_text(f"- finding: {json.dumps(acknowledged.text(taken))}\n"
                   "  reason: the site moves to a lock next quarter\n"
                   "  since: 2026-01-05\n")
    assert check_cmd.main(["--site", str(site)]) == 1
    out, err = capsys.readouterr()
    assert out.splitlines()[0] == \
        f"acknowledged: {taken} (reason: the site moves to a lock next quarter)"
    assert kept in out.splitlines()[1:]
    assert err.splitlines()[-1] == f"check example: {len(lines) - 1} new, 1 acknowledged"
    ack.write_text(ack.read_text() + "- finding: gone\n  reason: fixed since\n")
    assert check_cmd.main(["--site", str(site)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "acknowledged.yml: no such finding any more: gone"
    ack.write_text(ack.read_text() + "- finding: other\n  reason: ''\n")
    assert check_cmd.main(["--site", str(site)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "acknowledged.yml entry 3: no reason" in err


def test_a_site_with_a_part_is_answered_for_both_and_a_part_alone_by_its_path(tmp_path, capsys):
    """check and secret slots, given the site, answer for the site and then for each of its
    parts, every line of a part naming it, the exit status the worst; given the part's path,
    for that part alone. A part has no acknowledged file: its finding is acknowledged in the
    site's, by an entry that names the part."""
    from fundament_secrets import cli as secret_cli

    site = Path(shutil.copytree(HOME, tmp_path / HOME.name))
    head = f"part {PART}: "
    assert check_cmd.main(["--site", str(site)]) == 1
    out, err = capsys.readouterr()
    mine = [line for line in out.splitlines() if line.startswith(head)]
    assert any(f"public/parts/{PART}/site/automation-key.pub is missing" in m for m in mine)
    assert not [line for line in out.splitlines() if line not in mine and f"parts/{PART}" in line]
    assert [line.split(":")[0] for line in err.splitlines() if line.startswith("check ")] == [
        f"check {HOME.name}", f"check {HOME.name}/{PART}"]
    assert check_cmd.main(["--site", str(site / PART)]) == 1
    out, err = capsys.readouterr()
    alone = out.splitlines()
    assert alone == [m.removeprefix(head) for m in mine]
    assert err.splitlines()[-1] == f"check {HOME.name}/{PART}: {len(alone)} finding(s)"
    (site / acknowledged.FILE).write_text(yaml.safe_dump([
        {"finding": acknowledged.text(alone[0]), "reason": "known", "part": PART}]))
    assert check_cmd.main(["--site", str(site)]) == 1
    printed = capsys.readouterr().out.splitlines()
    assert f"{head}acknowledged: {alone[0]} (reason: known)" in printed
    assert not [line for line in printed if line.startswith(("acknowledged: ", acknowledged.STALE))]
    assert secret_cli.main(["slots", "--site", str(site)]) == 0
    rows = capsys.readouterr().out.splitlines()
    of_part = [row for row in rows if f" part={PART}" in row]
    for group in (of_part, [row for row in rows if row not in of_part]):
        assert any(row.startswith("host/vault/ssh-host-key ") for row in group)
    assert all(f"/public/parts/{PART}/" in row for row in of_part if " public=" in row)
    assert secret_cli.main(["slots", "--site", str(site / PART)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        row.replace(f" part={PART}", "") for row in of_part]

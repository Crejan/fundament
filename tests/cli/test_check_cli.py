"""`fundament check SITE_DIR`: the load's problems at once (exit 2), then the findings, the
site roles' check and the release pin as findings (exit 1), nothing to report (exit 0)."""

from __future__ import annotations

import importlib
import json
import shutil
from pathlib import Path

import pytest

from fundament_cli import acknowledged, layout
from fundament_cli import check as check_cmd
from fundament_cli.converge import release
from fundament_model import load_site
from fundament_model.policy_lock import LOCK_FILE, lock_text
from fundament_model.secret_site import view
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
ROLE = Path("collections", "ansible_collections", "example", "site", "roles")


@pytest.fixture
def site(tmp_path: Path, monkeypatch) -> Path:
    """The fixture site without its five findings: the automation key's and the managed hosts'
    host key public halves written, the laptop no rule reaches (the unreachable-host
    contract's) parked, the policy.lock written, and the hypervisor's unenforced rules (no
    role writes a hypervisor's firewall, so no site value removes that finding) left out."""
    inventory = importlib.import_module("fundament_model.inventory")
    found = inventory.firewall_findings

    def firewall_findings(s):
        return [x for x in found(s) if not x.startswith("host hv1: ")]

    monkeypatch.setattr(inventory, "FINDING_SOURCES", tuple(
        firewall_findings if f is found else f for f in inventory.FINDING_SOURCES))
    shutil.copytree(EXAMPLE, tmp_path / "example")
    half = tmp_path / "example" / "public" / "site" / "automation-key.pub"
    half.parent.mkdir(parents=True)
    half.write_bytes(SshKey().generate({})[1].public_half + b"\n")
    for host in inventory.host_key_findings(load_site(tmp_path / "example")):
        path = tmp_path / "example" / "public" / "host" / host / "ssh-host-key.pub"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(SshKey().generate({})[1].public_half + b"\n")
    with (tmp_path / "example" / "hosts" / "desk1.yml").open("a") as handle:
        handle.write("parked: true\n")
    loaded = load_site(tmp_path / "example")
    (tmp_path / "example" / LOCK_FILE).write_text(lock_text(loaded))
    (tmp_path / "example" / "doc" / layout.SOURCES_FILE).write_text(
        "| Ref | Source |\n|---|---|\n" + "".join(
            f"| `{d.ref}` | a vendor |\n" for d in view(loaded, tmp_path / "example").slots
            if d.slot.gate == "stop"))
    return tmp_path / "example"


def test_a_site_with_nothing_to_report_is_exit_0(site, capsys):
    """The fixture pins the release this tree is: a bump of fundament-cli moves the pin."""
    assert check_cmd.main([str(site)]) == 0
    out, err = capsys.readouterr()
    assert out == "" and err.strip() == "check example: ok"


def test_the_loads_findings_are_listed_and_exit_1(capsys):
    """The bare fixture lacks the public half: what loads but a converge refuses."""
    assert check_cmd.main([str(EXAMPLE)]) == 1
    out, err = capsys.readouterr()
    lines = out.splitlines()
    assert lines and all(line.startswith(("finding: ", "layout: ")) for line in lines)
    assert any("automation-key.pub is missing" in line for line in lines)
    assert err.strip() == f"check example: {len(lines)} finding(s)"


def test_a_missing_lock_is_a_finding(site, capsys):
    (site / LOCK_FILE).unlink()
    assert check_cmd.main([str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("finding: policy.lock is missing; `fundament flows --baseline`")


def test_a_lock_the_model_differs_from_is_a_finding(site, capsys):
    lock = site / LOCK_FILE
    lock.write_text("".join(line for line in lock.read_text().splitlines(True)
                            if " flow scrape " not in line))
    assert check_cmd.main([str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("finding: policy.lock: 9 rules added, 0 removed, 0 sources changed")


def test_every_model_problem_at_once_is_exit_2(site, capsys):
    (site / "segments.yml").unlink()
    (site / "site.yml").write_text((site / "site.yml").read_text() + "prefix: x\n")
    assert check_cmd.main([str(site)]) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "model: site example: unknown key(s) prefix" in err
    assert "model: site example: no segments.yml" in err
    assert "check example: refused (" in err


def test_roles_out_writes_the_site_roles_catalogue(site, tmp_path, capsys):
    out_file = tmp_path / "cache" / "roles.yml"
    assert check_cmd.main([str(site), "--roles-out", str(out_file)]) == 0
    assert "example.site." in out_file.read_text()


def test_a_role_the_converge_refuses_is_a_finding(site, tmp_path, capsys):
    role = next(p for p in (site / ROLE).iterdir() if p.is_dir())
    (role / "tasks").mkdir(exist_ok=True)
    (role / "tasks" / "main.yml").write_text("- ansible.builtin.shell: id\n")
    out_file = tmp_path / "roles.yml"
    assert check_cmd.main([str(site), "--roles-out", str(out_file)]) == 1
    out, err = capsys.readouterr()
    assert out.startswith("role: ") and "shell" in out
    assert err.strip() == "check example: 1 finding(s)"
    assert not out_file.exists()


def test_another_release_is_a_finding_naming_both(site, monkeypatch, capsys):
    monkeypatch.setattr(release, "installed", lambda: "0.7.1")
    assert check_cmd.main([str(site)]) == 1
    out = capsys.readouterr().out
    assert out.startswith('release: site.yml release "0.6"')
    assert "fundament-cli 0.7.1 (release 0.7)" in out and 'set release: "0.7"' in out


def test_the_hand_written_layout_is_listed_never_refused(site, capsys):
    """A site without the README and the four pages under doc/ gets one line each and exit 1;
    in secrets-sources.md a stop slot without a row and a row without a slot get one line
    each."""
    sources = site / "doc" / layout.SOURCES_FILE
    rows = sources.read_text()
    shutil.rmtree(site / "doc")
    (site / "README.md").unlink()
    assert check_cmd.main([str(site)]) == 1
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
    assert check_cmd.main([str(site)]) == 1
    ref = first.split("`")[1]
    assert capsys.readouterr().out.splitlines() == [
        f"layout: doc/secrets-sources.md has no row for slot {ref} (gate stop): where its "
        f"value comes from ({layout.PAGE})",
        "layout: doc/secrets-sources.md row site/nowhere names no slot of the site"]


def test_a_patch_within_the_minor_passes(site, monkeypatch):
    monkeypatch.setattr(release, "installed", lambda: "0.6.9")
    assert check_cmd.main([str(site)]) == 0


@pytest.mark.parametrize("argv", [["--rolesout", "x"], ["a", "b"]])
def test_usage_is_exit_2(argv, capsys):
    assert check_cmd.main(argv) == 2


def test_the_site_is_optional_and_a_relative_one_follows_the_working_directory(
        site, monkeypatch, capsys):
    """fix-7: as converge takes it; nothing above a site.yml is a refusal, exit 2."""
    monkeypatch.chdir(site / "hosts")
    assert check_cmd.main([]) == 0
    assert check_cmd.main([".."]) == 0
    assert "check example: ok" in capsys.readouterr().err
    monkeypatch.chdir(site.parent)
    assert check_cmd.main([]) == 2
    err = capsys.readouterr().err
    assert f"no site.yml at or above {site.parent}" in err and "check -: refused" in err


def test_no_such_directory_is_refused(tmp_path, capsys):
    assert check_cmd.main([str(tmp_path / "nowhere")]) == 2
    assert "no such directory" in capsys.readouterr().err


def test_an_acknowledged_finding_prints_apart_and_still_exits_1(site, capsys):
    """acknowledged.yml silences nothing: the line prints as `acknowledged:` with its reason,
    the exit stays 1, an entry no line matches is news, and an entry without a reason refuses
    the check."""
    (site / LOCK_FILE).unlink()
    shutil.rmtree(site / "doc")
    assert check_cmd.main([str(site)]) == 1
    lines = capsys.readouterr().out.splitlines()
    taken, kept = lines[0], lines[1]
    ack = site / acknowledged.FILE
    ack.write_text(f"- finding: {json.dumps(acknowledged.text(taken))}\n"
                   "  reason: the site moves to a lock next quarter\n"
                   "  since: 2026-01-05\n")
    assert check_cmd.main([str(site)]) == 1
    out, err = capsys.readouterr()
    assert out.splitlines()[0] == \
        f"acknowledged: {taken} (reason: the site moves to a lock next quarter)"
    assert kept in out.splitlines()[1:]
    assert err.strip() == f"check example: {len(lines) - 1} new, 1 acknowledged"
    ack.write_text(ack.read_text() + "- finding: gone\n  reason: fixed since\n")
    assert check_cmd.main([str(site)]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "acknowledged.yml: no such finding any more: gone"
    ack.write_text(ack.read_text() + "- finding: other\n  reason: ''\n")
    assert check_cmd.main([str(site)]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "acknowledged.yml entry 3: no reason" in err

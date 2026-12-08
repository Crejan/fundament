"""the_controller_account_runs_no_program_another_account_can_change_unseen: `fundament
controller check` names each program with where it was found, and raises a finding where
another account can change it or a directory on its way; the one accepted case, administrator
accounts under Homebrew's prefix, it names as the limit."""

from __future__ import annotations

import grp
import os
import pwd
import subprocess
from pathlib import Path

import pytest
from secret_fakes import sandboxed

from fundament_cli import controller, programs
from fundament_secrets.gitcrypt import GitCrypt


@pytest.fixture(autouse=True)
def no_account_configuration(tmp_path, monkeypatch):
    """The account's git configuration is read for its ssh command: an empty home's."""
    monkeypatch.setenv("HOME", str(tmp_path))


def program(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return path


def test_a_program_behind_a_link_is_judged_where_it_lies(tmp_path):
    """The Homebrew shape: a link in one directory to a file in another."""
    there = program(tmp_path / "cellar" / "age")
    link = tmp_path / "bin" / "age"
    link.parent.mkdir()
    link.symlink_to(Path("..") / "cellar" / "age")
    assert programs.changeable(link) is None
    there.parent.chmod(0o777)
    assert programs.changeable(link) == f"every account can write {there.parent}"
    there.parent.chmod(0o755)
    there.chmod(0o757)
    assert programs.changeable(link) == f"every account can write {there}"


def test_what_another_account_owns_names_that_account(tmp_path, monkeypatch):
    owner, mine = pwd.getpwuid(os.getuid()).pw_name, os.getuid()
    path = program(tmp_path / "bin" / "age")
    monkeypatch.setattr(os, "geteuid", lambda: mine + 1)  # this account is another one
    found = programs.changeable(path)
    assert found.startswith(f"the account {owner} owns /")
    assert programs.changeable("/bin/sh") is None  # root's is no other account's


def test_a_missing_directory_is_judged_by_who_can_make_it(tmp_path):
    missing = tmp_path / "shared" / "bin"
    missing.parent.mkdir()
    assert programs.changeable(missing) is None
    missing.parent.chmod(0o1777)  # sticky, and still anyone's to make
    assert programs.changeable(missing) == f"another account can make {missing}"
    assert "relative" in programs.changeable("bin")


def test_the_check_finds_a_program_and_a_path_entry_another_account_can_change(
        tmp_path, monkeypatch):
    theirs = tmp_path / "theirs"
    ssh = program(theirs / "ssh")
    monkeypatch.setenv("PATH", f"{theirs}{os.pathsep}/usr/bin{os.pathsep}/bin")

    def lines() -> list[str]:
        return [str(line) for line in (*controller._tools([]), controller._path())]

    own = lines()
    assert f"ok: tool ssh: {ssh}" in own
    assert any(line.startswith("ok: PATH:") for line in own)
    theirs.chmod(0o777)
    found = lines()
    line = next(x for x in found if x.startswith("finding: tool ssh:"))
    assert f"{ssh}: every account can write {theirs}" in line
    assert any(x.startswith("finding: PATH:") and str(theirs) in x for x in found)


def test_the_check_judges_what_the_stores_settings_and_clone_name(tmp_path, monkeypatch):
    """The unlock command with a file it is handed, and the filter git-crypt wrote into the
    clone with the path it had then, which no PATH of today names."""
    clone = sandboxed(tmp_path, monkeypatch, "programs")
    theirs = tmp_path / "theirs"
    unlocker = program(theirs / "unlocker")
    script = program(tmp_path / "shared" / "key.sh")
    smudger = program(theirs / "git-crypt")
    subprocess.run(["git", "init", "-q", "--template=", str(clone)], check=True)
    subprocess.run(["git", "-C", str(clone), "config", "filter.git-crypt.smudge",
                    f'"{smudger}" smudge'], check=True)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")

    def lines(argv: list[str]) -> list[str]:
        provider = GitCrypt("example", {"checkout": str(clone), "unlock": argv},
                            key="example.example.org")
        return [str(line) for line in controller._named(provider)]

    own = lines([str(unlocker), str(script)])
    assert f"ok: unlock command: {unlocker}" in own and f"ok: store filter: {smudger}" in own
    theirs.chmod(0o777)
    found = lines([str(unlocker)])
    assert any(x.startswith(f"finding: unlock command: {unlocker}: every account") for x in found)
    assert any(x.startswith(f"finding: store filter: {smudger}: every account") for x in found)
    theirs.chmod(0o755)
    script.parent.chmod(0o777)
    found = lines(["/bin/sh", str(script)])
    assert any(x.startswith("finding: unlock command:") and str(script.parent) in x
               for x in found)


BOSS, OTHER, STAFF = 54001, 54002, 54003  # an administrator, a standard account, a group


def owned(monkeypatch, owners: dict[Path, tuple[int, int]]) -> None:
    """Owner and group of the named entries, which a test cannot give away: `boss` is in the
    administrators' group, `other` is not, and both are in `staff`."""
    lstat, name, named, by_gid = os.lstat, programs.account, grp.getgrnam, grp.getgrgid
    groups = {80: grp.struct_group(("admin", "x", 80, ["root", "boss"])),
              STAFF: grp.struct_group(("staff", "x", STAFF, ["boss", "other"]))}

    def faked(path, *args, **kwargs):
        info = lstat(path, *args, **kwargs)
        if (ids := owners.get(Path(path))) is None:
            return info
        fields = list(info)
        fields[4], fields[5] = ids
        return os.stat_result(fields)

    monkeypatch.setattr(os, "lstat", faked)
    monkeypatch.setattr(programs, "account",
                        lambda uid: {BOSS: "boss", OTHER: "other"}.get(uid) or name(uid))
    monkeypatch.setattr(grp, "getgrnam", lambda n: groups[80] if n == "admin" else named(n))
    monkeypatch.setattr(grp, "getgrgid", lambda gid: groups.get(gid) or by_gid(gid))


def test_controller_check_names_homebrews_prefix_as_the_accepted_limit_and_fails_on_any_other_program_another_account_can_change(  # noqa: E501
        tmp_path, monkeypatch):
    brew = tmp_path / "homebrew"
    cellar = brew / "Cellar"
    age = program(cellar / "age")
    link = brew / "bin" / "age"
    link.parent.mkdir()
    link.symlink_to(Path("..") / "Cellar" / "age")
    elsewhere = program(tmp_path / "elsewhere" / "age")
    monkeypatch.setattr(programs, "HOMEBREW", str(brew))
    monkeypatch.setenv("PATH", f"/usr/bin{os.pathsep}{link.parent}")
    owners = {p: (BOSS, 80) for p in (brew, cellar, age, link, link.parent)}
    owned(monkeypatch, owners)

    def judged(*also: Path) -> controller.Line:
        return controller._program("tool age", str(link), also=tuple(map(str, also)))

    # An administrator's under the prefix: named, no finding, said once; PATH's entry too.
    lines = [judged(), controller._path()]
    assert [str(x).split(":")[0] for x in lines] == ["limit", "limit"]
    assert all(x.fix is None for x in lines)
    (said,) = controller._limit(lines)
    assert str(said).startswith("limit: Homebrew's prefix: accepted: boss can change")
    assert "reaches the store" in said.text and said.fix is None
    assert controller._limit([controller.Line("tool git", "/usr/bin/git")]) == []

    def finding(why: str, *also: Path) -> None:
        line = judged(*also)
        assert str(line).startswith("finding: tool age:") and why in line.text, str(line)
        assert not line.limit

    # The administrators' group may write under the prefix, a group with anybody else not.
    cellar.chmod(0o775)
    assert str(judged()).startswith("limit:")
    owners[cellar] = (BOSS, STAFF)
    finding(f"the group staff (boss, other) can write {cellar}")
    cellar.chmod(0o755)
    # Another account's entry further down, and a mode that opens an administrator's entry.
    owners[age] = (OTHER, 80)
    finding(f"the account other owns {age}")
    assert controller._limit([judged()]) == []
    owners[age] = (BOSS, 80)
    age.chmod(0o757)
    finding(f"every account can write {age}")
    age.chmod(0o755)
    # Elsewhere the administrator is another account: named by the way, a file handed to the
    # program, or a link that leads out of the prefix.
    owners[elsewhere] = (BOSS, 80)
    finding(f"the account boss owns {elsewhere}", elsewhere)
    link.unlink()
    link.symlink_to(elsewhere)
    finding(f"the account boss owns {elsewhere}")

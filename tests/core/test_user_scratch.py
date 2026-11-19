"""user_scratch: the session hook against a planted /var/tmp, and what the role renders."""

from __future__ import annotations

import importlib.util
import os
import pwd
import stat
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/user_scratch"
_SPEC = importlib.util.spec_from_file_location("user_scratch_hook",
                                               ROLE / "files/fundament-user-scratch.py")
hook = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(hook)
USER = "alice"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A sticky base, a quarantine, the caller as the user; the log collected."""
    base = tmp_path.resolve() / "var-tmp"
    base.mkdir()
    base.chmod(0o1777)
    quarantine = tmp_path.resolve() / "lib" / "stale"
    monkeypatch.setattr(hook, "BASE_DIR", str(base))
    monkeypatch.setattr(hook, "QUARANTINE_DIR", str(quarantine))
    monkeypatch.setattr(hook, "MIN_UID", 0)
    monkeypatch.setattr(hook, "QUARANTINE_UID", os.getuid())
    monkeypatch.setenv("PAM_USER", USER)
    logged = []
    monkeypatch.setattr(hook, "log", lambda message, *_: logged.append(message))
    uid = {"value": os.getuid()}
    monkeypatch.setattr(hook.pwd, "getpwnam", lambda name: pwd.struct_passwd(
        (name, "x", uid["value"], os.getgid(), "", "/home/" + name, "/bin/sh")))
    return {"base": base, "quarantine": quarantine, "log": logged, "uid": uid}


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


def _stale(tree) -> list[Path]:
    return sorted(tree["quarantine"].glob(f".stale-{USER}-*"))


def test_a_fresh_tree_is_created_private(tree):
    assert hook.main(["cache/npm", "cache", "state"]) == 0
    user = tree["base"] / USER
    for path in (user, user / "cache", user / "cache/npm", user / "state"):
        assert path.is_dir() and not path.is_symlink() and _mode(path) == 0o700
    assert hook.main(["cache/npm"]) == 0 and not tree["log"]  # idempotent, nothing to say


def test_no_argument_makes_the_root_alone(tree):
    assert hook.main([]) == 0
    assert [p.name for p in (tree["base"] / USER).iterdir()] == []


def test_a_planted_symlink_is_quarantined_and_its_target_untouched(tree, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (tree["base"] / USER).symlink_to(target)
    assert hook.main(["cache"]) == 0
    assert not (tree["base"] / USER).is_symlink() and (tree["base"] / USER / "cache").is_dir()
    assert list(target.iterdir()) == []
    assert [p.is_symlink() for p in _stale(tree)] == [True]


def test_a_symlink_below_the_root_is_quarantined(tree, tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    (tree["base"] / USER).mkdir(mode=0o700)
    (tree["base"] / USER / "cache").symlink_to(target)
    assert hook.main(["cache/npm"]) == 0
    assert (tree["base"] / USER / "cache/npm").is_dir() and list(target.iterdir()) == []
    assert len(_stale(tree)) == 1


def test_a_directory_of_another_owner_is_quarantined(tree, monkeypatch):
    planted = tree["base"] / USER
    planted.mkdir(mode=0o700)
    (planted / "bait").write_text("")
    tree["uid"]["value"] = os.getuid() + 1  # the planter is not the user
    chowned = []
    monkeypatch.setattr(os, "fchown", lambda fd, uid, gid: chowned.append(uid))
    assert hook.main(["cache"]) == 0
    assert [p.name for p in _stale(tree)[0].iterdir()] == ["bait"]
    assert not (planted / "bait").exists()
    assert chowned == [os.getuid() + 1] * 2  # only what the hook created itself
    assert "expected uid" in tree["log"][0]


def test_a_writable_directory_is_quarantined_an_open_one_tightened(tree):
    (tree["base"] / USER).mkdir()
    (tree["base"] / USER).chmod(0o755)
    (tree["base"] / USER / "cache").mkdir()
    (tree["base"] / USER / "cache").chmod(0o777)
    assert hook.main(["cache"]) == 0
    assert _mode(tree["base"] / USER) == 0o700 and _mode(tree["base"] / USER / "cache") == 0o700
    assert len(_stale(tree)) == 1


@pytest.mark.parametrize("arg", ["../x", "cache/../..", "/etc", "cache//npm", "."])
def test_a_path_leaving_the_tree_is_refused(tree, arg):
    assert hook.main([arg]) == 1
    assert not (tree["base"] / USER).exists()


# -- rendering -------------------------------------------------------------------------


def _render(name: str, **overrides) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    loader = DataLoader()
    variables = {**(loader.load_from_file(str(ROLE / "defaults/main.yml")) or {}),
                 **loader.load_from_file(str(ROLE / "vars/main.yml"), trusted_as_template=True),
                 **overrides}
    text = (ROLE / "templates" / name).read_text()
    return Templar(loader=loader, variables=variables).template(trust_as_template(text))


def test_the_profile_carries_the_hook_with_every_path_and_the_environment():
    lines = _render("fundament-user-scratch.j2").splitlines()
    assert lines[-2:] == [
        "\toptional pam_exec.so type=open_session /usr/local/sbin/fundament-user-scratch "
        "cache cache/go-build cache/npm cargo go python state vscode-server",
        "\toptional pam_env.so conffile=/etc/security/fundament-user-scratch.conf"]
    lines = _render("fundament-user-scratch.j2", user_scratch_environment={}).splitlines()
    assert lines[-1] == ("\toptional pam_exec.so type=open_session "
                         "/usr/local/sbin/fundament-user-scratch")
    assert "pam_env" not in "\n".join(lines)


def test_the_environment_and_the_path_snippet():
    env = _render("fundament-user-scratch.conf.j2")
    assert "GOCACHE\tDEFAULT=/var/tmp/@{PAM_USER}/cache/go-build" in env.splitlines()
    snippet = _render("fundament-user-scratch-path.sh.j2",
                      user_scratch_environment={"CARGO_HOME": "cargo"})
    assert '[ -n "${CARGO_HOME:-}" ] && [ -d "$CARGO_HOME/bin" ]' in snippet
    assert "PYTHONUSERBASE" not in snippet


def test_the_input_check_refuses_a_path_out_of_the_tree():
    import re

    pattern = yaml.safe_load((ROLE / "vars/main.yml").read_text())["user_scratch_subpath_pattern"]
    good = ["cache", "cache/go-build", "vscode-server", "a.b/c+d"]
    bad = ["", "/abs", "../x", "a/../b", "a//b", ".", "a/.", "$HOME", "@{PAM_USER}", "a b"]
    assert all(re.match(pattern, p) for p in good)
    assert not any(re.match(pattern, p) for p in bad)

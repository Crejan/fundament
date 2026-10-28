"""`fundament secret`: plaintext exits refused, terminal rules, exit codes, import --map."""

from __future__ import annotations

import io
import os
import stat
from pathlib import Path

import pytest
from secret_fakes import home_at, sandboxed

from fundament_secrets import cli
from fundament_secrets.provider import Status


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class Pipe(io.StringIO):
    def isatty(self) -> bool:
        return False


@pytest.fixture
def run(store, monkeypatch, capsys):
    monkeypatch.setattr(cli, "open_store", lambda site: store)
    monkeypatch.setattr("sys.stdin", Pipe(""))

    def call(*argv, typed: str | None = None):
        if typed is not None:
            monkeypatch.setattr("sys.stdin", Terminal(typed + "\n"))
        code = cli.main(list(argv))
        out = capsys.readouterr()
        monkeypatch.setattr("sys.stdin", Pipe(""))
        return code, out.out, out.err
    return call


def mem(store):
    return store.providers["memory"]


def test_init_prints_only_the_public_part(run, store):
    code, out, err = run("init", "host/h1/ssh-host-key")
    assert code == 0
    secret = mem(store).data["host/h1/ssh-host-key"].decode()
    assert "ssh-ed25519 " in out and "fingerprint: SHA256:" in out
    assert "PRIVATE KEY" not in out + err and secret not in out + err
    assert err.strip() == "secret init host/h1/ssh-host-key created"


def test_init_refuses_a_ref_no_slot_derives(run, store):
    """Review findings 6, 12: no value before its slot, and no generator named instead."""
    code, out, err = run("init", "site/api-token")
    assert code == 2 and "no slot derives this ref" in err and out == ""
    assert run("init", "site/api-token", "--generator", "token")[0] == 2
    assert mem(store).data == {}


def test_get_writes_a_new_file_at_its_mode(run, store, tmp_path):
    store.put("host/h1/bmc-login", b'{"user": "u", "password": "pw"}')
    dest = tmp_path / "out" / "login.json"
    dest.parent.mkdir()
    code, out, err = run("get", "host/h1/bmc-login", "--to-file", str(dest), "--mode", "0640")
    assert code == 0 and out == "" and "pw" not in err
    assert dest.read_bytes() == b'{"password": "pw", "user": "u"}\n'
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o640


def test_get_refuses_existing_paths_devices_and_repositories(run, store, tmp_path):
    store.put("site/x", b"value", "text")
    existing = tmp_path / "there"
    existing.write_text("old")
    for target in (str(existing), "/dev/stdout", "/dev/null"):
        code, out, _ = run("get", "site/x", "--kind", "text", "--to-file", target)
        assert code == 2 and "value" not in out
    assert existing.read_text() == "old"
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / "sub").mkdir()
    code, _, err = run("get", "site/x", "--kind", "text", "--to-file", str(repo / "sub" / "v"))
    assert code == 2 and "repository checkout" in err
    assert not (repo / "sub" / "v").exists()


def test_get_has_no_stdout_form(run):
    code, _, _ = run("get", "site/x")
    assert code == 2


def test_replace_and_rm_ask_for_the_ref_typed_back(run, store, tmp_path):
    """Decision 34: a typo guard for the destructive operations only; put creates freely."""
    src = tmp_path / "v"
    src.write_text("value\n")
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src))
    assert code == 0 and mem(store).data["site/x"] == b"value"
    src.write_text("other\n")
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), "--replace")
    assert code == 2 and "put --replace asks for the ref typed back" in err
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), "--replace",
                       typed="site/y")
    assert code == 2 and "did not match" in err and mem(store).data["site/x"] == b"value"
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), "--replace",
                       typed="site/x")
    assert code == 0 and mem(store).data["site/x"] == b"other"
    assert run("rm", "site/x")[0] == 2 and "site/x" in mem(store).data
    assert run("rm", "site/x", typed="site/x")[0] == 0 and "site/x" not in mem(store).data
    assert "value" not in err


def test_the_typo_guard_is_documented_as_no_security_control():
    assert "not a security control" in cli._confirm.__doc__.lower()
    assert "not a security control" in cli.__doc__ and "spelled `secrets` on disk" in cli.__doc__


def test_get_to_file_needs_no_terminal(run, store, tmp_path):
    """Review finding 2, answered by the path rule: get is the operator's, ungated."""
    store.put("site/x", b"value", "text")
    dest = tmp_path / "v"
    code, _, err = run("get", "site/x", "--kind", "text", "--to-file", str(dest))
    assert code == 0 and dest.read_bytes() == b"value" and "value" not in err


def test_exit_codes(run, store):
    assert run("exists", "site/x")[0] == 3
    store.put("site/x", b"v", "text")
    assert run("exists", "site/x")[0] == 0
    assert run("exists", "Bad/ref")[0] == 2
    assert run("init", "site/x")[0] == 2
    assert run("init", "host/h1/bmc-login")[0] == 1  # a stop slot is never generated
    mem(store).state = Status("locked", "ciphertext")
    code, out, _ = run("status")
    assert code == 4 and "memory: locked ciphertext" in out
    assert run("bogus")[0] == 2


def test_list_and_check(run, store):
    store.put("site/x", b"v", "text")
    code, out, _ = run("list")
    assert code == 0 and out == "site/x\n"
    code, out, _ = run("check")
    assert code == 1 and "site/x: orphan" in out


@pytest.fixture
def old_store(tmp_path: Path) -> Path:
    old = tmp_path / "old"
    old.mkdir()
    (old / "bmc.yml").write_text('h1:\n  user: admin\n  password: "pw"\nh2:\n  user: admin\n'
                                 "  password: 1234\n")
    (old / "admin-password").write_text("s3cret\n")
    (old / "h1_ed25519.pub").write_text("ssh-ed25519 AAAAC3 host h1\n")
    (old / "forgotten").write_text("x\n")
    return old


def write_map(tmp_path: Path) -> Path:
    path = tmp_path / "map.yml"
    path.write_text("""\
- {from: bmc.yml, key: h1, ref: host/h1/bmc-login, kind: record}
- {from: bmc.yml, key: h2, ref: host/h1/bmc-other, kind: record}
- {from: admin-password, ref: service/idp/admin-password, kind: text}
- {from: h1_ed25519.pub, public: host/h1/ssh-host-key}
""")
    return path


def test_import_dry_run_reports_and_writes_nothing(run, store, tmp_path, old_store):
    code, out, err = run("import", "--map", str(write_map(tmp_path)), "--from", str(old_store))
    assert code == 1  # the h2 row's unquoted integer
    assert "host/h1/bmc-login: would import (record" in out
    assert "row 2: failed" in out and "not a string" in out
    assert "service/idp/admin-password: would import (text, 6 bytes)" in out
    assert "would write public file" in out
    assert "unmapped: forgotten" in out
    assert mem(store).data == {} and not store.public_path("host/h1/ssh-host-key").exists()
    assert "s3cret" not in out + err and "pw" not in out + err


def test_import_needs_no_terminal(run, store, tmp_path, old_store):
    """Decision 34: import is create-only; the typo guard is for replace and rm."""
    code, out, err = run("import", "--map", str(write_map(tmp_path)), "--from", str(old_store))
    assert code == 1 and "would import" in out and mem(store).data == {}


def test_import_reports_bad_yaml_by_file_and_row_only(run, store, tmp_path, old_store):
    """Review finding 3: PyYAML's error quotes the offending line, here a value."""
    (old_store / "broken.yml").write_text("psk: hunter2: SECRETVALUE\n")
    path = tmp_path / "map.yml"
    path.write_text("- {from: broken.yml, key: psk, ref: site/psk, kind: text}\n"
                    "- {from: admin-password, ref: service/idp/admin-password, kind: text}\n")
    code, out, err = run("import", "--map", str(path), "--from", str(old_store), "--apply")
    assert code == 1
    assert f"{path} row 1: broken.yml: not YAML" in out
    assert "SECRETVALUE" not in out + err and "hunter2" not in out + err
    assert store.get("service/idp/admin-password") == "s3cret"


def test_import_reports_a_bad_map_without_its_text(run, tmp_path, old_store):
    path = tmp_path / "map.yml"
    path.write_text("- {from: x, ref: site/x, kind: text\n  oops: SECRETVALUE: y\n")
    code, out, err = run("import", "--map", str(path), "--from", str(old_store))
    assert code == 1 and f"{path}: not YAML" in err and "SECRETVALUE" not in out + err


def test_import_apply_imports_create_only(run, store, tmp_path, old_store):
    path = write_map(tmp_path)
    code, out, _ = run("import", "--map", str(path), "--from", str(old_store), "--apply")
    assert code == 1
    assert store.get("host/h1/bmc-login") == {"user": "admin", "password": "pw"}
    assert store.get("service/idp/admin-password") == "s3cret"
    assert store.public_path("host/h1/ssh-host-key").read_text() == "ssh-ed25519 AAAAC3 host h1\n"
    code, out, _ = run("import", "--map", str(path), "--from", str(old_store), "--apply")
    assert "host/h1/bmc-login: exists, skipped" in out
    assert "public file present, skipped" in out


# -- the path rule (decision 34) --------------------------------------------------------


class PathProvider:
    """Wraps the memory provider with one local store path."""

    def __init__(self, inner, path):
        self.inner, self.path = inner, path

    def paths(self):
        return (self.path,)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def test_check_refuses_a_store_path_without_a_secrets_segment(run, store, tmp_path, monkeypatch):
    home_at(monkeypatch, tmp_path)
    outside = tmp_path / "store"
    outside.mkdir()
    store.providers["memory"] = PathProvider(mem(store), outside)
    code, out, err = run("check")
    assert code == 2 and f"{outside} has no 'secrets' path segment" in out
    assert "precondition does not hold" in err


def test_check_passes_the_path_rule_under_a_secrets_segment(run, store, tmp_path, monkeypatch):
    store.providers["memory"] = PathProvider(mem(store), sandboxed(tmp_path, monkeypatch))
    code, out, _ = run("check")
    assert code == 1 and "path segment" not in out and "required (stop) and missing" in out


def test_a_symlink_in_a_store_path_is_refused_either_way(run, store, tmp_path, monkeypatch):
    """Review 2 finding 3c: whoever can change a symlink moves the store, so the configured
    path must be its real path; the sandbox matches the real path."""
    real = sandboxed(tmp_path, monkeypatch)
    link = tmp_path / "link"
    link.symlink_to(real)
    store.providers["memory"] = PathProvider(mem(store), link)
    code, out, _ = run("check")
    assert code == 2 and f"{link} is not its real path" in out
    elsewhere = tmp_path / "plain"
    elsewhere.mkdir()
    disguised = tmp_path / "secrets" / "alias"
    disguised.symlink_to(elsewhere)
    store.providers["memory"] = PathProvider(mem(store), disguised)
    assert run("check")[0] == 2


def test_git_crypt_reports_its_checkout_as_its_path(tmp_path):
    from fundament_secrets.gitcrypt import GitCrypt

    assert GitCrypt("example", {"checkout": str(tmp_path)}).paths() == (tmp_path,)
    assert GitCrypt("example", {}).paths() == ()


@pytest.mark.parametrize("mode, problem", [
    ("0666", "group or other write"), ("0620", "group or other write"),
    ("0602", "group or other write"), ("4600", "setuid"), ("rw", "not an octal mode"),
])
def test_get_refuses_permissive_modes(run, store, tmp_path, mode, problem):
    """Review finding 19."""
    store.put("site/x", b"value", "text")
    dest = tmp_path / "v"
    code, _, err = run("get", "site/x", "--kind", "text", "--to-file", str(dest), "--mode", mode)
    assert code == 2 and problem in err and not dest.exists()


def test_get_warns_when_every_user_may_read(run, store, tmp_path):
    store.put("site/x", b"value", "text")
    dest = tmp_path / "v"
    code, _, err = run("get", "site/x", "--kind", "text", "--to-file", str(dest), "--mode", "0644")
    assert code == 0 and "warning: --mode 0644 lets every local user read" in err
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o644
    code, _, err = run("get", "site/x", "--kind", "text", "--to-file", str(tmp_path / "w"),
                       "--mode", "0640")
    assert code == 0 and "warning" not in err


def test_a_uid_without_a_passwd_entry_exits_denied(run, monkeypatch):
    """Review 3 round 1 finding 4: exit 1 "failed" with a bare KeyError, not 4."""
    from fundament_secrets.settings import settings_path

    def missing(uid):
        raise KeyError(f"getpwuid(): uid not found: {uid}")

    monkeypatch.setattr("pwd.getpwuid", missing)
    monkeypatch.setattr(cli, "open_store", lambda site: settings_path("example"))
    code, _, err = run("status")
    assert code == 4 and "has no passwd entry" in err


def test_check_warns_at_half_the_walk_bound_with_its_exit_code(run, store, monkeypatch):
    """Runner brief A5: the warning comes while the store still works; check's code stays."""
    quiet, out_quiet, err_quiet = run("check")
    assert "warning" not in err_quiet
    warning = "git-crypt.checkout /x: its git dir holds 6 entries, the bound is 10"
    monkeypatch.setattr(mem(store), "walk_warning", lambda: warning, raising=False)
    code, out, err = run("check")
    assert (code, out) == (quiet, out_quiet) and f"warning: {warning}\n" in err

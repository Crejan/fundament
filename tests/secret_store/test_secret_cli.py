"""`fundament secret`: plaintext exits refused, terminal rules, exit codes, import --map."""

from __future__ import annotations

import io
import os
import stat
from pathlib import Path

import pytest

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


def test_init_with_generator_and_params(run, store):
    code, out, _ = run("init", "site/api-token", "--generator", "token", "--param", "bytes=48")
    assert code == 0 and "bytes: 48" in out
    assert mem(store).data["site/api-token"].decode() not in out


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


def test_put_rm_and_replace_need_a_terminal(run, store, tmp_path):
    src = tmp_path / "v"
    src.write_text("value\n")
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src))
    assert code == 2 and "terminal" in err and "site/x" not in mem(store).data
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), typed="site/y")
    assert code == 2 and "did not match" in err
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), typed="site/x")
    assert code == 0 and mem(store).data["site/x"] == b"value"
    code, _, err = run("put", "site/x", "--kind", "text", "--from-file", str(src), "--replace")
    assert code == 2 and "put --replace needs a terminal" in err
    assert run("rm", "site/x")[0] == 2 and "site/x" in mem(store).data
    assert run("rm", "site/x", typed="site/x")[0] == 0 and "site/x" not in mem(store).data
    assert "value" not in err


def test_exit_codes(run, store):
    assert run("exists", "site/x")[0] == 3
    store.put("site/x", b"v", "text")
    assert run("exists", "site/x")[0] == 0
    assert run("exists", "Bad/ref")[0] == 2
    assert run("init", "site/x", "--generator", "token")[0] == 1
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
    code, out, err = run("import", "--map", str(write_map(tmp_path)), "--from", str(old_store),
                         typed="example")
    assert code == 1  # the h2 row's unquoted integer
    assert "host/h1/bmc-login: would import (record" in out
    assert "row 2: failed" in out and "not a string" in out
    assert "service/idp/admin-password: would import (text, 6 bytes)" in out
    assert "would write public file" in out
    assert "unmapped: forgotten" in out
    assert mem(store).data == {} and not store.public_path("host/h1/ssh-host-key").exists()
    assert "s3cret" not in out + err and "pw" not in out + err


def test_import_needs_a_terminal_even_for_a_dry_run(run, store, tmp_path, old_store):
    code, out, err = run("import", "--map", str(write_map(tmp_path)), "--from", str(old_store))
    assert code == 2 and "terminal" in err and out == ""


def test_import_reports_bad_yaml_by_file_and_row_only(run, store, tmp_path, old_store):
    """Review finding 3: PyYAML's error quotes the offending line, here a value."""
    (old_store / "broken.yml").write_text("psk: hunter2: SECRETVALUE\n")
    path = tmp_path / "map.yml"
    path.write_text("- {from: broken.yml, key: psk, ref: site/psk, kind: text}\n"
                    "- {from: admin-password, ref: service/idp/admin-password, kind: text}\n")
    code, out, err = run("import", "--map", str(path), "--from", str(old_store), "--apply",
                         typed="example")
    assert code == 1
    assert f"{path} row 1: broken.yml: not YAML" in out
    assert "SECRETVALUE" not in out + err and "hunter2" not in out + err
    assert store.get("service/idp/admin-password") == "s3cret"


def test_import_reports_a_bad_map_without_its_text(run, tmp_path, old_store):
    path = tmp_path / "map.yml"
    path.write_text("- {from: x, ref: site/x, kind: text\n  oops: SECRETVALUE: y\n")
    code, out, err = run("import", "--map", str(path), "--from", str(old_store), typed="example")
    assert code == 1 and f"{path}: not YAML" in err and "SECRETVALUE" not in out + err


def test_import_apply_needs_a_terminal_then_imports_create_only(run, store, tmp_path, old_store):
    path = write_map(tmp_path)
    assert run("import", "--map", str(path), "--from", str(old_store), "--apply")[0] == 2
    assert mem(store).data == {}
    code, out, _ = run("import", "--map", str(path), "--from", str(old_store), "--apply",
                       typed="example")
    assert code == 1
    assert store.get("host/h1/bmc-login") == {"user": "admin", "password": "pw"}
    assert store.get("service/idp/admin-password") == "s3cret"
    assert store.public_path("host/h1/ssh-host-key").read_text() == "ssh-ed25519 AAAAC3 host h1\n"
    code, out, _ = run("import", "--map", str(path), "--from", str(old_store), "--apply",
                       typed="example")
    assert "host/h1/bmc-login: exists, skipped" in out
    assert "public file present, skipped" in out

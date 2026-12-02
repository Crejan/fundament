"""`fundament secret`: plaintext exits refused, terminal rules, exit codes, import --map."""

from __future__ import annotations

import io
import os
import pty
import select
import stat
import tty
from pathlib import Path

import pytest
from secret_fakes import home_at

from fundament_secrets import cli
from fundament_secrets.errors import SiteLoadError
from fundament_secrets.provider import AGENT_SESSION, Status


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class Pipe(io.StringIO):
    def isatty(self) -> bool:
        return False


@pytest.fixture
def run(store, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(cli, "open_store", lambda site: store)
    monkeypatch.setattr("sys.stdin", Pipe(""))
    (tmp_path / "site.yml").write_text("")  # a call starting with an op finds the site here
    monkeypatch.chdir(tmp_path)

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
    """No value before its slot, and no generator named instead."""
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


def _a_pty_can_be_opened() -> bool:
    try:
        for fd in pty.openpty():
            os.close(fd)
    except OSError:
        return False
    return True


def test_get_print_is_refused_into_a_pipe(run, store, monkeypatch):
    monkeypatch.delenv(AGENT_SESSION, raising=False)
    store.put("site/x", b"value", "text")
    read, write = os.pipe()
    with os.fdopen(write, "w") as pipe:
        monkeypatch.setattr("sys.stdout", pipe)
        code, _, err = run("get", "site/x", "--kind", "text", "--print")
    with os.fdopen(read, "rb") as piped:
        assert piped.read() == b""
    assert code == 2 and err.count("\n") == 1 and "--to-file" in err and "value" not in err


def test_get_print_is_refused_in_an_agent_session(run, monkeypatch):
    """Refused first: on a terminal too, and before the store opens."""
    monkeypatch.setenv(AGENT_SESSION, "1")
    monkeypatch.setattr(cli, "open_store", lambda site: pytest.fail("the store was opened"))
    terminal = Terminal()
    monkeypatch.setattr("sys.stdout", terminal)
    code, _, err = run("get", "site/x", "--kind", "text", "--print")
    assert code == 2 and f"{AGENT_SESSION}=1" in err and "--to-file" not in err
    assert terminal.getvalue() == ""


@pytest.mark.skipif(not _a_pty_can_be_opened(), reason="no pty in this environment")
def test_get_print_writes_the_value_to_a_pty_as_its_kind_encodes_it(run, store, monkeypatch):
    monkeypatch.delenv(AGENT_SESSION, raising=False)
    store.put("site/x", b"value", "text")
    master, slave = pty.openpty()
    tty.setraw(slave)  # no output processing: the bytes as written
    with open(slave, "w") as terminal:
        monkeypatch.setattr("sys.stdout", terminal)
        code, _, err = run("get", "site/x", "--kind", "text", "--print")
        ready, _, _ = select.select([master], [], [], 5)
        shown = os.read(master, 1024) if ready else b""
    os.close(master)
    assert code == 0 and shown == b"value"
    assert err == "secret get site/x printed to the terminal\n"


def test_get_print_and_to_file_exclude_each_other(run, store, tmp_path):
    store.put("site/x", b"value", "text")
    dest = tmp_path / "v"
    code, out, err = run("get", "site/x", "--kind", "text", "--print", "--to-file", str(dest))
    assert code == 2 and out == "" and "not allowed with" in err and "value" not in err
    assert not dest.exists()


def test_replace_and_rm_ask_for_the_ref_typed_back(run, store, tmp_path):
    """A typo guard for the destructive operations only; put creates freely."""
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


def test_exit_codes(run, store, monkeypatch):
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

    def does_not_load(site):
        raise SiteLoadError("the site does not load:\n  site.yml: no name")
    monkeypatch.setattr(cli, "open_store", does_not_load)
    code, _, err = run("list")
    assert code == 2 and "site.yml: no name" in err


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


def test_import_does_not_write_through_a_linked_public_directory(run, store, tmp_path, old_store):
    outside = tmp_path / "outside"
    outside.mkdir()
    target = store.public_path("host/h1/ssh-host-key")
    target.parent.parent.mkdir(parents=True)
    os.symlink(outside, target.parent)
    path = tmp_path / "public-map.yml"
    path.write_text("- {from: h1_ed25519.pub, public: host/h1/ssh-host-key}\n")
    code, out, _ = run("import", "--map", str(path), "--from", str(old_store), "--apply")
    assert code == 1 and "failed" in out
    assert list(outside.iterdir()) == []


# -- the path rule --------------------------------------------------------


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




def test_the_site_is_the_first_positional_and_site_its_alias(store, monkeypatch, tmp_path):
    """cli-iface: `fundament secret SITE_DIR <op>`, as every fundament command; `--site` stays,
    and a call starting with an op reads the environment, then the nearest site.yml at or
    above the working directory (fix-7); a relative site follows the working directory."""
    seen = []
    monkeypatch.setattr(cli, "open_store", lambda site: seen.append(site) or store)
    monkeypatch.setattr("sys.stdin", Pipe(""))
    monkeypatch.delenv(cli.SITE_ENV, raising=False)
    (tmp_path / "one" / "hosts").mkdir(parents=True)
    (tmp_path / "one" / "site.yml").write_text("")
    monkeypatch.chdir(tmp_path / "one" / "hosts")
    assert cli.main(["/s/one", "exists", "host/h1/ssh-host-key"]) == 3
    assert cli.main(["--site", "/s/two", "exists", "host/h1/ssh-host-key"]) == 3
    assert cli.main(["exists", "host/h1/ssh-host-key"]) == 3
    assert cli.main(["..", "exists", "host/h1/ssh-host-key"]) == 3
    monkeypatch.setenv(cli.SITE_ENV, "/s/env")
    assert cli.main(["exists", "host/h1/ssh-host-key"]) == 3
    one = Path.cwd().parent
    assert seen == [Path("/s/one"), Path("/s/two"), one, one, Path("/s/env")]
    monkeypatch.delenv(cli.SITE_ENV)
    monkeypatch.chdir(tmp_path)
    assert cli.main(["exists", "host/h1/ssh-host-key"]) == 2  # nothing at or above holds one


def test_site_directory_resolves_against_the_working_directory_and_walks_up(tmp_path):
    from fundament_secrets.errors import SettingsError
    from fundament_secrets.site import site_directory

    site = tmp_path / "repo" / "one"
    (site / "hosts").mkdir(parents=True)
    (site / "site.yml").write_text("")
    assert site_directory(None, cwd=site / "hosts") == site
    assert site_directory(None, cwd=site) == site
    assert site_directory("..", cwd=site / "hosts") == site
    assert site_directory("../one", cwd=tmp_path / "repo" / "two") == site
    assert site_directory(".", cwd=site) == site
    assert site_directory("/abs/x/../y", cwd=site) == Path("/abs/y")
    with pytest.raises(SettingsError, match="no site.yml at or above"):
        site_directory(None, cwd=tmp_path)


def test_init_store_runs_the_git_crypt_providers_and_its_refusals_are_exit_2(run, store,
                                                                             monkeypatch):
    """cli-iface: the op reaches the git-crypt provider; a site on another provider type and
    every refusal of the provider (the rule, no git-crypt, a directory in use) are usage."""
    from types import SimpleNamespace

    from fundament_secrets.errors import SettingsError

    code, _out, err = run("init-store")
    assert code == 2 and "init-store creates a git-crypt store" in err
    seen = []

    def init_store(remote):
        seen.append(remote)
        if remote is None:
            raise SettingsError("x: exists and is not empty")
        return "created x"
    store.providers["git-crypt"] = SimpleNamespace(init_store=init_store)
    monkeypatch.setattr(cli.owner, "record", lambda view: None)  # test_secret_owner.py
    code, _out, err = run("init-store")
    assert code == 2 and "exists and is not empty" in err
    code, _out, err = run("init-store", "--remote", "ssh://git.example.org/store.git")
    assert code == 0 and err.strip() == "secret init-store - created x"
    assert seen == [None, "ssh://git.example.org/store.git"]


def test_slots_lists_the_derived_view_without_opening_a_store(run, store, monkeypatch):
    from dataclasses import replace

    def no_store(site):
        raise AssertionError("slots opened the store")
    monkeypatch.setattr(cli, "open_store", no_store)
    monkeypatch.setattr(cli, "load_view", lambda site: replace(store.view, config=None))
    code, out, err = run("slots")
    public = store.view.site_dir / "public" / "host/h1/ssh-host-key.pub"
    assert code == 0 and out.splitlines() == [
        "host/h1/ssh-host-key kind=blob gate=generate generator=ssh-key required=yes "
        f"public={public}",
        "host/h1/bmc-login kind=record gate=stop generator=- required=yes",
        "service/idp/admin-password kind=text gate=generate generator=password required=yes",
        "account/svc-a/keytab kind=blob gate=mint generator=- required=yes",
        "site/licence kind=blob gate=stop generator=- required=no"]
    assert err.strip() == "secret slots - 5 slot(s), store not read"
    assert mem(store).data == {}

"""The secret plugins of fundament.core on an in-memory store: no bytes in any result."""

from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from secret_fakes import build_store, derived


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


@pytest.fixture
def store(tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    # A slot a `shared_slots` points elsewhere has no value of its own: a pointing ref beside
    # each of two owners.
    s = build_store(tmp_path / "site", shared={"host/h1/licence-key": "site/licence",
                                                "host/h1/admin-password":
                                                    "service/idp/admin-password"})
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None, **kw: s)
    # The fake store's refs belong to no model host; the host scope is tested on the real
    # fixture site in test_projection_trust.py.
    monkeypatch.setattr(secret_store, "scope_refusal", lambda variables, ref: None)
    return s


VARS = {"fundament_site_dir": "/sites/example"}


def mem(store):
    return store.providers["memory"]


@pytest.mark.parametrize("run", ["fundament_run", "fundament_play"])
def test_a_run_opens_the_store_for_the_checkout_of_its_snapshot(monkeypatch, run):
    """The site directory of a run is a snapshot, which lies in no repository and is
    read-only: without the checkout every lookup of the run would be refused as another
    repository's, and a public half would be written into the snapshot."""
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, **kw: (d, kw["checkout"], kw["public_root"]))
    assert secret_store.store_for({**VARS, run: {"checkout": "/checkout/example"}}) == (
        "/sites/example", "/checkout/example", "/checkout/example/public")


# -- lookup ----------------------------------------------------------------------------


@pytest.fixture
def lookup():
    from ansible.plugins.loader import lookup_loader

    plugin = lookup_loader.get("fundament.core.secret")
    assert plugin is not None
    return plugin


def test_lookup_values_are_unsafe(lookup, store):
    from ansible.template import is_trusted_as_template

    store.put("host/h1/bmc-login", b'{"user": "u", "password": "p"}')
    store.put("service/idp/admin-password", b"t0k")
    record, = lookup.run(["host/h1/bmc-login"], VARS)
    token, = lookup.run(["service/idp/admin-password"], VARS, kind="text")
    assert record == {"user": "u", "password": "p"} and token == "t0k"
    assert not is_trusted_as_template(token)
    assert not any(is_trusted_as_template(v) for v in record.values())


def test_lookup_exists_and_refusals(lookup, store):
    from ansible.errors import AnsibleLookupError

    store.put("site/blob", b"\x00", "blob")
    assert lookup.run(["site/blob", "site/none"], VARS, exists=True) == [True, False]
    with pytest.raises(AnsibleLookupError, match="secret_file"):
        lookup.run(["host/h1/ssh-host-key"], VARS)  # a blob slot
    with pytest.raises(AnsibleLookupError, match=r"site/none: .*\(memory usable\)"):
        lookup.run(["site/none"], VARS, kind="text")
    with pytest.raises(AnsibleLookupError, match="fundament_site_dir"):
        lookup.run(["site/none"], {})


# -- actions ---------------------------------------------------------------------------


def action(name: str, args: dict, pipelining=True, check_mode=False):
    from ansible.plugins.loader import action_loader

    task = MagicMock()
    task.args = args
    task.action = f"fundament.core.{name}"
    task.check_mode = check_mode
    task.async_val = 0
    task.diff = False
    task.no_log = False  # the task does not ask for no_log; the action must force it
    task.delegate_to = None
    connection = MagicMock()
    connection.is_pipelining_enabled.return_value = pipelining
    connection._shell.tmpdir = None
    plugin = action_loader.get(f"fundament.core.{name}", task, connection, MagicMock(),
                               MagicMock(), MagicMock(), MagicMock())
    assert plugin is not None, name
    plugin.calls = []
    plugin.no_log = []
    return plugin


class FakeModule:
    """Enough of AnsibleModule for the secret_file module's run()."""

    def __init__(self, params, check_mode=False):
        self.params = {"owner": None, "group": None, "mode": None, "content": None,
                       "nonce": None, "step": "digest", "on_differ": "fail", **params}
        self.check_mode = check_mode

    def load_file_common_arguments(self, args):
        return args

    def set_fs_attributes_if_different(self, args, changed):
        mode = int(str(args["mode"]), 8) if args["mode"] else None
        if mode is not None and stat.S_IMODE(os.stat(args["path"]).st_mode) != mode:
            os.chmod(args["path"], mode)
            return True
        return changed

    def fail_json(self, msg):
        raise RuntimeError(msg)


def ansible_no_log(plugin, module_name, module_args, task_vars) -> bool:
    """What core's own path would put into the module invocation (the reviewer's check)."""
    args = dict(module_args)
    plugin._update_module_args(module_name, args, task_vars or {})
    return args["_ansible_no_log"]


def run_modules(plugin, monkeypatch):
    from ansible_collections.fundament.core.plugins.modules import secret_file

    def execute(module_name, module_args=None, task_vars=None, **kwargs):
        plugin.calls.append((module_name, dict(module_args)))
        plugin.no_log.append(ansible_no_log(plugin, module_name, module_args, task_vars))
        try:
            return secret_file.run(FakeModule(module_args, plugin._task.check_mode))
        except RuntimeError as exc:
            return {"failed": True, "msg": str(exc)}

    monkeypatch.setattr(plugin, "_execute_module", execute)


def test_secret_file_needs_pipelining(store, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY", "blob")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(tmp_path / "k")},
                    pipelining=False)
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "pipelining" in result["msg"]
    assert plugin.calls == []


def test_secret_file_sends_bytes_only_when_absent(store, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY-BYTES", "blob")
    dest = tmp_path / "pool.key"
    args = {"ref": "site/licence", "dest": str(dest), "mode": "0400"}
    plugin = action("secret_file", args)
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["changed"] and not result.get("failed")
    assert dest.read_bytes() == b"KEY-BYTES"
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o400
    assert [a["step"] for _m, a in plugin.calls] == ["digest", "write"]
    assert [("content" in a and a["content"] is not None) for _m, a in plugin.calls] == \
        [False, True]
    assert result["_ansible_no_log"] is True
    assert "KEY" not in repr(result) and base64.b64encode(b"KEY-BYTES").decode() not in \
        repr(result)
    again = action("secret_file", args)
    run_modules(again, monkeypatch)
    result = again.run(task_vars=VARS)
    assert result["changed"] is False
    assert [a["step"] for _m, a in again.calls] == ["digest", "keep"]
    assert all(a.get("content") is None for _m, a in again.calls)


def test_a_ref_that_points_at_a_shared_slot_reads_the_value_of_its_owner(
        store, lookup, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY-BYTES", "blob")
    store.put("service/idp/admin-password", b"t0k")
    assert lookup.run(["host/h1/admin-password"], VARS, kind="text") == ["t0k"]
    assert lookup.run(["host/h1/admin-password"], VARS, exists=True) == [True]
    for check_mode in (True, False):
        dest = tmp_path / f"licence-{check_mode}"
        plugin = action("secret_file", {"ref": "host/h1/licence-key", "dest": str(dest)},
                        check_mode=check_mode)
        run_modules(plugin, monkeypatch)
        result = plugin.run(task_vars=VARS)
        assert result["changed"] and not result.get("failed"), result
        assert type(result["ref"]) is str  # a Ref in a registered result makes ansible warn
        assert dest.exists() is not check_mode
    assert dest.read_bytes() == b"KEY-BYTES"


def test_secret_file_check_mode_writes_nothing(store, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY", "blob")
    dest = tmp_path / "pool.key"
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest)}, check_mode=True)
    run_modules(plugin, monkeypatch)
    assert plugin.run(task_vars=VARS)["changed"] and not dest.exists()
    assert len(plugin.calls) == 1


def slurp_fake(plugin, monkeypatch, content: bytes, remove_fails: bool = False):
    def execute(module_name, module_args=None, task_vars=None, **kwargs):
        plugin.calls.append((module_name, dict(module_args)))
        plugin.no_log.append(ansible_no_log(plugin, module_name, module_args, task_vars))
        if module_name == "ansible.builtin.slurp":
            return {"content": base64.b64encode(content).decode(), "encoding": "base64"}
        if remove_fails:
            return {"failed": True, "msg": "permission denied"}
        return {"changed": True}

    monkeypatch.setattr(plugin, "_execute_module", execute)


def test_secret_put_writes_create_only_and_removes_src(store, monkeypatch):
    plugin = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(plugin, monkeypatch, b"\x05\x02KEYTAB")
    result = plugin.run(task_vars=VARS)
    assert result["changed"] and not result.get("failed")
    assert mem(store).data["account/svc-a/keytab"] == b"\x05\x02KEYTAB"
    assert [m for m, _ in plugin.calls] == ["ansible.builtin.slurp", "ansible.builtin.file"]
    assert "KEYTAB" not in repr(result)


def test_secret_put_after_a_mint_fails_loudly_and_keeps_src(store, monkeypatch):
    store.put("account/svc-a/keytab", b"OLD")
    plugin = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(plugin, monkeypatch, b"NEW")
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "appeared meanwhile" in result["msg"] and "kept" in result["msg"]
    assert [m for m, _ in plugin.calls] == ["ansible.builtin.slurp"]
    assert mem(store).data["account/svc-a/keytab"] == b"OLD"


def test_secret_put_content_writes_only_a_change(store, monkeypatch):
    from secret_fakes import derived

    snapshot = derived("host/h1/config-snapshot", "blob", "mint", required=False, replace=True)
    store._slots[snapshot.ref] = snapshot.slot
    writes, put = [], mem(store).put
    monkeypatch.setattr(mem(store), "put",
                        lambda ref, data, **kw: (writes.append(data), put(ref, data, **kw))[1])

    def run(content, check_mode=False):
        args = {"ref": str(snapshot.ref), "content": content, "replace": True}
        return action("secret_put", args, check_mode=check_mode).run(task_vars=VARS)

    assert run("<a/>\n", check_mode=True)["changed"] and writes == []
    assert run("<a/>\n")["changed"]
    # Unchanged: no write reaches the provider, which on git-crypt would need its remote.
    again = run("<a/>\n")
    assert again["changed"] is False and not again.get("failed")
    assert run("<b/>\n", check_mode=True)["changed"]
    assert writes == [b"<a/>\n"] and "<b/>" not in repr(run("<b/>\n"))
    assert writes == [b"<a/>\n", b"<b/>\n"]


def test_secret_init_returns_public_fields_only(store):
    plugin = action("secret_init", {"ref": "host/h1/ssh-host-key"})
    result = plugin.run(task_vars=VARS)
    assert result["changed"] and result["public"]["public_key"].startswith("ssh-ed25519 ")
    assert "PRIVATE" not in repr(result)
    assert action("secret_init", {"ref": "host/h1/ssh-host-key"}).run(
        task_vars=VARS)["changed"] is False


def test_secret_gate_names_every_missing_ref_in_one_failure(store, tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    s = build_store(tmp_path / "two", slots=[
        derived("host/h1/bmc-login", "record", "stop"),
        derived("site/vendor-licence", "blob", "stop"),
        derived("service/idp/admin-password", "text", "generate", generator="password")])
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None, **kw: s)
    result = action("secret_gate", {}).run(task_vars=VARS)
    assert result["failed"]
    assert "host/h1/bmc-login" in result["msg"] and "site/vendor-licence" in result["msg"]
    assert result["missing"] == ["host/h1/bmc-login", "site/vendor-licence"]
    assert mem(s).data == {}


def test_secret_gate_generates_and_lists(store):
    store.put("host/h1/bmc-login", b'{"a": "b"}')
    result = action("secret_gate", {}).run(task_vars=VARS)
    assert not result.get("failed")
    assert set(result["generated"]) == {"host/h1/ssh-host-key", "service/idp/admin-password"}
    assert result["to_mint"] == ["account/svc-a/keytab"]
    assert result["disabled"] == ["site/licence"]
    assert "_ansible_no_log" not in result
    secret = mem(store).data["service/idp/admin-password"].decode()
    assert secret not in repr(result)


def test_secret_gate_in_check_mode_creates_generate_slots_and_stops_on_stop(store, tmp_path,
                                                                           monkeypatch):
    """A dry run gates as a real run: generated named, a missing stop slot fails."""
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    store.put("host/h1/bmc-login", b'{"a": "b"}')
    result = action("secret_gate", {}, check_mode=True).run(task_vars=VARS)
    assert not result.get("failed") and result["changed"]
    assert set(result["generated"]) == {"host/h1/ssh-host-key", "service/idp/admin-password"}
    assert "service/idp/admin-password" in mem(store).data
    s = build_store(tmp_path / "two", slots=[derived("site/vendor-licence", "blob", "stop")])
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None, **kw: s)
    result = action("secret_gate", {}, check_mode=True).run(task_vars=VARS)
    assert result["failed"] and result["missing"] == ["site/vendor-licence"]
    assert result["fundament_exit"] == 3


def test_an_awaited_slot_without_a_value_stops_the_run_naming_its_writer(store):
    ref = "account/svc-a/keytab"  # a mint slot: alone it stops no run
    assert not action("secret_gate", {"slots": [ref]}).run(task_vars=VARS).get("failed")
    result = action("secret_gate", {"slots": [ref], "awaited": {ref: "chat1"}}).run(
        task_vars=VARS)
    assert result["failed"] and result["fundament_exit"] == 3
    assert result["missing"] == [ref] and "by the converge of chat1" in result["msg"]


def test_secret_gate_refuses_an_underived_ref(store):
    result = action("secret_gate", {"slots": ["site/nothing"]}).run(task_vars=VARS)
    assert result["failed"] and "no slot derives site/nothing" in result["msg"]


@pytest.fixture
def ansible_debug(monkeypatch):
    from ansible import constants as C

    monkeypatch.setattr(C, "DEFAULT_DEBUG", True)


def test_ansible_debug_refuses_secret_file_and_secret_put(store, ansible_debug, monkeypatch,
                                                          tmp_path):
    """Debug prints module arguments and results whatever no_log says."""
    store.put("site/licence", b"KEY", "blob")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(tmp_path / "k")})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "ANSIBLE_DEBUG" in result["msg"] and plugin.calls == []
    put = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(put, monkeypatch, b"KT")
    result = put.run(task_vars=VARS)
    assert result["failed"] and "ANSIBLE_DEBUG" in result["msg"] and put.calls == []
    assert mem(store).data.keys() == {"site/licence"}
    gate = action("secret_gate", {}).run(task_vars=VARS)
    assert gate["failed"] and "ANSIBLE_DEBUG" in gate["msg"]


@pytest.mark.parametrize("mode, problem", [
    ("0666", "group or other write"), ("0620", "group or other write"),
    ("4755", "setuid"), ("u=rw", "not an octal mode"), (0o666, "group or other write"),
])
def test_secret_file_refuses_a_permissive_mode_before_any_module_call(store, monkeypatch,
                                                                       tmp_path, mode,
                                                                       problem):
    """The get --mode rule, on the controller."""
    store.put("site/licence", b"KEY", "blob")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(tmp_path / "k"),
                                    "mode": mode})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and problem in result["msg"] and plugin.calls == []


# -- the host's scope, on the fixture site: the lookup's check, before any read -------------

SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"


def scoped_store(tmp_path, monkeypatch, ref: str, readable: bool) -> tuple[object, list[str]]:
    """A store deriving `ref` alone, with no scope patch; the second item lists every read,
    and a read of a store that is not `readable` raises."""
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    s = build_store(tmp_path / "site", slots=(derived(ref, "blob", "stop"),),
                    entities={"host": None, "service": None, "account": None, "person": None})
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None, **kw: s)
    reads: list[str] = []
    get = mem(s).get

    def read(r):
        reads.append(str(r))
        if not readable:
            raise AssertionError(f"{r} was read")
        return get(r)

    monkeypatch.setattr(mem(s), "get", read)
    return s, reads


@pytest.mark.parametrize("ref, host, delegate", [
    ("host/hv1/ssh-host-key", "jump", None),
    # a delegated write lands on the delegate: its scope, not the task host's
    ("host/store/ssh-host-key", "hv1", "jump"),
])
def test_secret_file_refuses_a_ref_outside_the_hosts_scope(tmp_path, monkeypatch, ref, host,
                                                           delegate):
    _s, reads = scoped_store(tmp_path, monkeypatch, ref, readable=False)
    plugin = action("secret_file", {"ref": ref, "dest": str(tmp_path / "k")})
    plugin._task.delegate_to = delegate
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars={"fundament_site_dir": str(SITES / "example"),
                                   "inventory_hostname": host})
    assert result["failed"] and result["msg"] == (
        f"secret_file: {ref}: not a slot of jump; a slot is looked up only for the host it "
        "derives for (its own, its services', its command accounts')")
    assert reads == [] and plugin.calls == []


def test_secret_file_delivers_a_containers_host_key_on_its_node(tmp_path, monkeypatch):
    """The node places the slot key of a container it creates: a ref of its scope."""
    s, reads = scoped_store(tmp_path, monkeypatch, "host/store/ssh-host-key", readable=True)
    s.put("host/store/ssh-host-key", b"GUEST-KEY", "blob")
    dest = tmp_path / "ssh_host_ed25519_key"
    plugin = action("secret_file", {"ref": "host/store/ssh-host-key", "dest": str(dest),
                                    "mode": "0600"})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars={"fundament_site_dir": str(SITES / "example"),
                                   "inventory_hostname": "hv1"})
    assert not result.get("failed"), result
    assert dest.read_bytes() == b"GUEST-KEY" and reads == ["host/store/ssh-host-key"]


# -- site_params: a site role's secrets in its params ---------------------------------------


def test_site_params_appends_the_secrets_unsafe_and_only_on_the_host(store, monkeypatch, tmp_path):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    monkeypatch.setattr(secret_store, "scope_refusal", lambda *_: None)
    store.put("service/idp/admin-password", b"{{ 7 * 7 }}")
    src = tmp_path / "example.site.kiosk.yml"
    src.write_text("kiosk_url: !unsafe 'x'\n")
    (tmp_path / "example.site.kiosk.refs.json").write_text(
        '{"kiosk_token": "service/idp/admin-password"}')
    dest = tmp_path / "params.yml"
    plugin = action("site_params", {"src": str(src), "dest": str(dest)})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert not result.get("failed"), result
    assert dest.read_text() == "kiosk_url: !unsafe 'x'\nkiosk_token: !unsafe '{{ 7 * 7 }}'\n"
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o600
    assert result["_ansible_no_log"] is True and "7 * 7" not in repr(result)
    assert "7 * 7" not in src.read_text()


def test_site_params_resolves_a_persons_map_login_by_login(store, monkeypatch, tmp_path):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    monkeypatch.setattr(secret_store, "scope_refusal", lambda *_: None)
    store.put("service/idp/admin-password", b"one")
    store.put("site/licence", b"two")
    src = tmp_path / "example.site.samba.yml"
    src.write_text("{}\n")
    (tmp_path / "example.site.samba.refs.json").write_text(json.dumps({"samba_passwords": {
        "alice": "service/idp/admin-password", "bob": "site/licence"}}))
    dest = tmp_path / "params.yml"
    plugin = action("site_params", {"src": str(src), "dest": str(dest)})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert not result.get("failed"), result
    assert dest.read_text() == ("samba_passwords:\n  !unsafe 'alice': !unsafe 'one'\n"
                                "  !unsafe 'bob': !unsafe 'two'\n")


def test_site_params_refuses_a_ref_outside_the_hosts_scope(store, monkeypatch, tmp_path):
    src = tmp_path / "r.yml"
    src.write_text("{}\n")
    (tmp_path / "r.refs.json").write_text('{"x_token": "host/h9/other"}')
    plugin = action("site_params", {"src": str(src), "dest": str(tmp_path / "p")})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "host/h9/other" in result["msg"] and plugin.calls == []

"""The secret plugins of fundament.core on an in-memory store: no bytes in any result."""

from __future__ import annotations

import base64
import os
import stat
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from secret_fakes import SLOTS, build_store, derived

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


@pytest.fixture
def store(tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    s = build_store(tmp_path / "site")
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None: s)
    # The fake store's refs belong to no model host; the host scope is tested on the real
    # fixture site in test_projection_trust.py.
    monkeypatch.setattr(secret_store, "scope_refusal", lambda variables, ref: None)
    return s


VARS = {"fundament_site_dir": "/sites/example"}


def mem(store):
    return store.providers["memory"]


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


def test_secret_file_on_differ(store, monkeypatch, tmp_path):
    store.put("site/licence", b"NEW", "blob")
    dest = tmp_path / "pool.key"
    dest.write_bytes(b"OLD")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest)})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "on_differ=fail" in result["msg"]
    assert dest.read_bytes() == b"OLD" and len(plugin.calls) == 1
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest),
                                    "on_differ": "replace"})
    run_modules(plugin, monkeypatch)
    assert plugin.run(task_vars=VARS)["changed"]
    assert dest.read_bytes() == b"NEW"


def test_secret_file_check_mode_writes_nothing(store, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY", "blob")
    dest = tmp_path / "pool.key"
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest)}, check_mode=True)
    run_modules(plugin, monkeypatch)
    assert plugin.run(task_vars=VARS)["changed"] and not dest.exists()
    assert len(plugin.calls) == 1


def test_the_module_marks_content_no_log():
    from ansible_collections.fundament.core.plugins.modules.secret_file import MODULE_ARGS

    assert MODULE_ARGS["content"]["no_log"] is True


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
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None: s)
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


def test_secret_gate_refuses_an_underived_ref(store):
    result = action("secret_gate", {"slots": ["site/nothing"]}).run(task_vars=VARS)
    assert result["failed"] and "no slot derives site/nothing" in result["msg"]


def test_secret_gate_with_an_empty_list_gates_nothing(store):
    """Ruling 5: a list is exactly the run's slots; an empty run set is no slot, never
    every slot (absent is every slot, for callers outside the converge)."""
    result = action("secret_gate", {"slots": []}).run(task_vars=VARS)
    assert not result.get("failed") and result["changed"] is False
    assert result["generated"] == {} and result["to_mint"] == [] and result["disabled"] == []
    assert mem(store).data == {}


def test_secret_gate_takes_only_the_listed_slots(store):
    result = action("secret_gate", {"slots": ["host/h1/ssh-host-key"]}).run(task_vars=VARS)
    assert not result.get("failed")
    assert set(result["generated"]) == {"host/h1/ssh-host-key"}
    assert set(mem(store).data) == {"host/h1/ssh-host-key"}


def test_arguments_are_validated_from_documentation(store):
    from ansible.errors import AnsibleActionFail

    with pytest.raises(AnsibleActionFail, match="colour"):
        action("secret_init", {"ref": "host/h1/ssh-host-key", "colour": "red"}).run(
            task_vars=VARS)
    with pytest.raises(AnsibleActionFail, match="ref"):
        action("secret_put", {"src": "/x"}).run(task_vars=VARS)


def test_missing_site_variable(store):
    result = action("secret_init", {"ref": "host/h1/ssh-host-key"}).run(task_vars={})
    assert result["failed"] and "fundament_site_dir" in result["msg"]


@pytest.mark.parametrize("kind, name", [
    ("lookup", "secret"), ("module", "secret_file"), ("module", "secret_init"),
    ("module", "secret_put"), ("module", "secret_gate"),
])
def test_ansible_doc_renders(kind, name, tmp_path):
    import subprocess
    import sys

    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"),
           "ANSIBLE_HOME": str(tmp_path), "ANSIBLE_LOCAL_TEMP": str(tmp_path / "tmp"),
           # No bytecode in the collection: the host kit's tests read every file in it.
           "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([str(Path(sys.executable).parent / "ansible-doc"), "-t", kind,
                        f"fundament.core.{name}"], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "OPTIONS" in r.stdout and "[WARNING]" not in r.stderr


def test_module_invocations_are_no_log_whatever_the_task_says(store, monkeypatch, tmp_path):
    """Review finding 10: core sets _ansible_no_log from the task, not from the action."""
    store.put("site/licence", b"KEY", "blob")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(tmp_path / "k")})
    run_modules(plugin, monkeypatch)
    plugin.run(task_vars=VARS)
    assert plugin.no_log == [True, True]
    put = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(put, monkeypatch, b"KT")
    put.run(task_vars=VARS)
    assert put.no_log == [True, True]


def test_secret_put_fails_loudly_when_src_is_not_removed(store, monkeypatch):
    plugin = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(plugin, monkeypatch, b"KT", remove_fails=True)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "/root/a.keytab" in result["msg"]
    assert "remove it by hand" in result["msg"]
    assert mem(store).data["account/svc-a/keytab"] == b"KT"


@pytest.mark.parametrize("committed", [True, False])
def test_secret_put_after_not_pushed(store, monkeypatch, committed):
    from fundament_secrets import NotPushed

    def put(ref, data, kind=None, *, replace=False):
        raise NotPushed("push failed", committed=committed)

    monkeypatch.setattr(store, "put", put)
    plugin = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/root/a.keytab"})
    slurp_fake(plugin, monkeypatch, b"KT")
    result = plugin.run(task_vars=VARS)
    modules = [m for m, _ in plugin.calls]
    if committed:
        assert not result.get("failed") and result["changed"]
        assert result["push_pending"] is True and "pending" in result["warnings"][0]
        assert modules == ["ansible.builtin.slurp", "ansible.builtin.file"]
    else:
        assert result["failed"] and "kept on the target" in result["msg"]
        assert modules == ["ansible.builtin.slurp"]


def replace_store(tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    s = build_store(tmp_path / "replace", slots=[
        *SLOTS, derived("account/svc-b/keytab", "blob", "mint", replace=True)])
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None: s)
    return s


def test_secret_put_reports_an_identical_replace_unchanged(tmp_path, monkeypatch):
    s = replace_store(tmp_path, monkeypatch)
    s.put("account/svc-b/keytab", b"KT")
    plugin = action("secret_put", {"ref": "account/svc-b/keytab", "src": "/r", "replace": True})
    slurp_fake(plugin, monkeypatch, b"KT")
    assert plugin.run(task_vars=VARS)["changed"] is False


def test_secret_put_replace_only_where_the_slot_declares_it(store, tmp_path, monkeypatch):
    """Review finding 3: replace from a play needs the slot's `replace`; nothing is read."""
    store.put("account/svc-a/keytab", b"OLD")
    plugin = action("secret_put", {"ref": "account/svc-a/keytab", "src": "/r", "replace": True})
    slurp_fake(plugin, monkeypatch, b"NEW")
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "does not declare replace" in result["msg"]
    assert plugin.calls == [] and mem(store).data["account/svc-a/keytab"] == b"OLD"
    s = replace_store(tmp_path, monkeypatch)
    s.put("account/svc-b/keytab", b"OLD")
    plugin = action("secret_put", {"ref": "account/svc-b/keytab", "src": "/r", "replace": True})
    slurp_fake(plugin, monkeypatch, b"NEW")
    assert plugin.run(task_vars=VARS)["changed"] is True
    assert mem(s).data["account/svc-b/keytab"] == b"NEW"


@pytest.mark.parametrize("ref, rule", [
    ("host/h1/bmc-login", "gate is stop; a play writes only a mint slot"),
    ("service/idp/admin-password", "gate is generate"),
    ("site/anything", "no slot derives this ref"),
])
def test_secret_put_writes_only_a_mint_slot(store, monkeypatch, ref, rule):
    """Review finding 3: a stop slot is the operator's import, never a play's."""
    plugin = action("secret_put", {"ref": ref, "src": "/root/v"})
    slurp_fake(plugin, monkeypatch, b'{"a": "b"}')
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and rule in result["msg"]
    assert plugin.calls == [] and mem(store).data == {}


def test_lookup_refuses_a_kind_on_a_ref_no_slot_derives(lookup, store):
    """Review finding 16: a slotless blob is not read as text, or as anything."""
    from ansible.errors import AnsibleLookupError

    store.put("site/blob", b"line\n", "blob")
    for kind in ("text", None):
        with pytest.raises(AnsibleLookupError, match="no slot derives this ref"):
            lookup.run(["site/blob"], VARS, **({"kind": kind} if kind else {}))


def test_secret_init_refuses_a_ref_no_slot_derives(store):
    store.put("site/token", b"t", "text")
    result = action("secret_init", {"ref": "site/token"}).run(task_vars=VARS)
    assert result["failed"] and "no slot derives this ref" in result["msg"]


@pytest.fixture
def real_view_store(tmp_path, monkeypatch):
    """The model's own registration (`fundament_model.secret_site`) over the fixture site."""
    import shutil

    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store
    from secret_fakes import MemoryProvider

    from fundament_model import load_site
    from fundament_secrets import Store, load_view

    site = tmp_path / "example"
    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example", site)
    with (site / "site.yml").open("a") as handle:
        handle.write("secrets: {type: git-crypt}\n")
    view = load_view(site)
    assert view.slots and "site/api-token" not in {d.ref for d in view.slots}
    s = Store(view, {"git-crypt": MemoryProvider(type_="git-crypt")})
    monkeypatch.setattr(secret_store, "open_store", lambda directory, public_root=None: s)
    monkeypatch.setattr(secret_store, "_site", lambda directory: load_site(site))
    return s


def test_the_real_view_refuses_a_ref_no_slot_derives(real_view_store, lookup, monkeypatch):
    """Review finding 6: for a ref the model derives no slot for, secret_put,
    secret_init and the lookup refuse with the rule, never a kind or generator to name
    instead."""
    from ansible.errors import AnsibleLookupError

    put = action("secret_put", {"ref": "site/api-token", "src": "/root/t"})
    slurp_fake(put, monkeypatch, b"t0k")
    result = put.run(task_vars=VARS)
    assert result["failed"] and "no slot derives this ref" in result["msg"]
    result = action("secret_init", {"ref": "site/api-token"}).run(task_vars=VARS)
    assert result["failed"] and "no slot derives this ref" in result["msg"]
    # The lookup refuses it earlier: no host derives it (decision 46, ruling 3).
    with pytest.raises(AnsibleLookupError, match="not a slot of hv1"):
        lookup.run(["site/api-token"], {**VARS, "inventory_hostname": "hv1"}, kind="text")
    assert real_view_store.providers["git-crypt"].data == {}


# One valid value per kind, for the stop slots an operator imports.
IMPORTED = {"text": b"x", "blob": b"x", "record": b'{"user": "x"}',
            "hash": b"$5$saltsalt$" + b"A" * 43}


def test_the_real_view_accepts_its_derived_refs(real_view_store, lookup):
    """A ref the model derives goes through: secret_init fills a generate slot, the gate
    generates the rest once the stop slots are imported and lists the mint slots, and the
    lookup reads a derived value back."""
    data = real_view_store.providers["git-crypt"].data
    result = action("secret_init", {"ref": "host/hv1/zfs-key-tank"}).run(task_vars=VARS)
    assert result["changed"] and "host/hv1/zfs-key-tank" in data
    real_view_store.put("site/provider/dns-host/token", b"t0k")
    for d in real_view_store.view.slots:  # the operator imports every other stop slot
        if d.slot.gate == "stop" and d.slot.required and d.ref not in data:
            real_view_store.put(d.ref, IMPORTED[d.slot.kind])
    result = action("secret_gate", {}).run(task_vars=VARS)
    assert not result.get("failed"), result
    assert {"host/desk1/disk-passphrase", "site/backup/offsite/password"} & set(
        result["generated"]) == {"site/backup/offsite/password"}  # desk1's is a pointer
    assert "site/disk-passphrase" in result["generated"]
    # The person certificates are minted by the people unit; the automation keys are
    # optional slots and never listed.
    assert set(result["to_mint"]) == {"account/svc-desktops/keytab",
                                      "site/provider/certs/account",
                                      "person/alice/certificate", "person/bob/certificate"}
    # A lookup reads a slot derived for the task's host, and only that.
    on_jump = {**VARS, "inventory_hostname": "jump"}
    assert lookup.run(["service/wiki/admin-password"], on_jump) == [
        real_view_store.get("service/wiki/admin-password")]
    with pytest.raises(Exception, match="not a slot of jump"):
        lookup.run(["site/provider/dns-host/token"], on_jump)


def test_module_temp_file_is_unique_prefixed_and_cleaned(tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.modules import secret_file

    dest = tmp_path / "pool.key"
    stale = tmp_path / ".pool.key.fundament-tmp"
    stale.write_text("left by a killed run")
    secret_file.write_atomic(str(dest), b"one")
    assert dest.read_bytes() == b"one"
    seen = []
    real_replace = os.replace

    def fail(src, dst):
        seen.append(Path(src).name)
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        secret_file.write_atomic(str(dest), b"two")
    monkeypatch.setattr(os, "replace", real_replace)
    assert seen[0].startswith(".fundament-pool.key.") and len(seen[0]) > len(".fundament-pool.key.")
    assert sorted(p.name for p in tmp_path.iterdir()) == [stale.name, "pool.key"]
    assert dest.read_bytes() == b"one"


# -- review 1: debug mode and the keyed digest ------------------------------------------


@pytest.fixture
def ansible_debug(monkeypatch):
    from ansible import constants as C

    monkeypatch.setattr(C, "DEFAULT_DEBUG", True)


def test_ansible_debug_refuses_secret_file_and_secret_put(store, ansible_debug, monkeypatch,
                                                          tmp_path):
    """Review finding 5: debug prints module arguments and results whatever no_log says."""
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


def test_ansible_debug_refuses_the_lookup(lookup, store, ansible_debug):
    from ansible.errors import AnsibleLookupError

    store.put("host/h1/bmc-login", b'{"a": "b"}')
    with pytest.raises(AnsibleLookupError, match="ANSIBLE_DEBUG"):
        lookup.run(["host/h1/bmc-login"], VARS)


def test_the_target_gets_only_a_nonce_and_returns_its_own_digest(store, monkeypatch,
                                                                   tmp_path):
    """Review findings 17 and round 2 finding 5: nothing derived from the store's value goes
    to a target that does not hold it; the controller compares."""
    import hashlib
    import hmac

    store.put("site/licence", b"guessable", "blob")
    dest = tmp_path / "pool.key"
    dest.write_bytes(b"other")
    sent = []
    for _ in range(2):
        plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest)})
        run_modules(plugin, monkeypatch)
        assert plugin.run(task_vars=VARS)["failed"]  # on_differ=fail keeps the file
        assert len(plugin.calls) == 1
        sent.append(plugin.calls[0][1])
    assert [set(args) for args in sent] == [{"dest", "step", "nonce"}] * 2
    assert sent[0]["nonce"] != sent[1]["nonce"]
    for args in sent:
        keyed = hmac.new(bytes.fromhex(args["nonce"]), b"guessable", hashlib.sha256)
        assert keyed.hexdigest() not in repr(args)
        assert hashlib.sha256(b"guessable").hexdigest() not in repr(args)
    assert dest.read_bytes() == b"other"


def test_the_module_returns_the_digest_of_its_own_file(tmp_path):
    from ansible_collections.fundament.core.plugins.modules import secret_file

    dest = tmp_path / "k"
    nonce = "00" * 32
    absent = secret_file.run(FakeModule({"dest": str(dest), "nonce": nonce}))
    assert absent["present"] is False and absent["digest"] is None
    dest.write_bytes(b"KEY")
    present = secret_file.run(FakeModule({"dest": str(dest), "nonce": nonce}))
    assert present["digest"] == secret_file.keyed_digest(nonce, b"KEY")
    assert present["changed"] is False and dest.read_bytes() == b"KEY"


# -- review 2: secret_file's mode and slotless refs ------------------------------------


@pytest.mark.parametrize("mode, problem", [
    ("0666", "group or other write"), ("0620", "group or other write"),
    ("4755", "setuid"), ("u=rw", "not an octal mode"), (0o666, "group or other write"),
])
def test_secret_file_refuses_a_permissive_mode_before_any_module_call(store, monkeypatch,
                                                                       tmp_path, mode,
                                                                       problem):
    """Review 2 finding 10: the get --mode rule (decision 15), on the controller."""
    store.put("site/licence", b"KEY", "blob")
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(tmp_path / "k"),
                                    "mode": mode})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and problem in result["msg"] and plugin.calls == []


def test_secret_file_warns_on_a_world_readable_mode(store, monkeypatch, tmp_path):
    store.put("site/licence", b"KEY", "blob")
    dest = tmp_path / "k"
    plugin = action("secret_file", {"ref": "site/licence", "dest": str(dest), "mode": 0o644})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["changed"] and not result.get("failed")
    assert result["warnings"] == ["secret_file: mode 0644 lets every local user read the file"]
    assert stat.S_IMODE(os.stat(dest).st_mode) == 0o644


def test_secret_file_refuses_a_ref_no_slot_derives(store, monkeypatch, tmp_path):
    """Review 2 finding 11: the lookup refused it, secret_file delivered it as a blob."""
    store.put("site/pool-key", b"PUT-BEFORE-ITS-SLOT", "blob")
    plugin = action("secret_file", {"ref": "site/pool-key", "dest": str(tmp_path / "k")})
    run_modules(plugin, monkeypatch)
    result = plugin.run(task_vars=VARS)
    assert result["failed"] and "no slot derives this ref" in result["msg"]
    assert plugin.calls == [] and not (tmp_path / "k").exists()

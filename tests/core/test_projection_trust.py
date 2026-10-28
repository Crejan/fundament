"""Decision 46, ruling 3: only the projection's own secret lookups are trusted, and a lookup
renders a slot only for the host it derives for.

The guiding review's `q1-param` reproduction: a site class param holding the lookup of the
root automation key, and one holding a pipe lookup. Load side: refused. Plugin side: a
hand-built Inventory carrying it (the model's check never ran) stays data. Nothing under
test is patched.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge.ansible_cfg import child_env, write_config
from fundament_cli.converge.release import collection_root
from fundament_model import Inventory, ModelError, load_site
from fundament_model.inventory import inventory, lookup_expression

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
ROOT_KEY = "{{ lookup('fundament.core.secret', 'site/automation-key') }}"
PIPE = "{{ lookup('pipe', 'id') }}"


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


def test_q1_param_is_refused_at_load(tmp_path):
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    host = next(h for h, v in inventory(load_site(site)).hosts.items()
                if any(r["role"] == "fundament.core.host_kit"
                       for r in v.get("fundament_roles", [])))
    cls = load_site(site).hosts[host].classes[0]
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault(cls, {}).setdefault("params", {}).update({
        "fundament.core.host_kit.host_kit_uv_url": ROOT_KEY,
        "fundament.core.host_kit.host_kit_python_version": PIPE})
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError) as caught:
        load_site(site)
    for option in ("host_kit_uv_url", "host_kit_python_version"):
        assert any(f"param fundament.core.host_kit.{option}: the value is a lookup "
                   "expression" in p for p in caught.value.problems), caught.value.problems


def variables(inv: Inventory) -> dict[tuple[str, str], object]:
    from ansible_collections.fundament.core.plugins.inventory.site import host_variables

    return {(h, k): v for h, k, v in host_variables(inv)}


def hand_built(become_ref: str | None, recorded: str | None = "host/h1/become-password",
               ) -> Inventory:
    h1 = {"ansible_host": "192.0.2.10", "host_kit_uv_url": ROOT_KEY,
          "host_kit_python_version": PIPE, "nested": {"a": [ROOT_KEY]}}
    if become_ref is not None:
        h1["ansible_become_password"] = lookup_expression(become_ref)
    h2 = {"ansible_host": "192.0.2.11", "ansible_become_password":
          lookup_expression("host/h2/become-password")}  # the shape, not recorded
    return Inventory(hosts={"h1": h1, "h2": h2}, groups={}, all_vars={}, unreachable={},
                     lookups={"h1": {"ansible_become_password": recorded}} if recorded else {})


def test_only_the_recorded_lookup_is_trusted():
    from ansible.template import is_trusted_as_template

    seen = variables(hand_built("host/h1/become-password"))
    trusted = sorted(key for key, value in seen.items() if is_trusted_as_template(value))
    assert trusted == [("h1", "ansible_become_password")]
    assert seen[("h1", "host_kit_uv_url")] == ROOT_KEY  # data, untouched


def test_a_lookup_shaped_param_in_a_hand_built_inventory_stays_data():
    from ansible.template import is_trusted_as_template

    seen = variables(hand_built(None, recorded=None))
    assert not any(is_trusted_as_template(v) for v in seen.values())


def test_a_recorded_lookup_holding_another_ref_fails_the_parse():
    from ansible.errors import AnsibleParserError

    with pytest.raises(AnsibleParserError, match="recorded a lookup of host/h1/become-password "
                                                 "but wrote another value"):
        variables(hand_built("site/automation-key"))
    with pytest.raises(AnsibleParserError):
        variables(hand_built("host/h1/become-password "))  # never normalised


PROBE = '''
import json, sys
from ansible.plugins.loader import init_plugin_loader
from ansible import constants as C
init_plugin_loader(C.COLLECTIONS_PATHS)
from ansible.inventory.manager import InventoryManager
from ansible.parsing.dataloader import DataLoader
from ansible.template import is_trusted_as_template
im = InventoryManager(DataLoader(), sources=[sys.argv[1]])
out = []
for host in im.get_hosts():
    for key, value in host.vars.items():
        if is_trusted_as_template(value):
            out.append([host.name, key, value])
print(json.dumps(out))
'''


def test_the_parse_under_the_runners_configuration_trusts_the_become_lookup_only(tmp_path):
    site = SITES / "example-two"
    assert inventory(load_site(site)).lookups == {
        "lab1": {"ansible_become_password": "host/lab1/become-password"}}
    run = tmp_path / "run"
    run.mkdir()
    write_config(run, run, collection_root(), "/usr/bin/ssh")
    source = run / "site.fundament.yml"
    source.write_text(json.dumps({"plugin": "fundament.core.site", "site": str(site)}))
    env = child_env(os.environ, run)
    env["PYTHONPATH"] = os.pathsep.join(str(p) for p in sys.path if p)
    r = subprocess.run([sys.executable, "-c", PROBE, str(source)], env=env, cwd=run,
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    assert json.loads(r.stdout.strip().splitlines()[-1]) == [
        ["lab1", "ansible_become_password",
         "{{ lookup('fundament.core.secret', 'host/lab1/become-password') }}"]]


@pytest.fixture
def lookup():
    from ansible.plugins.loader import lookup_loader

    return lookup_loader.get("fundament.core.secret")


@pytest.mark.parametrize("ref", ["site/automation-key", "host/hv1/ssh-host-key",
                                 "service/directory/admin-password", "person/alice/certificate"])
def test_the_lookup_refuses_a_slot_of_another_entity_before_the_store(lookup, ref):
    from ansible.errors import AnsibleLookupError

    host_vars = {"fundament_site_dir": str(SITES / "example"), "inventory_hostname": "jump"}
    with pytest.raises(AnsibleLookupError, match=f"secret: {ref}: not a slot of jump; a slot "
                                                 "is looked up only for the host it derives"):
        lookup.run([ref], host_vars)
    with pytest.raises(AnsibleLookupError, match="not a slot of jump"):
        lookup.run([ref], host_vars, exists=True)


@pytest.mark.parametrize("host_vars, rule", [
    ({}, "no inventory_hostname"),
    ({"inventory_hostname": "ghost"}, "ghost is not a model host"),
])
def test_the_lookup_needs_a_model_host(lookup, host_vars, rule):
    from ansible.errors import AnsibleLookupError

    with pytest.raises(AnsibleLookupError, match=rule):
        lookup.run(["host/jump/ssh-host-key"],
                   {"fundament_site_dir": str(SITES / "example"), **host_vars})


def test_a_slot_of_the_host_passes_the_scope(lookup):
    """In scope, the lookup goes on to the store; the fixture has none configured here, so
    the failure is the store's, never the scope's."""
    from ansible.errors import AnsibleLookupError

    host_vars = {"fundament_site_dir": str(SITES / "example"), "inventory_hostname": "jump"}
    with pytest.raises(AnsibleLookupError) as caught:
        lookup.run(["service/wiki/admin-password"], host_vars)
    assert "not a slot of" not in str(caught.value)


def test_a_param_on_one_host_naming_another_hosts_slot_is_refused(tmp_path, lookup):
    """Decision 47 B4: a role param on jump naming hv1's slot is refused at load, and the
    same ref looked up for jump is refused naming host and ref."""
    from ansible.errors import AnsibleLookupError

    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    cls = load_site(site).hosts["jump"].classes[0]
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault(cls, {}).setdefault("params", {})[
        "fundament.core.host_kit.host_kit_uv_url"] = lookup_expression("host/hv1/zfs-key-tank")
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError, match="host_kit_uv_url: the value is a lookup expression"):
        load_site(site)
    with pytest.raises(AnsibleLookupError, match="host/hv1/zfs-key-tank: not a slot of jump"):
        lookup.run(["host/hv1/zfs-key-tank"], {"fundament_site_dir": str(SITES / "example"),
                                               "inventory_hostname": "jump"})


def test_a_refused_lookup_never_opens_the_store(lookup, monkeypatch):
    """Decision 47 B2: the refusal names host and ref before any store access. The store
    factory, not the unit, is replaced by a tripwire."""
    from ansible.errors import AnsibleLookupError
    from ansible_collections.fundament.core.plugins.plugin_utils import secret_store

    opened = []
    monkeypatch.setattr(secret_store, "open_store",
                        lambda *a, **k: opened.append(a) or pytest.fail("store opened"))
    host_vars = {"fundament_site_dir": str(SITES / "example"), "inventory_hostname": "jump"}
    for ref in ("site/automation-key", "host/hv1/ssh-host-key"):
        with pytest.raises(AnsibleLookupError, match=f"{ref}: not a slot of jump"):
            lookup.run(["host/jump/ssh-host-key", ref], host_vars)
    assert opened == []


@pytest.mark.parametrize("key, value", [
    ("ansible_user", "x$(id)"), ("ansible_user", 'r" -oProxyCommand=x'),
    ("ansible_user", "robot\n"), ("ansible_host", "192.0.2.1 -oX"),
    ("ansible_host", "host.example"), ("ansible_connection", "local"),
    ("ansible_become_method", "su"), ("ansible_ssh_extra_args", "-oProxyCommand=x"),
    ("proxmox_vmid", "1; id"),
])
def test_the_plugin_rechecks_every_connection_variable(key, value):
    """Review L2: the writer re-checks what Ansible's ssh plugin puts into its argv,
    on a hand-built Inventory the model's load check never saw."""
    from ansible.errors import AnsibleParserError

    inv = Inventory(hosts={"h1": {"ansible_host": "192.0.2.10", "ansible_user": "robot",
                                  key: value}},
                    groups={}, all_vars={}, unreachable={})
    with pytest.raises(AnsibleParserError, match=f"h1 {key}: .*unchecked"):
        variables(inv)


@pytest.mark.parametrize("fixture", ["example", "example-two"])
def test_the_projection_passes_its_own_recheck(fixture):
    seen = variables(inventory(load_site(SITES / fixture)))
    assert seen

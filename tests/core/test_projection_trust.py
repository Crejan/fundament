"""Only the projection's own secret lookups are trusted, and a lookup
renders a slot only for the host it derives for.

The guiding review's `q1-param` reproduction: a site class param holding the lookup of the
root automation key, and one holding a pipe lookup. Load side: refused. Plugin side: a
hand-built Inventory carrying it (the model's check never ran) stays data. Nothing under
test is patched.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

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
                if any(r["role"] == "fundament.linux.host_kit"
                       for r in v.get("fundament_roles", [])))
    cls = load_site(site).hosts[host].classes[0]
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault(cls, {}).setdefault("params", {}).update({
        "fundament.linux.host_kit.host_kit_uv_bin": ROOT_KEY,
        "fundament.linux.host_kit.host_kit_textfile_dir": PIPE})
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError) as caught:
        load_site(site)
    for option in ("host_kit_uv_bin", "host_kit_textfile_dir"):
        assert any(f"param fundament.linux.host_kit.{option}: the value is a lookup "
                   "expression" in p for p in caught.value.problems), caught.value.problems


def variables(inv: Inventory) -> dict[tuple[str, str], object]:
    from ansible_collections.fundament.core.plugins.inventory.site import host_variables

    return {(h, k): v for h, k, v in host_variables(inv)}


def hand_built(become_ref: str | None, recorded: str | None = "host/h1/become-password",
               ) -> Inventory:
    h1 = {"ansible_host": "192.0.2.10", "host_kit_uv_bin": ROOT_KEY,
          "host_kit_textfile_dir": PIPE, "nested": {"a": [ROOT_KEY]}}
    if become_ref is not None:
        h1["ansible_become_password"] = lookup_expression(become_ref)
    h2 = {"ansible_host": "192.0.2.11", "h2_param": lookup_expression("host/h2/x")}
    return Inventory(hosts={"h1": h1, "h2": h2}, groups={}, all_vars={}, unreachable={},
                     lookups={"h1": {"ansible_become_password": recorded}} if recorded else {})


def test_only_the_recorded_lookup_is_trusted():
    from ansible.template import is_trusted_as_template

    seen = variables(hand_built("host/h1/become-password"))
    trusted = sorted(key for key, value in seen.items() if is_trusted_as_template(value))
    assert trusted == [("h1", "ansible_become_password")]
    assert seen[("h1", "host_kit_uv_bin")] == ROOT_KEY  # data, untouched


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


def test_a_param_on_one_host_naming_another_hosts_slot_is_refused(tmp_path, lookup):
    """A role param on jump naming hv1's slot is refused at load, and the
    same ref looked up for jump is refused naming host and ref."""
    from ansible.errors import AnsibleLookupError

    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    cls = load_site(site).hosts["jump"].classes[0]
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault(cls, {}).setdefault("params", {})[
        "fundament.linux.host_kit.host_kit_uv_bin"] = lookup_expression("host/hv1/zfs-key-tank")
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError, match="host_kit_uv_bin: the value is a lookup expression"):
        load_site(site)
    with pytest.raises(AnsibleLookupError, match="host/hv1/zfs-key-tank: not a slot of jump"):
        lookup.run(["host/hv1/zfs-key-tank"], {"fundament_site_dir": str(SITES / "example"),
                                               "inventory_hostname": "jump"})


@pytest.mark.parametrize("fixture", ["example", "example-two"])
def test_the_projection_passes_its_own_recheck(fixture):
    seen = variables(inventory(load_site(SITES / fixture)))
    assert seen

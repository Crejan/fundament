"""What the child templates (converge runner fixes, ruling 1; review finding 1): run vars
written by the runner load untrusted, so a template in a site value stays its literal text
through the play's `apply` expression; the inventory plugin sets the site path as data.

In-process with ansible's own loader and templar, as the review's reproduction did: a live
play binds a port this sandbox refuses (the live test in tests/cli covers it unsandboxed).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge import targets as T
from fundament_model import load_site
from fundament_model.inventory import inventory
from fundament_model.profile_table import RoleEntry

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
EVIL = "{{ lookup('pipe', 'echo PWNED') }}"
APPLY = "{{ item.tags + [item.phase, item.role] }}"


def converge_apply() -> str:
    """The apply expression converge.yml carries, read from the playbook itself."""
    play = yaml.safe_load((ROOT / "collections" / "ansible_collections" / "fundament" /
                           "core" / "playbooks" / "converge.yml").read_text())
    exprs = {p["tasks"][-1]["ansible.builtin.include_role"]["apply"]["tags"]
             for p in play[1:]}
    assert exprs == {APPLY}
    return APPLY


@pytest.fixture
def loaded(tmp_path):
    """fundament_run with a template tag (a RoleEntry built directly: the catalogue
    refuses that tag at load), written by write_run_files, loaded by load_extra_vars."""
    from ansible import context
    from ansible.module_utils.common.collections import ImmutableDict
    from ansible.parsing.dataloader import DataLoader
    from ansible.utils.vars import load_extra_vars

    site = load_site(EXAMPLE)
    inv = inventory(site)
    chosen = T.targets(site, inv, ["anchor1"])
    roles = T.tier_roles(site, inv)
    tier = next(t for t, es in roles.items() if es)
    roles[tier] = (*roles[tier], RoleEntry("example.site.evil", "os", ("drivers", EVIL)))
    variables = T.run_vars(EXAMPLE, EXAMPLE, "c0ffee", "rid", chosen, roles, T.tiers(inv, chosen),
                           ("host/anchor1/ssh-host-key", "site/\U0001F600"),
                           T.site_role_sources(site, EXAMPLE), tmp_path / "site-params")
    T.write_run_files(tmp_path, EXAMPLE, variables, chosen)
    previous = context.CLIARGS
    load_extra_vars.extra_vars = None  # it caches on the function
    try:
        context.CLIARGS = ImmutableDict(extra_vars=(f"@{tmp_path / 'run.yml'}",))
        loader = DataLoader()
        extra = load_extra_vars(loader)
    finally:
        load_extra_vars.extra_vars = None
        context.CLIARGS = previous
    return {"variables": variables, "extra": extra, "loader": loader, "tier": tier}


def leaves(value, path=()):
    if isinstance(value, dict):
        for k, v in value.items():
            yield path + (k,), k
            yield from leaves(v, path + (k,))
    elif isinstance(value, list):
        for n, v in enumerate(value):
            yield from leaves(v, path + (n,))
    else:
        yield path, value


def test_run_vars_load_equal_and_untrusted(loaded):
    from ansible.template import is_trusted_as_template

    extra = loaded["extra"]
    assert extra == loaded["variables"]
    trusted = [p for p, v in leaves(extra["fundament_run"]) if is_trusted_as_template(v)]
    assert trusted == []


def test_a_template_tag_stays_literal_through_apply(loaded):
    from ansible.template import Templar, trust_as_template

    extra, loader, tier = loaded["extra"], loaded["loader"], loaded["tier"]
    templar = Templar(loader=loader, variables=extra)
    items = templar.template(trust_as_template("{{ fundament_run.tier_roles." + tier + " }}"))
    [item] = [i for i in items if i["role"] == "example.site.evil"]
    rendered = Templar(loader=loader, variables={**extra, "item": item}).template(
        trust_as_template(converge_apply()))
    assert list(rendered) == ["drivers", EVIL, "os", "example.site.evil"]
    assert "PWNED" not in rendered
    hosts = templar.template(trust_as_template("{{ fundament_run.tiers.shared }}"))
    assert list(hosts) == ["anchor1"]  # play hosts still render from the run's lists


def test_the_inventory_site_path_is_data(tmp_path):
    """The source is loaded trusted as a template; the plugin sets the path as data."""
    from ansible.inventory.data import InventoryData
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import is_trusted_as_template
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.inventory import site as plugin

    site_dir = tmp_path.resolve() / "p{{ 1 }}" / "example"  # the name is the directory
    shutil.copytree(EXAMPLE, site_dir)
    run = tmp_path / "run"
    run.mkdir()
    source = run / "site.fundament.yml"
    source.write_text(T.json.dumps({"plugin": plugin.InventoryModule.NAME,
                                    "site": str(site_dir)}) + "\n")
    plugin._LOADED.clear()
    module = plugin.InventoryModule()
    data = InventoryData()
    try:
        module.parse(data, DataLoader(), str(source))
    finally:
        plugin._LOADED.clear()
    value = data.groups["all"].vars[plugin.SITE_VAR]
    assert value == str(site_dir) and not is_trusted_as_template(value)

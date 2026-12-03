"""What the child templates: run vars
written by the runner load untrusted, so a template in a site value stays its literal text
through the play's `apply` expression; the inventory plugin sets the site path as data.

In-process with ansible's own loader and templar, as the review's reproduction did: a live
play binds a port this sandbox refuses (the live test in tests/cli covers it unsandboxed).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from fundament_cli.converge import targets as T
from fundament_model import load_site
from fundament_model.inventory import inventory
from fundament_model.profile_table import RoleEntry

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
EVIL = "{{ lookup('pipe', 'echo PWNED') }}"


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
                           ("host/anchor1/ssh-host-key", "site/\U0001F600"), {},
                           [list(chosen.hosts)],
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



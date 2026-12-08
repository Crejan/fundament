"""The inventory plugin fundament.core.site under the runner's configuration.

`ansible-inventory --list` reads no play and binds no port, so it runs here.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fundament_cli.converge.ansible_cfg import child_env, write_config
from fundament_cli.converge.release import collection_root
from fundament_model import load_site
from fundament_model.inventory import PROJECTED, inventory

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
EXAMPLE = SITES / "example"


def source(run: Path, site: object, name: str = "site.fundament.yml") -> Path:
    path = run / name
    path.write_text(f"plugin: fundament.core.site\nsite: {site}\n")
    return path


@pytest.fixture
def run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    write_config(run, run, collection_root(), "/usr/bin/ssh")
    return run


def listing(run: Path, *sources: Path) -> subprocess.CompletedProcess:
    args = [a for s in sources for a in ("-i", str(s))]
    return subprocess.run([sys.executable, "-I", "-m", "ansible", "inventory", "--list",
                           *args], env=child_env(os.environ, run), cwd=run,
                          capture_output=True, text=True, timeout=120)


def plain(value):
    if isinstance(value, dict):
        if set(value) == {"__ansible_unsafe"}:
            return value["__ansible_unsafe"]
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


# Every fixture site: a binding a site fills and another leaves empty is only seen where filled.
@pytest.mark.parametrize("fixture", sorted(p.name for p in SITES.iterdir() if p.is_dir()))
def test_the_listing_equals_the_projection_plus_the_site_dir(run, fixture):
    site_dir = str(SITES / fixture)
    source(run, site_dir)
    r = listing(run)
    assert r.returncode == 0, r.stderr
    out = plain(json.loads(r.stdout))
    inv = inventory(load_site(site_dir))
    hostvars = out["_meta"]["hostvars"]
    assert set(hostvars) == set(inv.hosts)
    for host, variables in inv.hosts.items():
        # ansible_local: Ansible's one fact variable with inject_facts_as_vars off.
        assert hostvars[host] == {**inv.all_vars, **variables, "ansible_local": {},
                                  "fundament_site_dir": site_dir}, host
    for group, members in inv.groups.items():
        assert sorted(out.get(group, {}).get("hosts", [])) == list(members), group


def test_the_plugin_projects_only_projected_variables(run):
    """Fixed names come from PROJECTED; the rest are role inputs under their own names,
    each one a key of fundament_params, plus the all-group defaults and the site dir."""
    source(run, EXAMPLE)
    r = listing(run)
    assert r.returncode == 0, r.stderr
    inv = inventory(load_site(EXAMPLE))
    for host, variables in plain(json.loads(r.stdout))["_meta"]["hostvars"].items():
        params = {k.rpartition(".")[2] for k in variables.get("fundament_params", {})}
        extra = set(variables) - PROJECTED - params - set(inv.all_vars) - {
            "fundament_site_dir", "ansible_local"}
        assert extra == set(), (host, extra)


@pytest.mark.parametrize("site, rule", [
    ("relative/site", "must be an absolute path"),
    (f"{EXAMPLE}/../example", "must be an absolute path without '..'"),
])
def test_a_relative_site_is_refused(run, site, rule):
    source(run, site)
    r = listing(run)
    assert r.returncode != 0 and rule in r.stderr


def test_a_symlinked_site_is_refused(run, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(EXAMPLE)
    source(run, link)
    r = listing(run)
    assert r.returncode != 0 and "is not its real path" in r.stderr


@pytest.mark.parametrize("name", ["host_vars", "group_vars"])
def test_vars_directories_beside_the_source_are_refused(run, name):
    (run / name).mkdir()
    (run / name / "all.yml").write_text("ansible_host: 198.51.100.1\n")
    source(run, EXAMPLE)
    r = listing(run)
    assert r.returncode != 0 and f"{name} exists beside the source" in r.stderr


def test_a_second_source_is_refused(run, tmp_path):
    other = tmp_path / "other"
    shutil.copytree(EXAMPLE, other)
    first = source(run, EXAMPLE)
    second = source(run, other.resolve(), "second.fundament.yml")
    r = listing(run, first, second)
    assert r.returncode != 0 and "a second inventory source in one run" in r.stderr


def test_a_source_of_another_name_is_not_read(run):
    plain_yaml = run / "hosts.yml"
    plain_yaml.write_text("all:\n  hosts:\n    planted: {}\n")
    r = listing(run, plain_yaml)
    assert r.returncode != 0 and "planted" not in r.stdout


def test_a_model_error_lists_every_problem(run, tmp_path):
    broken = tmp_path / "example"
    shutil.copytree(EXAMPLE, broken)
    for name in ("bad1", "bad2"):
        (broken / "hosts" / f"{name}.yml").write_text("kind: bogus\n")
    source(run, broken.resolve())
    r = listing(run)
    assert r.returncode != 0 and "the model does not load" in r.stderr
    assert "bad1" in r.stderr and "bad2" in r.stderr


def test_a_site_roles_per_person_secret_parses_as_its_refs(run, tmp_path):
    """The first real converge died here, a `Lookup` inside a site role's `persons:`
    param. The projection is JSON with no `Lookup` anywhere, the secret appears as the ref form
    the runner writes beside the role's params and never under the option's name, and the
    plugin's parse path takes it."""
    from site_role_secrets import SAMBA, persons_secret_site

    site_dir = persons_secret_site(tmp_path / "example-two").resolve()
    inv = inventory(load_site(site_dir))
    assert "Lookup" not in json.dumps(inv.hosts)
    source(run, site_dir)
    r = listing(run)
    assert r.returncode == 0, r.stderr
    assert "Lookup" not in r.stdout
    store = plain(json.loads(r.stdout))["_meta"]["hostvars"]["store"]
    assert store["fundament_params"][f"{SAMBA}.samba_passwords"] == {
        "secret": {"carol": "person/carol/smb-password/smbfiles",
                   "dave": "person/dave/smb-password/smbfiles"}, "level": "binding"}
    assert "samba_passwords" not in store
    assert store == {**inv.all_vars, **inv.hosts["store"], "ansible_local": {},
                     "fundament_site_dir": str(site_dir)}

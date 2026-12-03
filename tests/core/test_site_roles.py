"""Site roles run on their host: the contract and the traps of the design
note's test list, each named after what it holds. No play runs here except the live test,
which `ansible-playbook` cannot start in the sandbox and which skips by name there."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import home_guard
import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

from fundament_cli.converge import cli, release, targets
from fundament_model import ModelError, load_site, load_site_info, site_role_problems
from fundament_model.bindings import Lookup
from fundament_model.inventory import inventory
from fundament_model.profile_table import params_for
from fundament_model.site_roles import tree_problems

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "linux" / "roles"
        / "site_role")
ROLES = Path("collections", "ansible_collections", "example", "site", "roles")
RUN_TASK, CHECK_TASK = "Run the role", "Run the role in check mode"


@pytest.fixture
def copy(tmp_path):
    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root)
    return root


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _role(root: Path, short: str = "realtime") -> Path:
    return root / ROLES / short


def _tasks() -> dict[str, dict]:
    """The role's tasks by name, blocks' children included, as Ansible loads them."""
    out: dict[str, dict] = {}

    def walk(tasks):
        for task in tasks:
            out[task["name"]] = task
            for key in ("block", "rescue", "always"):
                walk(task.get(key, []))

    walk(DataLoader().load_from_file(str(ROLE / "tasks" / "main.yml"), trusted_as_template=True))
    return out


def _holds(condition, **variables) -> bool:
    return Templar(loader=DataLoader(), variables=variables).evaluate_conditional(condition)


# 1
def test_a_site_role_name_never_reaches_include_role():
    site = load_site(EXAMPLE)
    inv = inventory(site)
    roles = targets.tier_roles(site, inv)
    chosen = targets.targets(site, inv, [])
    sources = targets.site_role_sources(site, EXAMPLE)
    rows = targets.run_vars(EXAMPLE, EXAMPLE, "c", "r", chosen, roles, targets.tiers(inv, chosen),
                            (), {}, [[]], sources, Path("params"))[targets.RUN_VAR]["tier_roles"]
    mixed = [row for tier in rows.values() for row in tier]
    assert {r["role"] for r in mixed} >= {"fundament.linux.base", "example.site.realtime"}
    runs = {r["run"] for r in mixed}
    assert release.role_refusals(runs, ROOT / "collections") == []
    assert not any(run.startswith("example.") for run in runs)
    [row] = [r for r in mixed if r["role"] == "example.site.realtime"]
    assert row["run"] == targets.SITE_ROLE
    assert Path(row["source"]) == _role(EXAMPLE)
    # A defect that marks a site role as a product role still stops at the release check.
    [refusal] = release.role_refusals(["example.site.realtime"], ROOT / "collections")
    assert "namespace example is not in the release" in refusal


# 3
def test_params_arrive_typed_and_unrendered(copy, tmp_path):
    from ansible import context
    from ansible.module_utils.common.collections import ImmutableDict
    from ansible.utils.vars import load_extra_vars

    spec = yaml.safe_load((_role(copy) / "meta" / "argument_specs.yml").read_text())
    spec["argument_specs"]["main"]["options"].update({
        "realtime_count": {"type": "int", "default": 7},
        "realtime_flag": {"type": "bool", "default": True},
        "realtime_text": {"type": "str", "default": "{{ 7 * 7 }}"},
        "realtime_map": {"type": "dict", "default": {
            "{{ 1 + 1 }}": {"text": "{{ 8 * 8 }}", "count": 3, "none": None}}}})
    (_role(copy) / "meta" / "argument_specs.yml").write_text(yaml.safe_dump(spec))
    site = load_site(copy)
    run = tmp_path / "run"
    targets.write_site_params(run, site, ["hv1"])
    path = run / targets.SITE_PARAMS / "hv1" / "example.site.realtime.yml"
    previous = context.CLIARGS
    load_extra_vars.extra_vars = None  # it caches on the function
    try:
        context.CLIARGS = ImmutableDict(extra_vars=(f"@{path}",))
        extra = load_extra_vars(DataLoader())
    finally:
        context.CLIARGS = previous
        load_extra_vars.extra_vars = None
    assert "realtime_count" in extra and "realtime.realtime_count" not in extra
    rendered = Templar(loader=DataLoader(), variables={}).template(extra)
    assert rendered["realtime_count"] == 7 and isinstance(rendered["realtime_count"], int)
    assert rendered["realtime_flag"] is True
    assert rendered["realtime_text"] == "{{ 7 * 7 }}"
    assert rendered["realtime_map"] == {"{{ 1 + 1 }}": {"text": "{{ 8 * 8 }}", "count": 3,
                                                        "none": None}}
    # Plain in the file: ansible-core before 2.19 reads an int under !unsafe as a string.
    text = path.read_text()
    assert "realtime_count: 7\n" in text and "realtime_flag: true\n" in text
    assert "!unsafe 'count': 3\n" in text  # a key is tagged too, the value plain
    assert not (run / targets.SITE_PARAMS / "hv1" / "fundament.linux.base.yml").exists()


# 4
BOMB = "a: &a [x, x, x, x, x, x, x, x, x]\n" + "".join(
    f"{chr(98 + n)}: &{chr(98 + n)} [{', '.join([f'*{chr(97 + n)}'] * 9)}]\n" for n in range(8))


@pytest.mark.parametrize("rel, text, problem", [
    ("realtime/library/x.py", "", "not part of a site role"),
    ("realtime/filter_plugins/x.py", "", "not part of a site role"),
    ("realtime/meta/main.yml", "dependencies: [x]\n", "key dependencies"),
    ("realtime/tasks/x.yml", "- include_role: {name: other}\n", "include_role in a site role"),
    ("realtime/tasks/x.yml", BOMB, "expands to more than"),
])
def test_the_tree_check_refuses_by_path_and_content(copy, rel, text, problem):
    _write(copy / ROLES / rel, text)
    problems = site_role_problems(copy)
    assert any(problem in p for p in problems), problems


def test_a_dot_directory_under_the_site_roles_is_not_a_role(copy):
    for rel in (ROLES / ".claude" / ".cc-writes", ROLES / "realtime" / ".cache",
                ROLES.parent / ".x"):
        (copy / rel).mkdir(parents=True)
    _write(_role(copy) / "tasks" / ".swp", "")
    before = tree_problems(copy / "collections")
    assert before == [], before
    (copy / ROLES / "Bad Name").mkdir()
    assert any("Bad Name" in p and "more than letters" in p
               for p in tree_problems(copy / "collections"))


def test_the_tree_check_requires_an_argument_spec(copy):
    (_role(copy, "site_diag") / "meta" / "argument_specs.yml").unlink()
    assert any("no meta/argument_specs.yml" in p for p in tree_problems(copy / "collections"))


# 5
@pytest.mark.parametrize("name, option, problem", [
    ("fundament.site.lectern", "lectern_x", "lies in the product's namespace fundament"),
    ("ansible.site.lectern", "lectern_x", "lies in the product's namespace ansible"),
    ("legacy.site.lectern", "lectern_x", "lies in the product's namespace legacy"),
    ("community.site.lectern", "lectern_x", "lies in the product's namespace community"),
    ("example.site.base", "base_x", "has the short name of the product role fundament.linux.base"),
    ("example.site.host_kit_x", "host_kit_x_y",
     "lies in the prefix of the product role fundament.linux.host_kit"),
    ("example.site.site_role_x", "site_role_x_source",
     "lies in the prefix of the product role fundament.linux.site_role"),
    ("example.site.role", "role_names", "would set a connection, product or magic variable"),
    ("example.site.role", "role_uuid", "would set a connection, product or magic variable"),
])
def test_the_load_refuses_a_name_on_the_product(copy, name, option, problem):
    namespace, collection, short = name.split(".")
    _write(copy / "collections" / "ansible_collections" / namespace / collection / "roles" / short
           / "meta" / "argument_specs.yml",
           yaml.safe_dump({"argument_specs": {"main": {"options": {
               option: {"type": "str", "default": ""}}}}}))
    with pytest.raises(ModelError) as caught:
        load_site(copy)
    assert any(problem in p for p in caught.value.problems), caught.value.problems


def _desk_is_a_kiosk(copy) -> Any:
    host = copy / "hosts" / "desk1.yml"
    host.write_text(host.read_text().replace("classes: [laptop]", "classes: [laptop, kiosk]"))
    return load_site(copy)


def test_a_site_role_takes_its_binding_and_its_class_secret(copy, tmp_path):
    site = _desk_is_a_kiosk(copy)
    values = params_for(site, "desk1")
    assert values["example.site.kiosk.kiosk_base_fqdn"].value == "desk1.office.example.org"
    assert values["example.site.kiosk.kiosk_token"].value == Lookup("host/desk1/kiosk-token")
    targets.write_site_params(tmp_path, site, ["desk1"])
    params = tmp_path / targets.SITE_PARAMS / "desk1" / "example.site.kiosk.yml"
    assert "kiosk-token" not in params.read_text()  # the store gates in the child, later
    assert "kiosk_base_fqdn: !unsafe 'desk1.office.example.org'" in params.read_text()
    assert json.loads(targets.secret_refs_path(params).read_text()) == {
        "kiosk_token": "host/desk1/kiosk-token"}


def test_a_secret_no_slot_of_the_host_holds_is_refused(copy):
    classes = copy / "catalogue" / "classes.yml"
    classes.write_text(classes.read_text().replace("key: kiosk-token", "key: other"))
    with pytest.raises(ModelError, match="kiosk_token takes the secret kiosk-token"):
        _desk_is_a_kiosk(copy)


def test_no_level_sets_a_secret_option(copy):
    table = copy / "catalogue" / "profiles.yml"
    table.write_text(table.read_text().replace(
        "classes:\n", "classes:\n  kiosk: {params: {example.site.kiosk.kiosk_token: x}}\n"))
    with pytest.raises(ModelError, match="kiosk_token is bound"):
        load_site(copy)


def test_the_load_refuses_a_roles_yml_by_name(copy):
    _write(copy / "catalogue" / "roles.yml", "{}\n")
    with pytest.raises(ModelError, match="roles.yml: a site's role declarations are read from"):
        load_site(copy)


def test_the_catalogue_marks_a_site_role_from_its_layer():
    roles = load_site(EXAMPLE).catalogue.roles
    assert roles["example.site.realtime"].site and not roles["fundament.linux.base"].site


# 6
@pytest.mark.parametrize("task", [RUN_TASK, CHECK_TASK])
@pytest.mark.parametrize("stdout, changed", [
    ("TASK [x]\nok: changed=1\n\nPLAY RECAP *****\nh : ok=1 changed=0 unreachable=0\n", False),
    ("PLAY RECAP ***\nh : ok=1 changed=1\n\nPLAY RECAP ***\nh : ok=2 changed=0 failed=0\n", False),
    ("PLAY RECAP ***\nh : ok=1 changed=0\n\nPLAY RECAP ***\nh : ok=2 changed=2 failed=0\n", True),
    ("PLAY RECAP ***\nh : ok=2 changed=10 failed=0\n", True),
    ("ERROR! the play did not start changed=1\n", False),
])
def test_changed_comes_from_the_recap(task, stdout, changed):
    condition = _tasks()[task]["changed_when"]
    assert _holds(condition, site_role_run={"stdout": stdout}) is changed


# 9
def test_a_surface_problem_refuses_the_converge_and_leaves_the_load(copy):
    assert site_role_problems(EXAMPLE) == []
    _write(_role(copy) / "tasks" / "main.yml", "- ansible.builtin.shell: id\n")
    _write(_role(copy) / "library" / "x.py", "")
    site = load_site(copy)  # what the secret CLI and the state report read
    assert load_site_info(copy).name == "example"
    roles = targets.tier_roles(site, inventory(site))
    refusals = cli.role_refusals(site, roles, ROOT / "collections", copy)
    assert any("library/x.py: not part of a site role" in r for r in refusals), refusals
    (_role(copy) / "library" / "x.py").unlink()
    (_role(copy) / "library").rmdir()
    refusals = cli.role_refusals(site, roles, ROOT / "collections", copy)
    assert any("realtime: tasks/main.yml: shell" in r for r in refusals), refusals


# 2
def test_live_site_role_on_a_local_target_with_the_canary(tmp_path):
    """The whole role but its install, outer and inner play on this machine, a local target:
    outside the sandbox only. On one machine a file canary cannot tell host from controller,
    so the canary is the process: what the role's Jinja answers must be the inner run's
    (its ANSIBLE_CONFIG, the stage's) and the outer run's variables must be absent."""
    bin_dir = Path(sys.executable).parent
    source = tmp_path / "role"
    _write(source / "meta" / "argument_specs.yml", yaml.safe_dump({"argument_specs": {"main": {
        "options": {"canary_out": {"type": "str", "required": True},
                    "canary_count": {"type": "int", "required": True},
                    "canary_text": {"type": "str", "required": True}}}}}))
    _write(source / "templates" / "out.j2",
           "config={{ lookup('env', 'ANSIBLE_CONFIG') }}\n"
           "outer={{ fundament_run | default('absent') }}\n"
           "host={{ inventory_hostname }}\n"
           "count={{ canary_count + 1 }}\n"
           "text={{ canary_text }}\n")
    _write(source / "tasks" / "main.yml", yaml.safe_dump([{
        "name": "Write the proof",
        "ansible.builtin.template": {"src": "out.j2", "dest": "{{ canary_out }}", "mode": "0600"},
        "changed_when": True}]))
    out, stage, log = tmp_path / "out", tmp_path / "stage", tmp_path / "inner.log"
    params = tmp_path / "params.yml"
    params.write_text(f"canary_out: !unsafe {out}\ncanary_count: 41\n"
                      "canary_text: !unsafe '{{ 7 * 7 }}'\n")
    # site_params opens the site's store before it reads the refs: a fixture site with a
    # store type, and a role without secret options.
    targets.secret_refs_path(params).write_text("{}")
    site = tmp_path / "example"
    shutil.copytree(EXAMPLE, site)
    with (site / "site.yml").open("a") as handle:
        handle.write("secrets: {type: git-crypt}\n")
    play = tmp_path / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "all", "connection": "local", "gather_facts": False,
        "vars": {"fundament_run": "outer-canary", "site_role_package": {"changed": False},
                 "fundament_site_dir": str(site),
                 "site_role_name": "example.site.canary", "site_role_source": str(source),
                 "site_role_params": str(params), "site_role_stage": str(stage),
                 "site_role_log": str(log)},
        "tasks": [{"ansible.builtin.import_role": {"name": "fundament.linux.site_role"}}]}]))
    # The store opens in the child, whose passwd home only the guard can pin.
    (tmp_path / "home").mkdir()
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
           "HOME": str(tmp_path / "home"),
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"),
           "ANSIBLE_PYTHON_INTERPRETER": sys.executable,
           # site_params sends the params through the module's argument, never a file.
           "ANSIBLE_PIPELINING": "true"}
    done = subprocess.run(
        home_guard.under([
            str(bin_dir / "ansible-playbook"), "-i", "canary-host,", str(play),
            "--start-at-task", "Remove any old stage"]),  # past the install: no apt host
        capture_output=True, text=True, env=env, check=False)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox (no local port)")
    assert done.returncode == 0, done.stdout + done.stderr
    lines = dict(line.split("=", 1) for line in out.read_text().splitlines())
    assert lines == {"config": str(stage / "ansible.cfg"), "outer": "absent",
                     "host": "canary-host", "count": "42", "text": "{{ 7 * 7 }}"}
    assert "changed=1" in done.stdout.rpartition("PLAY RECAP")[2]  # the run step's own count
    assert not stage.exists()
    assert log.stat().st_mode & 0o777 == 0o600

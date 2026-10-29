"""Decision 48, rulings 1 and 2: the role-surface check (`fundament_model.rolesurface`) and
what it holds in the product. The guiding review's H1 reproduction (`r-format`) and H2's
delegation are the first tests: the str.format payload is refused at load and inert in the
role's URL, and no product role delegates.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, load_site
from fundament_model.rolespecs import collect
from fundament_model.rolesurface import EXCEPTIONS, RULES, jinja_hits, surface_problems

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections"
HOST_KIT = COLLECTIONS / "ansible_collections" / "fundament" / "core" / "roles" / "host_kit"
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PAYLOAD = ("https://example.org/uv/{version}/uv-{triple}.tar.gz?e="
           "{version.__class__.__mro__[2].__init_subclass__.__globals__[sys]"
           ".modules[os].environ[FAKE_OPERATOR_TOKEN]}")


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


def _class_param(tmp_path: Path, key: str, value: str) -> Path:
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault("managed", {}).setdefault("params", {})[key] = value
    profiles.write_text(yaml.safe_dump(data))
    return site


def test_h1_the_format_payload_has_no_option_to_land_in(tmp_path):
    site = _class_param(tmp_path, "fundament.core.host_kit.host_kit_uv_url", PAYLOAD)
    with pytest.raises(ModelError, match="role fundament.core.host_kit declares no option "
                                         "host_kit_uv_url"):
        load_site(site)


def test_h1_the_format_payload_as_the_mirror_is_refused_at_load(tmp_path):
    site = _class_param(tmp_path, "fundament.core.host_kit.host_kit_uv_mirror", PAYLOAD)
    with pytest.raises(ModelError, match="host_kit_uv_mirror: .* is not a url"):
        load_site(site)


def test_h1_the_url_expression_reads_nothing_from_the_controller(monkeypatch):
    """Even past the model, the role's URL is concatenation: a format field stays text."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    monkeypatch.setenv("FAKE_OPERATOR_TOKEN", "operator-env-secret")
    loader = DataLoader()
    tasks = loader.load_from_file(str(HOST_KIT / "tasks" / "main.yml"), trusted_as_template=True)
    block = next(t for t in tasks if t.get("name") == "Install the pinned uv")["block"]
    url = next(t for t in block if "ansible.builtin.get_url" in t)["ansible.builtin.get_url"]["url"]
    variables = {**loader.load_from_file(str(HOST_KIT / "vars" / "main.yml")),
                 **loader.load_from_file(str(HOST_KIT / "defaults" / "main.yml")),
                 "host_kit_uv_mirror": PAYLOAD, "host_kit_triple": "x86_64-unknown-linux-gnu"}
    rendered = Templar(loader, variables=variables).template(url)
    assert "operator-env-secret" not in rendered
    assert rendered.startswith(PAYLOAD + "/0.13.5/")


def test_h2_no_product_role_delegates():
    for path in sorted(COLLECTIONS.rglob("*.yml")):
        text = path.read_text()
        assert "delegate_to" not in text and "local_action" not in text, path


def test_the_product_passes_the_check_with_its_named_exceptions():
    assert sorted({k[:4] for k in EXCEPTIONS}) == [
        ("ansible_collections/fundament/core/playbooks/converge.yml", "converge.yml",
         "include", "Apply the roles of the host"),
        ("fundament.core.host_kit", "tasks/env.yml", "shell",
         "Install the wheels of the {{ host_kit_env_name }} environment without resolving"),
        ("fundament.core.host_kit", "tasks/env.yml", "shell",
         "Prove the {{ host_kit_env_name }} build with its own binaries"),
        ("fundament.core.host_kit", "tasks/env.yml", "shell",
         "Sync the {{ host_kit_env_name }} environment from its lock"),
        ("fundament.core.host_kit", "tasks/main.yml", "shell", "Probe the installed uv version"),
        ("fundament.core.host_kit", "tasks/main.yml", "shell", "Prune the uv cache"),
        ("fundament.core.host_kit", "tasks/main.yml", "shell", "Publish the build-info metric")]
    assert len(EXCEPTIONS) == 13  # the include once per tier play
    assert all(reason.strip() for reason in EXCEPTIONS.values())
    collect(COLLECTIONS)  # raises on a problem, and on an exception that matches nothing


def test_the_review_round_role_fails_the_check(tmp_path):
    """The host_kit of 58f8a41: its .format call and its two delegated finds."""
    root = tmp_path / "root"
    role = root / "ansible_collections" / "fundament" / "core" / "roles" / "host_kit"
    shutil.copytree(HOST_KIT, role, ignore=shutil.ignore_patterns("wheels", "__pycache__"))
    main = role / "tasks" / "main.yml"
    main.write_text(main.read_text().replace(
        "{{ (host_kit_uv_mirror or host_kit_uv_upstream) ~ '/' ~ host_kit_uv_version\n"
        "             ~ '/uv-' ~ host_kit_triple ~ '.tar.gz' }}",
        "{{ host_kit_uv_url.format(version=host_kit_uv_version, triple=host_kit_triple) }}"))
    env = role / "tasks" / "env.yml"
    env.write_text(env.read_text().replace(
        "  register: host_kit_env_wheel_files\n",
        "  delegate_to: localhost\n  register: host_kit_env_wheel_files\n"))
    problems = surface_problems(root, role, "fundament.core.host_kit")
    assert any("tasks/main.yml: format-call" in p for p in problems), problems
    assert any("tasks/env.yml: delegate" in p for p in problems), problems
    with pytest.raises(ModelError):
        collect(root)


@pytest.mark.parametrize(("text", "rule"), [
    ("{{ x.format(y) }}", "format-call"),
    ("{{ x.format_map(y) }}", "format-call"),
    ("{{ x['format'](y) }}", "format-call"),
    ("{{ '%s' | format(x) }}", "format-filter"),
    ("{{ '%s' % x }}", "percent"),
    ("{{ x % 2 }}", "percent"),
    ("{{ x.__class__ }}", "dunder"),
    ("{{ x['__class__'] }}", "dunder"),
    ("{{ x | map(attribute='__class__') | list }}", "dunder"),
    ("{{ x | attr('y') }}", "attr"),
    ("{% if x.__class__ %}a{% endif %}", "dunder"),
    ("{{ x is match('a$') }}", "regex-anchor"),
    ("{{ x is search('a$') }}", "regex-anchor"),
    ("{{ x | regex_search('a$') }}", "regex-anchor"),
    ("{{ x ", "lex"),
    ("#jinja2: variable_start_string: '[['\n[[ x ]]", "lex"),
])
def test_each_rule_inside_jinja(text, rule):
    assert rule in {r for r, _ in jinja_hits(text)}, jinja_hits(text)


@pytest.mark.parametrize("text", [
    "{{ x is match('a\\\\Z') }}", "{{ x | map(attribute='path') | list }}",
    "{{ x | regex_replace('/+$', '') }}", "50% of the plain text", "{{ a ~ '/' ~ b }}",
    "{{ (x | default('')).split(' ')[:2] }}"])
def test_what_the_rules_leave(text):
    assert jinja_hits(text) == []


def test_a_conditional_is_lexed_as_an_expression():
    assert jinja_hits("x.__class__", expression=True) == [("dunder", "__class__")]
    assert jinja_hits("x.__class__") == []  # plain template text outside a conditional


def _role(tmp_path: Path, tasks: str, **files: str) -> tuple[Path, Path]:
    root = tmp_path / "root"
    role = root / "ansible_collections" / "ns" / "coll" / "roles" / "r"
    (role / "tasks").mkdir(parents=True)
    (role / "tasks" / "main.yml").write_text(tasks)
    for name, text in files.items():
        path = role / name.replace("__", "/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root, role


@pytest.mark.parametrize(("tasks", "rule"), [
    ("- ansible.builtin.find: {paths: [/x]}\n  delegate_to: localhost\n", "delegate"),
    ("- ansible.builtin.find: {paths: [/x]}\n  delegate_to: localhost\n  connection: local\n",
     "delegate"),
    ("- local_action: {module: ansible.builtin.find, paths: [/x]}\n", "delegate"),
    ("- ansible.builtin.find: {paths: [/x]}\n  run_once: true\n  delegate_to: h\n",
     "delegate"),
    ("- ansible.builtin.set_fact: {a: 1}\n  delegate_facts: true\n", "delegate"),
    ("- ansible.builtin.debug: {msg: '{{ hostvars[\"h\"].x }}'}\n", "hostvars"),
    ("- ansible.builtin.debug: {msg: x}\n  when: hostvars[h].x\n", "hostvars"),
    ("- ansible.builtin.shell: echo hi\n", "shell"),
    ("- shell: echo hi\n", "shell"),
    ("- ansible.builtin.raw: echo hi\n", "shell"),
    ("- ansible.builtin.script: x.sh\n", "shell"),
    ("- ansible.builtin.command: echo hi\n", "shell"),
    ("- ansible.builtin.command: {cmd: echo hi}\n", "shell"),
    ("- name: n\n  when: x.__class__\n  ansible.builtin.debug: {msg: hi}\n", "dunder"),
    ("- ansible.builtin.assert: {that: [\"x is match('a$')\"]}\n", "regex-anchor"),
    ("- {name: '{{ x.__init__ }}', ansible.builtin.debug: {}}\n", "dunder"),
])
def test_each_task_rule(tmp_path, tasks, rule):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(f": {rule}: " in p for p in problems), problems


def test_command_with_argv_and_unsafe_values_pass(tmp_path):
    tasks = ("- ansible.builtin.command: {argv: [ls, '{{ x }}']}\n"
             "- ansible.builtin.command: ls\n  args: {argv: [ls]}\n"
             "- ansible.builtin.debug: {msg: !unsafe '{{ x.__class__ }}'}\n")
    root, role = _role(tmp_path, tasks)
    assert surface_problems(root, role, "ns.coll.r") == []


def test_defaults_vars_meta_and_templates_are_scanned_files_are_not(tmp_path):
    # Written outside /etc/apt by a literal destination: no apt text (decision 53).
    root, role = _role(tmp_path, "- ansible.builtin.template: {src: conf_j2, dest: /etc/x}\n",
                       defaults__main_yml="r_a: \"{{ '%s' % b }}\"\n",
                       vars__main_yml="r_b: '{{ c.format(1) }}'\n",
                       meta__argument_specs_yml="x: '{{ d | attr(\"e\") }}'\n",
                       templates__conf_j2="{{ e.__class__ }}\n",
                       files__shipped_txt="{{ f.__class__ }} % format\n")
    for name in ("defaults/main_yml", "vars/main_yml", "meta/argument_specs_yml"):
        (role / name).rename(role / name.replace("_yml", ".yml"))
    problems = surface_problems(root, role, "ns.coll.r")
    rules = {(p.split(": ")[1], p.split(": ")[2]) for p in problems}
    assert rules == {("defaults/main.yml", "percent"), ("vars/main.yml", "format-call"),
                     ("meta/argument_specs.yml", "attr"), ("templates/conf_j2", "dunder")}


def test_a_playbook_is_scanned(tmp_path):
    root = tmp_path / "root"
    book = root / "ansible_collections" / "ns" / "coll" / "playbooks" / "p.yml"
    book.parent.mkdir(parents=True)
    book.write_text("- hosts: all\n  tasks:\n    - ansible.builtin.shell: id\n")
    assert any(": shell: " in p for p in surface_problems(root, book, None))


def test_an_exception_that_matches_nothing_is_a_problem(tmp_path, monkeypatch):
    from fundament_model import rolesurface

    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n")
    monkeypatch.setitem(rolesurface.EXCEPTIONS,
                        ("ns.coll.r", "tasks/main.yml", "shell", "", "0" * 16,
                         "ansible.builtin.shell"), "x")
    problems = surface_problems(root, role, "ns.coll.r")
    assert problems == ["ns.coll.r: tasks/main.yml: shell: the surface exception for task '' "
                        "matches nothing; delete it or restore the exempted form"]


def test_an_exception_names_its_hit(tmp_path, monkeypatch):
    from fundament_model import rolesurface

    root, role = _role(tmp_path, "- name: t\n  ansible.builtin.shell: id\n")
    digest = rolesurface.task_digest({"name": "t", "ansible.builtin.shell": "id"})
    monkeypatch.setitem(rolesurface.EXCEPTIONS,
                        ("ns.coll.r", "tasks/main.yml", "shell", "t", digest,
                         "ansible.builtin.shell"), "x")
    assert surface_problems(root, role, "ns.coll.r") == []


def test_every_rule_is_described():
    assert set(RULES) == {"lex", "format-call", "format-filter", "percent", "dunder", "attr",
                          "delegate", "shell", "regex-anchor", "hostvars", "vars",
                          "target", "lookup", "computed-call", "connection", "include",
                          "apt-insecure", "vars-file", "args", "validate", "environment"}


@pytest.mark.parametrize("text", [
    "{{ hostvars }}", "{{ hostvars['other'].x }}", "{{ hostvars[name].x }}",
    "{{ hostvars.other }}", "{{ hostvars | dict2items }}", "{{ vars['hostvars'] }}",
    "{{ hostvars[inventory_hostname ~ 'x'] }}", "{{ hostvars[groups.all[0]] }}"])
def test_decision_49_hostvars_other_than_the_own_host_is_refused(text):
    assert "hostvars" in {r for r, _ in jinja_hits(text)}, jinja_hits(text)


def test_decision_49_the_own_hostvars_pass_and_an_exception_lifts_a_hit(tmp_path, monkeypatch):
    from fundament_model import rolesurface

    assert jinja_hits("{{ hostvars[inventory_hostname].x | default(1) }}") == []
    assert [r for r, _ in jinja_hits("{{ x.hostvars }}")] == ["hostvars"]  # review M1
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: '{{ hostvars[h].x }}'}\n")
    assert any(": hostvars: " in p for p in surface_problems(root, role, "ns.coll.r"))
    detail = jinja_hits("{{ hostvars[h].x }}")[0][1]
    digest = rolesurface.task_digest({"ansible.builtin.debug": {"msg": "{{ hostvars[h].x }}"}})
    monkeypatch.setitem(rolesurface.EXCEPTIONS,
                        ("ns.coll.r", "tasks/main.yml", "hostvars", "", digest, detail),
                        "reads the hub's own peer list")
    assert surface_problems(root, role, "ns.coll.r") == []


def _files_dir(tmp_path: Path) -> Path:
    files = tmp_path / "role" / "files" / "wheels"
    files.mkdir(parents=True)
    (files / "b.whl").write_bytes(b"b")
    (files / "a.whl").write_bytes(b"a")
    (files / "c.txt").write_bytes(b"c")
    (files / "d.whl").mkdir()
    return files


def test_controller_files_lists_regular_files_by_pattern(tmp_path):
    from ansible_collections.fundament.core.plugins.action.controller_files import (
        controller_files,
    )

    files = _files_dir(tmp_path)
    roots = [str(tmp_path / "role" / "files")]
    out = controller_files([str(files), str(files.parent / "missing")], ["*.whl"], roots)
    assert out == [{"path": str(files / n), "checksum": hashlib.sha256(n[0].encode())
                    .hexdigest()} for n in ("a.whl", "b.whl")]


@pytest.mark.parametrize(("make", "message"), [
    (lambda files, tmp: str(files) + "/../../../outside", "holds a .. component"),
    (lambda files, tmp: "/etc", "outside the role's files directory and the release root"),
    (lambda files, tmp: str(tmp / "outside"), "outside the role's files directory"),
    (lambda files, tmp: "relative/files", "not an absolute path"),
])
def test_decision_49_a_site_shaped_path_is_refused(tmp_path, make, message):
    from ansible_collections.fundament.core.plugins.action.controller_files import (
        controller_files,
    )

    files = _files_dir(tmp_path)
    (tmp_path / "outside").mkdir()
    with pytest.raises(ValueError, match=message):
        controller_files([make(files, tmp_path)], ["*"], [str(tmp_path / "role" / "files")])


def test_decision_49_links_are_refused(tmp_path):
    from ansible_collections.fundament.core.plugins.action.controller_files import (
        controller_files,
    )

    files = _files_dir(tmp_path)
    roots = [str(tmp_path / "role" / "files")]
    os.symlink(files, tmp_path / "role" / "files" / "alias")
    with pytest.raises(ValueError, match="is a link or no directory"):
        controller_files([str(tmp_path / "role" / "files" / "alias")], ["*.whl"], roots)
    (tmp_path / "secret").write_text("x")
    os.symlink(tmp_path / "secret", files / "e.whl")
    with pytest.raises(ValueError, match="e.whl is a link"):
        controller_files([str(files)], ["*.whl"], roots)
    with pytest.raises(ValueError, match="a file name glob, never a path"):
        controller_files([str(files)], ["../*"], roots)


def test_controller_files_roots_are_the_role_files_and_the_release():
    from ansible_collections.fundament.core.plugins.action.controller_files import release_root

    assert Path(release_root()) == COLLECTIONS.resolve()
    assert (HOST_KIT / "tasks" / "env.yml").read_text().count("{{ host_kit_env_") >= 2
    main = yaml.safe_load((HOST_KIT / "tasks" / "main.yml").read_text())
    build = next(t for t in main if t.get("name") == "Build the core environment")
    for key in ("host_kit_env_manifest", "host_kit_env_wheels"):
        assert build["vars"][key].startswith("{{ role_path }}/files/"), key


def test_controller_files_needs_no_connection():
    from ansible_collections.fundament.core.plugins.action.controller_files import ActionModule

    assert ActionModule._requires_connection is False
    assert ActionModule.TRANSFERS_FILES is False


def test_host_kit_lists_its_controller_files_by_the_action(tmp_path):
    env = yaml.safe_load((HOST_KIT / "tasks" / "env.yml").read_text())
    listed = [t for t in env if "fundament.core.controller_files" in t]
    assert [t["register"] for t in listed] == ["host_kit_env_manifest_files",
                                               "host_kit_env_wheel_files"]
    assert not any("ansible.builtin.find" in t and "delegate_to" in t for t in env)


# Review of fixes 3, M1: another host's variables by every route the reviewer rendered.
@pytest.mark.parametrize(("text", "rule"), [
    ("{{ vars.hostvars['h2'].a }}", "vars"),
    ("{{ vars.hostvars['h2'].a }}", "hostvars"),
    ("{{ vars['host' ~ 'vars']['h2'].a }}", "vars"),
    ("{{ lookup('vars', 'host' ~ 'vars')['h2'].a }}", "vars"),
    ("{{ lookup('ansible.builtin.vars', 'x') }}", "vars"),
    ("{{ query('vars', 'x') }}", "vars"),
    ("{% set inventory_hostname = 'h2' %}{{ hostvars[inventory_hostname].a }}", "target"),
    ("{% for inventory_hostname in ['h2'] %}{{ hostvars[inventory_hostname].a }}{% endfor %}",
     "target"),
    ("{% with inventory_hostname = 'h2' %}{{ hostvars[inventory_hostname].a }}{% endwith %}",
     "target"),
    ("{% macro m(inventory_hostname) %}{{ hostvars[inventory_hostname] }}{% endmacro %}",
     "target"),
    ("{% set hostvars = x %}", "target"),
    ("{{ x['hostvars'] }}", "hostvars"),
    ("{{ lookup('va' ~ 'rs', 'x') }}", "lookup"),
])
def test_m1_another_hosts_vars_in_jinja(text, rule):
    assert rule in {r for r, _ in jinja_hits(text)}, jinja_hits(text)


@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.debug: {msg: '{{ hostvars[inventory_hostname] }}'}\n"
    "  loop: [h2]\n  loop_control: {loop_var: inventory_hostname}\n",
    "- ansible.builtin.debug: {msg: x}\n  loop: [h2]\n  loop_control: {index_var: hostvars}\n",
    "- ansible.builtin.set_fact: {inventory_hostname: h2}\n",
    "- ansible.builtin.set_fact: inventory_hostname=h2\n",
    "- ansible.builtin.debug: {msg: x}\n  vars: {inventory_hostname: h2}\n",
    "- ansible.builtin.debug: {msg: x}\n  register: hostvars\n",
])
def test_m1_another_hosts_vars_by_a_task_assignment(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(": target: " in p for p in problems), problems


def test_m1_defaults_and_vars_never_name_a_magic_variable(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n",
                       defaults__main_yml="inventory_hostname: h2\n",
                       vars__main_yml="ansible_connection: local\n")
    for name in ("defaults/main_yml", "vars/main_yml"):
        (role / name).rename(role / name.replace("_yml", ".yml"))
    problems = surface_problems(root, role, "ns.coll.r")
    assert any("defaults/main.yml: target: " in p for p in problems), problems
    assert any("vars/main.yml: connection: " in p for p in problems), problems


# M2: the shell, the controller and every file Ansible loads as tasks.
@pytest.mark.parametrize(("tasks", "rule"), [
    ("- action: ansible.builtin.shell echo {{ x }}\n", "shell"),
    ("- action: {module: ansible.builtin.shell, cmd: echo}\n", "shell"),
    ("- action: {module: command, argv: [ls]}\n", "shell"),
    ("- local_action: raw id\n", "shell"),
    ("- ansible.builtin.debug: {msg: \"{{ lookup('pipe', 'id') }}\"}\n", "shell"),
    ("- ansible.builtin.debug: {msg: \"{{ query('lines', 'id') }}\"}\n", "shell"),
    ("- ansible.builtin.find: {paths: [/x]}\n  connection: local\n", "connection"),
    ("- ansible.builtin.find: {paths: [/x]}\n  vars: {ansible_connection: local}\n",
     "connection"),
    ("- ansible.builtin.set_fact: {ansible_connection: local}\n", "connection"),
    ("- ansible.builtin.include_tasks: '{{ x }}.yml'\n", "include"),
    ("- ansible.builtin.import_tasks: ../../other/tasks/x.yml\n", "include"),
    ("- ansible.builtin.include_tasks: {file: /etc/x.yml}\n", "include"),
    ("- ansible.builtin.include_role: {name: ns.coll.o, tasks_from: '../x'}\n", "include"),
    ("- ansible.builtin.include_role: {name: ns.coll.o, tasks_from: '{{ x }}'}\n", "include"),
])
def test_m2_task_forms(tmp_path, tasks, rule):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(f": {rule}: " in p for p in problems), problems


@pytest.mark.parametrize("name", ["main.json", "main", "main.yaml", "sub/other.yml"])
def test_m2_every_task_file_form_is_scanned(tmp_path, name):
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n")
    (role / "tasks" / "main.yml").unlink()
    target = role / "tasks" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    body = ('[{"ansible.builtin.shell": "id"}]' if name.endswith(".json")
            else "- ansible.builtin.shell: id\n")
    target.write_text(body)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(f"tasks/{name}: shell: " in p for p in problems), problems


@pytest.mark.parametrize("where", ["files/x.yml", "templates/x.yml", "vars/x.yml"])
def test_m2_an_included_file_inside_the_role_is_scanned_as_tasks(tmp_path, where):
    root, role = _role(tmp_path, f"- ansible.builtin.include_tasks: ../{where}\n")
    (role / where).parent.mkdir(parents=True, exist_ok=True)
    (role / where).write_text("- ansible.builtin.find: {paths: [/x]}\n  delegate_to: h\n")
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(f"{where}: delegate: " in p for p in problems), problems


def test_m2_task_rules_apply_under_vars_and_defaults(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n",
                       vars__tasks_yml="- ansible.builtin.shell: id\n",
                       defaults__main_yml="r_x: {delegate_to: h}\n")
    (role / "vars" / "tasks_yml").rename(role / "vars" / "tasks.yml")
    (role / "defaults" / "main_yml").rename(role / "defaults" / "main.yml")
    problems = surface_problems(root, role, "ns.coll.r")
    assert any("vars/tasks.yml: shell: " in p for p in problems), problems
    assert any("defaults/main.yml: delegate: " in p for p in problems), problems


def test_m2_templates_are_scanned_recursively(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n",
                       templates__deep__er__x_j2="{{ vars.hostvars }}\n")
    problems = surface_problems(root, role, "ns.coll.r")
    assert any("templates/deep/er/x_j2: vars: " in p for p in problems), problems


# L1: a method chosen by a computed name.
@pytest.mark.parametrize("text", ["{{ x[('for' ~ 'mat')](1) }}", "{{ x[name](1) }}",
                                  "{{ x['a' ~ 'b']() }}", "{{ (x)[y](1) }}"])
def test_l1_a_computed_subscript_that_is_called_is_refused(text):
    assert "computed-call" in {r for r, _ in jinja_hits(text)}, jinja_hits(text)


@pytest.mark.parametrize("text", ["{{ x['a'] }}", "{{ x[0](1) }}", "{{ x[y] }}",
                                  "{{ hostvars[inventory_hostname].x }}", "{{ [a](1) }}"])
def test_l1_a_plain_or_uncalled_subscript_passes(text):
    assert "computed-call" not in {r for r, _ in jinja_hits(text)}, jinja_hits(text)


# L3: the object checked is the object read.
def test_l3_controller_files_opens_by_descriptor(tmp_path, monkeypatch):
    from ansible_collections.fundament.core.plugins.action import controller_files as cf

    files = _files_dir(tmp_path)
    calls = []
    real_open = os.open

    def spy(path, flags, *args, **kwargs):
        calls.append((path, flags, kwargs.get("dir_fd")))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", spy)
    cf.controller_files([str(files)], ["*.whl"], [str(tmp_path / "role" / "files")])
    assert calls and all(flags & os.O_NOFOLLOW for _p, flags, _d in calls)
    assert all(d is not None for p, _f, d in calls if p != "/")
    assert not any("/" in str(p) and p != "/" for p, _f, _d in calls)


def test_l3_a_directory_swapped_for_a_link_is_never_followed(tmp_path):
    from ansible_collections.fundament.core.plugins.action.controller_files import (
        controller_files,
    )

    files = _files_dir(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "z.whl").write_bytes(b"z")
    os.rename(files, tmp_path / "moved")
    os.symlink(elsewhere, files)
    with pytest.raises(ValueError, match="is a link or no directory"):
        controller_files([str(files)], ["*.whl"], [str(tmp_path / "role" / "files")])


# Second review pass: sh -c in argv, ansible_* assignments, role names, 6to4.
@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.command: {argv: [sh, -c, 'id']}\n",
    "- ansible.builtin.command: {argv: [/bin/bash, -c, 'id']}\n",
    "- ansible.builtin.command: {argv: [env, sh, -c, 'id']}\n",
    "- ansible.builtin.command: {argv: [/usr/bin/env, -i, A=1, dash, -ec, 'id']}\n",
    "- ansible.builtin.command: {argv: [bash, --norc, -c, 'id']}\n",
    "- ansible.builtin.command:\n    argv: \"{{ ['sh', '-c', 'id'] + x }}\"\n",
    "- ansible.builtin.command: ls\n  args: {argv: [zsh, -c, id]}\n",
])
def test_an_argv_starting_a_shell_on_a_string_is_refused(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(": shell: " in p for p in problems), problems


@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.command: {argv: [ls, -c]}\n",
    "- ansible.builtin.command: {argv: [shellcheck, -c]}\n",
])
def test_an_argv_that_is_no_shell_string_passes(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    assert surface_problems(root, role, "ns.coll.r") == []


def test_host_kits_wrappers_are_the_named_exceptions():
    from fundament_model import rolesurface

    root = COLLECTIONS
    problems_without = []
    saved = dict(rolesurface.EXCEPTIONS)
    try:
        rolesurface.EXCEPTIONS.clear()
        problems_without = surface_problems(root, HOST_KIT, "fundament.core.host_kit")
    finally:
        rolesurface.EXCEPTIONS.update(saved)
    shells = sorted({p.split(": ")[1] for p in problems_without if ": shell: " in p})
    assert shells == ["tasks/env.yml", "tasks/main.yml"]
    assert all(": shell: " in p for p in problems_without), problems_without


@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.debug: {msg: x}\n  vars: {ansible_host: 192.0.2.9}\n",
    "- ansible.builtin.debug: {msg: x}\n  vars: {ansible_ssh_common_args: -oProxyCommand=x}\n",
    "- ansible.builtin.set_fact: {ansible_python_interpreter: /tmp/x}\n",
    "- ansible.builtin.set_fact: ansible_become=true\n",
    "- block: [{ansible.builtin.debug: {msg: x}}]\n  vars: {ansible_user: root}\n",
])
def test_any_ansible_variable_set_by_role_code_is_refused(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(": connection: " in p for p in problems), problems


def test_any_ansible_variable_in_defaults_or_vars_is_refused(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.debug: {msg: hi}\n",
                       defaults__main_yml="ansible_host: 192.0.2.9\n",
                       vars__main_yml="ansible_ssh_common_args: -oX=y\n")
    for name in ("defaults/main_yml", "vars/main_yml"):
        (role / name).rename(role / name.replace("_yml", ".yml"))
    problems = surface_problems(root, role, "ns.coll.r")
    assert any("defaults/main.yml: connection: " in p for p in problems), problems
    assert any("vars/main.yml: connection: " in p for p in problems), problems


@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.include_role: {name: '{{ x }}'}\n",
    "- ansible.builtin.import_role: {name: [a]}\n",
    "- include_role: {tasks_from: main}\n",
    "- ansible.builtin.include_role: '{{ x }}'\n",
])
def test_a_role_included_by_a_templated_or_non_literal_name_is_refused(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(": include: " in p for p in problems), problems


def test_a_role_included_by_its_literal_name_passes(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.include_role: {name: ns.coll.o}\n")
    assert surface_problems(root, role, "ns.coll.r") == []


# Third review pass: an exception lifts one construct in one task, nothing else.
def _host_kit_copy(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "root"
    role = root / "ansible_collections" / "fundament" / "core" / "roles" / "host_kit"
    shutil.copytree(HOST_KIT, role, ignore=shutil.ignore_patterns("wheels", "__pycache__"))
    return root, role


@pytest.mark.parametrize("added", [
    "- name: Added\n  ansible.builtin.shell: id\n",
    "- name: Added\n  ansible.builtin.debug: {msg: \"{{ lookup('pipe', 'id') }}\"}\n",
    "- name: Added\n  ansible.builtin.command: id\n",
    "- name: Added\n  ansible.builtin.command:\n    argv: [sh, -c, '{{ host_kit_uv_mirror }}']\n",
    # the exempted task's name with another form is still a hit
    "- name: Sync the {{ host_kit_env_name }} environment from its lock\n"
    "  ansible.builtin.command:\n    argv: [sh, -c, id]\n",
])
def test_an_addition_to_an_exempted_file_is_refused(tmp_path, added):
    root, role = _host_kit_copy(tmp_path)
    env = role / "tasks" / "env.yml"
    env.write_text(env.read_text() + "\n" + added)
    problems = surface_problems(root, role, "fundament.core.host_kit")
    assert any("tasks/env.yml: shell: " in p and "matches nothing" not in p
               for p in problems), problems


def test_an_edit_to_the_exempted_script_is_refused(tmp_path):
    root, role = _host_kit_copy(tmp_path)
    env = role / "tasks" / "env.yml"
    text = env.read_text()
    assert text.count("'umask 022 && exec \"$0\" \"$@\"'") == 2
    env.write_text(text.replace("'umask 022 && exec \"$0\" \"$@\"'",
                                "'umask 022 && exec \"$0\" \"$@\"; id'", 1))
    problems = surface_problems(root, role, "fundament.core.host_kit")
    assert any("tasks/env.yml: shell: " in p and "; id" in p for p in problems), problems
    assert any("matches nothing; delete it or restore the exempted form" in p
               for p in problems), problems
    main = role / "tasks" / "main.yml"
    main.write_text(main.read_text().replace("      - prune\n", "      - prune\n      - --x\n"))
    problems = surface_problems(root, role, "fundament.core.host_kit")
    assert any("tasks/main.yml: shell: " in p and "--x" in p for p in problems), problems


def test_the_include_exception_is_the_one_construct(tmp_path):
    root = tmp_path / "root"
    book = root / "ansible_collections" / "fundament" / "core" / "playbooks" / "converge.yml"
    book.parent.mkdir(parents=True)
    source = (COLLECTIONS / "ansible_collections" / "fundament" / "core" / "playbooks"
              / "converge.yml").read_text()
    book.write_text(source)
    assert surface_problems(root, book, None) == []
    book.write_text(source.replace('name: "{{ item.role }}"', 'name: "{{ item.other }}"', 1))
    problems = surface_problems(root, book, None)
    assert any(": include: " in p and "item.other" in p for p in problems), problems


# The extended shell scan.
@pytest.mark.parametrize("argv", [
    ["bash", "-o", "pipefail", "-c", "id"], ["bash", "-O", "extglob", "-c", "id"],
    ["bash", "--rcfile", "f", "-c", "id"], ["busybox", "sh", "-c", "id"],
    ["sudo", "-u", "root", "sh", "-c", "id"], ["doas", "sh", "-c", "id"],
    ["nice", "-n", "5", "bash", "-c", "id"], ["ionice", "-c", "3", "sh", "-c", "id"],
    ["timeout", "5", "sh", "-c", "id"], ["flock", "/run/l", "sh", "-c", "id"],
    ["nohup", "sh", "-c", "id"], ["setsid", "sh", "-c", "id"],
    ["stdbuf", "-oL", "sh", "-c", "id"], ["chrt", "-f", "1", "sh", "-c", "id"],
    ["xargs", "sh", "-c", "id"], ["env", "-u", "X", "sh", "-c", "id"],
    ["env", "-i", "A=1", "sh", "-c", "id"], ["env", "-S", "sh -c id"],
    ["su", "-c", "id", "root"], ["su", "root", "-c", "id"], ["runuser", "-u", "x", "-c", "id"],
    ["su", "--command=id"], ["python3", "-c", "print(1)"], ["python3.14", "-Ic", "1"],
    ["perl", "-e", "1"], ["ruby", "-e", "1"], ["node", "-e", "1"], ["node", "--eval", "1"],
    ["/usr/bin/awk", "BEGIN{system(\"id\")}"], ["sh", "-ec", "id"],
])
def test_the_shell_scan_sees_through_options_wrappers_and_interpreters(argv):
    from fundament_model.rolesurface import shell_argv

    assert shell_argv(argv), argv


@pytest.mark.parametrize("argv", [
    ["ls", "-c"], ["python3", "-m", "pip"], ["uv", "sync", "--locked"],
    ["python3", "script.py", "-c"], ["systemctl", "show"], ["sudo", "systemctl", "restart"],
    ["timeout", "5", "ls"], ["/usr/local/bin/uv", "--version"]])
def test_the_shell_scan_leaves_programs_and_scripts(argv):
    from fundament_model.rolesurface import shell_argv

    assert not shell_argv(argv), argv


@pytest.mark.parametrize("tasks", [
    "- ansible.builtin.command:\n    argv: '{{ r_argv }}'\n",
    "- ansible.builtin.command:\n    argv: \"{{ ['ls'] + r_more }}\"\n",
    "- ansible.builtin.command: ls\n  args: {argv: '{{ r_argv }}'}\n",
])
def test_an_argv_that_is_no_literal_list_is_refused(tmp_path, tasks):
    root, role = _role(tmp_path, tasks)
    problems = surface_problems(root, role, "ns.coll.r")
    assert any(": shell: " in p for p in problems), problems


# Fourth review pass: the whole task is the key; any shell is a shell.
@pytest.mark.parametrize(("anchor", "added"), [
    ("- name: Prune the uv cache\n", "  vars: {host_kit_uv_bin: '-c'}\n"),
    ('    UV_NO_PROGRESS: "1"\n  changed_when: false\n',  # into the task's own environment
     "    BASH_ENV: /tmp/x\n    ENV: /tmp/x\n"),
    ("- name: Prune the uv cache\n", "  become_exe: /tmp/evil\n"),
])
def test_a_changed_exempted_task_no_longer_matches(tmp_path, anchor, added):
    root, role = _host_kit_copy(tmp_path)
    main = role / "tasks" / "main.yml"
    text = main.read_text()
    assert text.count(anchor) == 1
    if anchor.startswith("- name"):
        main.write_text(text.replace(anchor, anchor + added))
    else:
        main.write_text(text.replace(anchor, anchor.split("\n")[0] + "\n" + added
                                     + "  changed_when: false\n"))
    problems = surface_problems(root, role, "fundament.core.host_kit")
    assert any("tasks/main.yml: shell: " in p and "Prune the uv cache" in p and "digest" in p
               for p in problems), problems
    assert any("Prune the uv cache' matches nothing" in p for p in problems), problems


def test_the_digest_sees_merge_keys_and_aliases():
    from fundament_model.rolesurface import _Loader, task_digest

    plain = yaml.load("{name: t, a: 1, b: 2}", Loader=_Loader)
    merged = yaml.load("x: &x {a: 1}\nt: {<<: *x, name: t, b: 2}", Loader=_Loader)["t"]
    assert task_digest(plain) == task_digest(merged)
    assert task_digest(plain) != task_digest({**plain, "vars": {"y": 1}})


@pytest.mark.parametrize("argv", [
    ["sh"], ["sh", "-s"], ["bash", "/dev/stdin"], ["sh", "file.sh"], ["/bin/dash", "x"],
    ["{{ my_shell }}", "-c", "x"], ["sudo", "{{ prog }}"],
    ["find", "/", "-exec", "sh", "-c", "id", ";"], ["find", ".", "-execdir", "bash", "{}", ";"],
    ["find", ".", "-ok", "sh", ";"], ["ssh", "h", "cmd"], ["watch", "ls"],
    ["uv", "run", "sh", "-c", "id"], ["uv", "run", "--with", "x", "bash"], ["uvx", "sh"],
    ["nice", "su"], ["runuser", "-u", "x", "id"],
])
def test_any_shell_or_templated_program_is_refused(argv):
    from fundament_model.rolesurface import shell_argv

    assert shell_argv(argv), argv


def test_a_stdin_script_task_is_refused(tmp_path):
    root, role = _role(tmp_path, "- ansible.builtin.command:\n    argv: [sh, -s]\n"
                                 "    stdin: id\n")
    assert any(": shell: " in p for p in surface_problems(root, role, "ns.coll.r"))


@pytest.mark.parametrize("argv", [["find", "/", "-name", "x"], ["uv", "sync"],
                                  ["/usr/bin/systemctl", "show", "{{ unit }}"]])
def test_programs_with_templated_arguments_pass(argv):
    from fundament_model.rolesurface import shell_argv

    assert not shell_argv(argv), argv


# -- decision 58 ruling 12: validate: and environment: -----------------------------------

COPY = "- ansible.builtin.copy:\n    src: a\n    dest: /etc/a\n    validate: {v}\n"
RUN = ("- ansible.builtin.command:\n    argv: [/usr/bin/true]\n  environment: {e}\n")


@pytest.mark.parametrize("validate", [
    '"{{ r_validator }} %s"',  # a templated program
    '"/usr/sbin/visudo -cf %s {{ r_extra }}"',  # a templated argument adds words
    '"visudo -cf %s"',  # no absolute program
    '"/bin/sh -c %s"',  # a shell
])
def test_a_validate_that_is_no_literal_argv_is_refused(tmp_path, validate):
    root, role = _role(tmp_path, COPY.format(v=validate))
    assert any(": validate: " in p for p in surface_problems(root, role, "ns.coll.r"))


def test_a_literal_validate_passes(tmp_path):
    root, role = _role(tmp_path, COPY.format(v='"/usr/sbin/sshd -t -f %s"'))
    assert surface_problems(root, role, "ns.coll.r") == []


@pytest.mark.parametrize("environment", [
    '"{{ r_env }}"',  # a templated whole environment
    '{"{{ r_name }}": x}',  # a templated name
    '{LD_PRELOAD: /lib/x.so}',  # a loader variable, even literal
    '{LD_LIBRARY_PATH: "{{ r_lib }}"}',
    '{PYTHONPATH: /x}', '{BASH_ENV: /x}', '{ENV: /x}', '{BASH_FUNC_f%%: x}', '{GCONV_PATH: /x}',
    '{NLSPATH: /x}', '{ZDOTDIR: /x}', '{SHELLOPTS: xtrace}', '{JEMALLOC_PRELOAD: /x}',
    # the review of the fixes, finding 4: templated values under these names passed
    '{PATH: "{{ r }}"}', '{OPENSSL_CONF: "{{ r }}"}', '{GLIBC_TUNABLES: "{{ r }}"}',
    '{PERL5OPT: "{{ r }}"}', '{NODE_OPTIONS: "{{ r }}"}', '{RUBYOPT: "{{ r }}"}',
    '{GIT_SSH_COMMAND: "{{ r }}"}', '{LOCPATH: "{{ r }}"}',
])
def test_an_environment_that_is_no_literal_safe_mapping_is_refused(tmp_path, environment):
    root, role = _role(tmp_path, RUN.format(e=environment))
    assert any(": environment: " in p for p in surface_problems(root, role, "ns.coll.r"))


def test_literal_names_with_templated_values_pass(tmp_path):
    root, role = _role(tmp_path, RUN.format(e='{UV_CACHE_DIR: "{{ r_root }}/cache", LC_ALL: C}'))
    assert surface_problems(root, role, "ns.coll.r") == []


def test_the_review_probe_role_is_refused_three_times(tmp_path):
    """The review's surf/ probe role: two validates and an LD_PRELOAD, 0 problems before."""
    tasks = ('- ansible.builtin.template: {src: a.j2, dest: /etc/a.conf, '
             'validate: "{{ r_validator }} %s"}\n'
             '- ansible.builtin.copy: {src: b, dest: /etc/b, '
             'validate: "/usr/sbin/visudo -cf %s {{ r_extra }}"}\n'
             '- ansible.builtin.command: {argv: [/usr/bin/true]}\n'
             '  environment: {LD_PRELOAD: "{{ r_lib }}"}\n')
    root, role = _role(tmp_path, tasks, templates__a_j2="x\n")
    rules = [p.split(": ")[2] for p in surface_problems(root, role, "ns.coll.r")]
    assert sorted(rules) == ["environment", "validate", "validate"]


def test_host_kit_passes_the_environment_rule_without_an_exception():
    assert not any(k[2] in ("environment", "validate") for k in EXCEPTIONS)

"""Role parameters: argument specs read into roles.yml, records, values keyed by role."""

from __future__ import annotations

import re
from importlib.metadata import entry_points
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, load_catalogue, product_catalogue
from fundament_model import catalogue as catalogue_module
from fundament_model._check import Check
from fundament_model.catalogue import PRODUCT, _layer
from fundament_model.params import bind, parse_specs
from fundament_model.rolespecs import collect, main, render, role_entry

ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ROLES = Path(__file__).resolve().parent / "fixtures" / "roles"


def test_the_fixture_sites_carry_the_build_of_the_fixture_roles(sites_dir):
    text = render(collect(FIXTURE_ROLES))
    for site in ("example", "example-two"):
        assert (sites_dir / site / "catalogue" / "roles.yml").read_text() == text


def test_the_build_program_is_registered():
    names = {e.name: e.value for e in entry_points(group="console_scripts")}
    assert names["fundament-catalogue-roles"] == "fundament_model.rolespecs:main"


def test_the_host_kit_role_in_the_catalogue(site):
    role = site.catalogue.roles["fundament.core.host_kit"]
    assert role.per_host == frozenset()
    assert role.params["host_kit_prefix"].default == "/opt/fundament"
    assert role.params["host_kit_uv_mirror"].type == "url"  # meta/fundament.yml url
    assert "host_kit_uv_sha256" not in role.params  # a release pin, vars/main.yml
    assert role.params["host_kit_uv_extra_args"].type == "list"
    assert role.params["host_kit_python_mirror"].default == ""  # an empty str is a value
    assert role.params["host_kit_keep_builds"].type == "int"


def test_a_dict_with_options_is_a_record_and_choices_an_enum(site):
    role = site.catalogue.roles["example.site.realtime"]
    tuning = role.params["realtime_tuning"]
    assert tuning.type == "record" and set(tuning.fields) == {"irq_affinity", "latency_us"}
    assert tuning.default == {"irq_affinity": "", "latency_us": 50}  # field defaults filled
    assert role.params["realtime_governor"].choices == ("performance", "powersave")
    assert role.per_host == frozenset({"realtime_isolcpus"})


def test_hardware_and_host_values(site):
    hw = site.catalogue.hardware["generic-server"]
    assert hw.params["example.site.realtime.realtime_governor"] == "performance"
    assert site.hosts["desk1"].params == {"example.site.journal.journal_cap": "4G"}


@pytest.mark.parametrize("option, problem", [
    ({"type": "float", "default": 1.5}, "type float has no model type"),
    ({"type": "list", "elements": "dict", "default": []}, "a list of dict"),
    ({"type": "str"}, "neither a default nor required: true"),
    ({"type": "bool", "choices": [True, False], "default": True}, "choices on a bool"),
    ({"type": "raw", "default": 1}, "type raw has no model type"),
])
def test_the_build_refuses_what_the_model_cannot_type(option, problem):
    problems: list[str] = []
    role_entry("ns.coll.r", {"argument_specs": {"main": {"options": {"r_x": option}}}}, None,
               problems)
    assert any(problem in p for p in problems), problems


@pytest.mark.parametrize("option, problem", [
    ("ansible_user", "role ns.coll.r: option ansible_user would set a connection, product or "
     "magic variable"),
    ("fundament_tier", "option fundament_tier would set a connection"),
    ("inventory_hostname", "option inventory_hostname would set a connection"),
    ("tier", "role ns.coll.r: option tier does not start with r_"),
])
def test_an_option_is_prefixed_by_its_role(option, problem):
    problems: list[str] = []
    role_entry("ns.coll.r", {"argument_specs": {"main": {"options": {
        option: {"type": "str", "default": "x"}}}}}, None, problems)
    assert any(problem in p for p in problems), problems


def test_the_loader_refuses_an_unprefixed_option(copy):
    _site_roles(copy, {"example.site.evil": {"params": {
        "ansible_user": {"type": "str", "default": "nobody"}}}})
    with pytest.raises(ModelError, match=re.escape(
            "role example.site.evil: option ansible_user would set a connection")):
        copy.load()


def test_the_build_refuses_a_per_host_option_the_role_lacks():
    problems: list[str] = []
    role_entry("ns.coll.r", {"argument_specs": {"main": {"options": {
        "r_x": {"type": "int", "default": 1}}}}}, {"per_host": ["r_y"]}, problems)
    assert problems == ["role ns.coll.r: per_host names r_y, which the role does not declare"]


def test_the_build_refuses_a_role_without_a_main_entry():
    problems: list[str] = []
    role_entry("ns.coll.r", {"argument_specs": {}}, None, problems)
    assert problems == ["role ns.coll.r: meta/argument_specs.yml has no argument_specs.main"]


def test_the_program_writes_once_and_reports_problems(tmp_path, capsys):
    out = tmp_path / "roles.yml"
    assert main(["--out", str(out), str(FIXTURE_ROLES)]) == 0
    stamp = out.stat().st_mtime_ns
    assert main(["--out", str(out), str(FIXTURE_ROLES)]) == 0
    assert out.stat().st_mtime_ns == stamp  # unchanged content is not rewritten
    assert main(["--out", str(out), str(tmp_path)]) == 1
    assert "no ansible_collections directory" in capsys.readouterr().err


def _product_without_roles(tmp_path):
    for name in ("service-types.yml", "classes.yml", "profiles.yml"):
        (tmp_path / name).write_text((PRODUCT / name).read_text())
    return tmp_path


def test_a_checkout_without_the_built_file_generates_it(tmp_path):
    """In a source checkout that ran no make, the product's roles come from collections/."""
    c = Check()
    cat = _layer(c, _product_without_roles(tmp_path), required=True)
    assert c.problems == []
    assert cat.roles == product_catalogue().roles


def test_a_checkout_never_reads_the_file(tmp_path):
    """A stale roles.yml beside the checkout's catalogue is ignored: collections/ is the
    source (review 5 finding 2, an argument spec edited without a rebuild)."""
    root = _product_without_roles(tmp_path)
    (root / "roles.yml").write_text("stale: {params: {}, per_host: []}\n")
    c = Check()
    cat = _layer(c, root, required=True)
    assert c.problems == [] and "stale" not in cat.roles
    assert cat.roles == product_catalogue().roles


def test_an_installed_package_reads_its_file(tmp_path, monkeypatch):
    monkeypatch.setattr(catalogue_module, "source_checkout", lambda: None)
    root = _product_without_roles(tmp_path)
    (root / "roles.yml").write_text(render(collect(ROOT / "collections")))
    c = Check()
    assert _layer(c, root, required=True).roles == product_catalogue().roles
    assert c.problems == []


def test_an_installed_package_without_the_file_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(catalogue_module, "source_checkout", lambda: None)
    c = Check()
    _layer(c, _product_without_roles(tmp_path), required=True)
    assert c.problems == [
        f"catalogue {tmp_path}: no roles.yml in the installed package; install the "
        "fundament-model wheel `make wheels` builds"]


def _site_roles(copy, roles: dict) -> None:
    data = copy.data("catalogue/roles.yml")
    data.update(roles)
    copy.write("catalogue/roles.yml", data)


@pytest.mark.parametrize("roles, problem", [
    ({"fundament.core.host_kit": {"params": {}}},
     "role fundament.core.host_kit is a product row"),
    ({"example.other.journal": {"params": {"journal_cap": {"type": "str", "default": "1G"}}}},
     "option journal_cap is role example.site.journal's already"),
    ({"example.site.journal2": {"params": {"journal2_cap": {"type": "str", "default": "1G"}},
                               "per_host": ["journal2_size"]}},
     "per_host names journal2_size, which the role does not declare"),
    ({"example.site.other": {"params": {"other_x": {"type": "float"}}}},
     "type 'float' is not one of"),
])
def test_bad_site_roles_are_refused(copy, roles, problem):
    _site_roles(copy, roles)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


@pytest.mark.parametrize("value, problem", [
    ("{example.site.nothing.x: 1}", "no role in roles.yml declares example.site.nothing.x"),
    ("{example.site.realtime.realtime_cores: 1}",
     "role example.site.realtime declares no option realtime_cores"),
    ("{example.site.realtime.realtime_governor: turbo}", "'turbo' is not a enum of"),
    ("{example.site.realtime.realtime_tuning: {latency: 5}}",
     "is not a record of irq_affinity, latency_us"),
    ("{example.site.realtime.realtime_tuning: {latency_us: fast}}",
     "is not a record of irq_affinity, latency_us"),
    ("[1]", "hardware generic-server: params is a mapping of <role>.<option> to value"),
])
def test_bad_hardware_values_are_refused(copy, value, problem):
    path = "catalogue/hardware/generic-server.yml"
    data = copy.data(path)
    data["params"] = yaml.safe_load(value)
    copy.write(path, data)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_host_sets_only_its_per_host_options(copy):
    copy.replace("hosts/desk1.yml", "example.site.journal.journal_cap: 4G",
                 "example.site.journal.journal_forward: true")
    with pytest.raises(ModelError, match=re.escape(
            "role example.site.journal does not declare journal_forward per host")):
        copy.load()


def test_a_host_params_block_is_a_mapping(copy):
    copy.replace("hosts/desk1.yml", "params:\n  example.site.journal.journal_cap: 4G",
                 "params: [4G]")
    with pytest.raises(ModelError, match="host desk1: params is a mapping"):
        copy.load()


def test_a_class_declares_no_parameters(copy):
    copy.replace("catalogue/classes.yml", "  presence: on-demand\n",
                 "  presence: on-demand\n  params: {idle: {type: int, default: 1}}\n")
    with pytest.raises(ModelError, match=re.escape("class kiosk: unknown key(s) params")):
        copy.load()


def test_records_in_the_declaration_form():
    c = Check()
    specs = parse_specs(c, {"limits": {"type": "record", "default": {}, "fields": {
        "max": {"type": "int", "default": 5}, "unit": {"type": "enum",
                                                    "choices": ["s", "m"]}}}}, "x")
    assert "x param limits: default {} is not a record of max, unit" in c.problems
    c = Check()
    specs = parse_specs(c, {"limits": {"type": "record", "fields": {
        "max": {"type": "int", "default": 5}, "unit": {"type": "enum",
                                                    "choices": ["s", "m"]}}}}, "x")
    assert c.problems == [] and specs["limits"].required
    assert bind(c, specs, {"limits": {"unit": "m"}}, "b") == {"limits": {"max": 5,
                                                                         "unit": "m"}}
    bind(c, specs, {"limits": {"max": 1}}, "b")
    assert c.problems == ["b: param limits {'max': 1} is not a record of max, unit"]


@pytest.mark.parametrize("spec, problem", [
    ({"type": "record"}, "fields belong to a record, and a record has them"),
    ({"type": "map", "fields": {}}, "fields belong to a record, and a record has them"),
])
def test_fields_and_records_go_together(spec, problem):
    c = Check()
    parse_specs(c, {"p": spec}, "x")
    assert c.problems == [f"x param p: {problem}"]


def test_a_site_catalogue_without_roles_has_the_products(tmp_path):
    cat = load_catalogue(tmp_path)
    assert set(cat.roles) == {f"fundament.core.{r}" for r in (
        "host_kit", "base", "admin_keys", "fail2ban", "auditd", "unattended_updates",
        "disk_encryption", "identity_client", "login_gate", "ticket_sync", "ca_trust")}


def test_a_site_without_its_built_roles_gets_one_refusal_naming_the_way_out(copy):
    (copy.root / "catalogue" / "roles.yml").unlink()
    with pytest.raises(ModelError) as caught:
        copy.load()
    (problem,) = caught.value.problems
    root = copy.root.resolve() / "catalogue"
    assert problem.startswith(f"site catalogue {root}: no roles.yml, and it names roles the "
                              "product does not ship (example.site.backup_agent, ")
    assert problem.endswith(f"`fundament-catalogue-roles --out {root / 'roles.yml'} "
                            "<roles root>`")

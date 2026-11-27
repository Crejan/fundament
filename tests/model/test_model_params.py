"""Role parameters: argument specs read into roles.yml, records, values keyed by role."""

from __future__ import annotations

import re

import pytest
import yaml

from fundament_model import ModelError
from fundament_model._check import Check
from fundament_model.params import bind, parse_specs
from fundament_model.rolespecs import role_entry


def test_the_host_kit_role_in_the_catalogue(site):
    role = site.catalogue.roles["fundament.linux.host_kit"]
    assert role.params["host_kit_prefix"].default == "/opt/fundament"
    assert role.params["host_kit_uv_mirror"].type == "url"  # meta/fundament.yml url
    assert role.params["host_kit_uv_sha256"].type == "map"  # a release pin the scan reads
    assert role.params["host_kit_uv_upstream"].type == "url"
    assert role.params["host_kit_uv_extra_args"].type == "list"
    assert role.params["host_kit_python_mirror"].default == ""  # an empty str is a value
    assert role.params["host_kit_keep_builds"].type == "int"


def test_a_dict_with_options_is_a_record_and_choices_an_enum(site):
    role = site.catalogue.roles["example.site.realtime"]
    tuning = role.params["realtime_tuning"]
    assert tuning.type == "record" and set(tuning.fields) == {"irq_affinity", "latency_us"}
    assert tuning.default == {"irq_affinity": "", "latency_us": 50}  # field defaults filled
    assert role.params["realtime_governor"].choices == ("performance", "powersave")


def test_hardware_and_host_values(site):
    hw = site.catalogue.hardware["generic-server"]
    assert hw.params["example.site.realtime.realtime_governor"] == "performance"
    assert site.hosts["desk1"].params == {"example.site.journal.journal_cap": "4G"}


@pytest.mark.parametrize("option, problem", [
    ({"type": "float", "default": 1.5}, "type float has no model type"),
    ({"type": "list", "elements": "int", "default": []}, "a list of int"),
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
    copy.role("example.site.evil", {"ansible_user": {"type": "str", "default": "nobody"}})
    with pytest.raises(ModelError, match=re.escape(
            "role example.site.evil: option ansible_user would set a connection")):
        copy.load()


def test_the_build_refuses_a_stale_meta_key():
    problems: list[str] = []
    role_entry("ns.coll.r", {"argument_specs": {"main": {"options": {
        "r_x": {"type": "int", "default": 1}}}}}, {"per_host": ["r_x"]}, problems)
    assert problems == ["role ns.coll.r: meta/fundament.yml is {url: [option], signed: "
                        "[option], bound: [option], secrets: {option: slot key}}"]


@pytest.mark.parametrize("name, options, problem", [
    ("fundament.linux.host_kit", {}, "role fundament.linux.host_kit is a product row"),
    ("example.other.journal", {"journal_cap": {"type": "str", "default": "1G"}},
     "option journal_cap is role example.other.journal's already"),
    ("example.site.other", {"other_x": {"type": "float"}}, "type float has no model type"),
])
def test_bad_site_roles_are_refused(copy, name, options, problem):
    copy.role(name, options)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


@pytest.mark.parametrize("value, problem", [
    ("{example.site.nothing.x: 1}", "no role in the catalogue declares example.site.nothing.x"),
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


def test_a_host_sets_any_option_of_its_roles_and_wins(copy):
    """lab-fix-a: a host's params take any option its roles declare and no binding writes;
    the host level outranks the hardware row and the classes."""
    from fundament_model import params_for

    copy.replace("hosts/desk1.yml", "example.site.journal.journal_cap: 4G",
                 "example.site.journal.journal_cap: 4G\n"
                 "  example.site.journal.journal_forward: true\n"
                 "  fundament.linux.host_kit.host_kit_keep_builds: 7")
    found = params_for(copy.load(), "desk1")
    assert found["example.site.journal.journal_forward"].value is True
    assert (found["fundament.linux.host_kit.host_kit_keep_builds"].value,
            found["fundament.linux.host_kit.host_kit_keep_builds"].level) == (7, "host")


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



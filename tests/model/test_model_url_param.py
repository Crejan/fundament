"""Decision 48, ruling 1: a role option that is a URL (`url` in meta/fundament.yml) is an
https URL checked at load, or empty; nothing in it is a template of any language."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, load_site
from fundament_model.params import url_problem
from fundament_model.rolespecs import role_entry

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"


@pytest.mark.parametrize("value", [
    "", "https://mirror.example.org", "https://mirror.example.org/uv",
    "https://mirror.example.org:8443/a/b-c_d.e~f", "https://192.0.2.10/uv",
    "https://[2001:db8::10]/uv", "https://[2001:db8::10]:443", "https://[2002:c000:20a::1]/uv"])
def test_an_https_url_passes(value):
    assert url_problem(value) is None


@pytest.mark.parametrize(("value", "why"), [
    ("http://mirror.example.org", "scheme"),
    ("ftp://mirror.example.org", "scheme"),
    ("https://user@mirror.example.org", "user info"),
    ("https://user:pw@mirror.example.org", "user info"),
    ("https://mirror.example.org/uv?x=1", "query"),
    ("https://mirror.example.org/uv#f", "fragment"),
    ("https://mirror.example.org/uv/", "path"),
    ("https://mirror.example.org/../etc", "path"),
    ("https://mirror.example.org/./uv", "path"),
    ("https://mirror.example.org/{version}", "path"),
    ("https://mirror.example.org/%2e%2e", "path"),
    ("https://mirror.example.org/uv\n", "printable"),
    ("https://mirror.exa\tmple.org/uv", "printable"),
    ("https://mirror.example.org/u v", "printable"),
    ("https://mirror.example.org/{{x}}", "path"),
    ("https://Mirror.Example.org", "DNS name"),
    ("https://mirror.example.org:0", "port"),
    ("https://mirror.example.org:99999", "URL"),
    ("https://mirror.example.org:", "port"),
    ("https://localhost/uv", "remote host"),
    ("https://127.0.0.1/uv", "remote host"),
    ("https://[::1]/uv", "remote host"),
    ("https://[fe80::1]/uv", "remote host"),
    ("https://[nope]/uv", "URL"),
    ("https://0", "legacy form"),
    ("https://2130706433", "legacy form"),
    ("https://017700000001", "legacy form"),
    ("https://0x7f.0.0.1", "legacy form"),
    ("https://127.1", "legacy form"),
    ("https://mirror.0x7f", "legacy form"),
    ("https://224.0.0.1/uv", "remote host"),
    ("https://240.0.0.1/uv", "remote host"),
    ("https://0.0.0.0/uv", "remote host"),
    ("https://[::127.0.0.1]/uv", "remote host"),
    ("https://[::ffff:127.0.0.1]/uv", "remote host"),
    ("https://[64:ff9b::7f00:1]/uv", "remote host"),
    ("https://[ff02::1]/uv", "remote host"),
    ("https://[::]/uv", "remote host"),
    ("https://[2002:7f00:1::1]/uv", "remote host"),
    ("https://[2002:a9fe:101::1]/uv", "remote host"),
    ("https://[2002:e000:1::1]/uv", "remote host"),
    ("https://", "DNS name"),
])
def test_anything_else_is_refused(value, why):
    problem = url_problem(value)
    assert problem is not None and why in problem, (value, problem)


def test_the_r_format_payload_is_refused():
    payload = ("https://example.org/uv/{version}/uv-{triple}.tar.gz?e={version.__class__"
               ".__mro__[2].__init_subclass__.__globals__[sys].modules[os].environ[X]}")
    assert url_problem(payload) is not None


def _specs(**options):
    return {"argument_specs": {"main": {"options": options}}}


def test_meta_url_makes_a_str_option_a_url():
    problems: list[str] = []
    entry = role_entry("ns.coll.r", _specs(r_mirror={"type": "str", "default": ""}),
                       {"url": ["r_mirror"]}, problems)
    assert problems == [] and entry["params"]["r_mirror"] == {"type": "url", "default": ""}


@pytest.mark.parametrize(("options", "extra", "message"), [
    ({"r_mirror": {"type": "path", "default": "/x"}}, {"url": ["r_mirror"]}, "as a str"),
    ({"r_n": {"type": "int", "default": 1}}, {"url": ["r_n"]}, "as a str"),
    ({}, {"url": ["r_missing"]}, "does not declare"),
    ({"r_mirror": {"type": "str", "default": "http://x.example.org"}}, {"url": ["r_mirror"]},
     "default: the scheme is not https"),
    ({}, {"urls": []}, "meta/fundament.yml is"),
])
def test_meta_url_refusals(options, extra, message):
    problems: list[str] = []
    role_entry("ns.coll.r", _specs(**options), extra, problems)
    assert any(message in p for p in problems), problems


def test_a_site_mirror_loads_and_a_bad_one_is_refused(tmp_path):
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    params = data["classes"].setdefault("managed", {}).setdefault("params", {})
    params["fundament.linux.host_kit.host_kit_uv_mirror"] = "https://mirror.example.org/uv"
    profiles.write_text(yaml.safe_dump(data))
    load_site(site)
    params["fundament.linux.host_kit.host_kit_python_mirror"] = "https://mirror.example.org/p?x"
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError, match="host_kit_python_mirror: .* is not a url "
                                         r"\(a URL here carries no query or fragment\)"):
        load_site(site)

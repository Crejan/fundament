"""The mesh inventory's contracts: it reads the account with GET alone, never carries a setup
key into what it returns or writes, and classifies the account against the model. The account
is a recorded JSON fixture, written from the API's documented shapes, served by a fake HTTP
layer in place of `open_url`."""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template
from ansible_collections.fundament.network.plugins.filter.netbird import netbird_inventory
from ansible_collections.fundament.network.plugins.module_utils import netbird

from fundament_model.mesh import mesh_api, mesh_wanted

ROOT = Path(__file__).resolve().parents[2]
ACCOUNT = json.loads((Path(__file__).parent / "fixtures" / "netbird-account.json").read_text())
ROLE = ROOT / "collections/ansible_collections/fundament/network/roles/netbird_inventory"
API = "https://mesh.example.net"
TOKEN = "TOKEN-CANARY-51D2"
KEY = ACCOUNT["/api/setup-keys"][0]["key"]


class _Response:
    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def getcode(self):
        return 200

    def read(self):
        return self.body


class FakeApi:
    """The recorded account behind `open_url`: every request is recorded with its method and
    body; a path the account does not hold fails the test."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, data=None, headers=None, method=None, **_):
        self.calls.append((method, urlsplit(url).path, data))
        assert headers["Authorization"] == f"Token {TOKEN}"
        return _Response(ACCOUNT[urlsplit(url).path])


@pytest.fixture
def api(monkeypatch):
    fake = FakeApi()
    monkeypatch.setattr(netbird, "open_url", fake)
    return fake


def _read():
    return netbird.read_account(netbird.NetbirdClient(API, TOKEN))


def _report(second, found):
    return netbird_inventory(found, mesh_wanted(second, None, found["seen"]))


def _by_name(report, kind):
    section = next(s for s in report["sections"] if s["kind"] == kind)
    return {o["name"]: o for o in section["objects"]}


def test_mesh_inventory_writes_nothing_to_the_account(api):
    _read()
    assert {(method, body) for method, _, body in api.calls} == {("GET", None)}
    # Every list the inventory names, each read once.
    assert sorted(path for _, path, _ in api.calls) == sorted(ACCOUNT)


def test_mesh_inventory_never_prints_a_setup_key(api, second, tmp_path):
    found = _read()
    report = _report(second, found)
    templar = Templar(loader=DataLoader(), variables={
        "netbird_inventory_report": report, "netbird_inventory_provider": "overlay",
        "netbird_inventory_api": API})
    written = [templar.template(trust_as_template((ROLE / "templates" / name).read_text()))
               for name in ("report.md.j2", "report.json.j2")]
    assert report["sections"][-2]["objects"][0]["name"] == "hosts"  # the key is reported
    for text in (json.dumps(found), json.dumps(report), *written):
        assert KEY not in text and KEY[:5] not in text and TOKEN not in text


def test_mesh_inventory_classifies_against_the_model(api, second):
    report = _report(second, _read())
    groups, networks = _by_name(report, "groups"), _by_name(report, "networks")
    nameservers, routes = _by_name(report, "nameservers"), _by_name(report, "routes")
    assert groups["fundament:route-admin"]["class"] == "owned"
    admin = networks["fundament:admin"]
    assert admin["class"] == "would-change"
    assert "router masquerade: False -> True" in admin["differences"]
    assert "resources: + 198.51.100.12/32, + 198.51.100.50/32" in admin["differences"]
    assert groups["staff"]["class"] == "no-model-fact"
    # A hand-made object that holds what a derived one would names it.
    assert nameservers["house-dns"]["class"] == "owned"
    assert nameservers["house-dns"]["corresponds"] == "fundament:resolver"
    assert routes["house"]["corresponds"] == "fundament:admin"
    assert report["rows"] == [{"name": "overlay-peers", "prefixes": ["203.0.113.128/26"]}]


@pytest.mark.parametrize(("spec", "api"), [
    ({}, "https://api.netbird.io"),
    # The dashboard's host serves no API: a management in the vendor's domain is the cloud.
    ({"management": "https://app.netbird.io"}, "https://api.netbird.io"),
    ({"management": "https://api.netbird.io:443"}, "https://api.netbird.io"),
    ({"management": "https://mesh.example.org:443"}, "https://mesh.example.org:443"),
    ({"management": "https://mesh.example.org:33073", "api": "https://mesh.example.org/"},
     "https://mesh.example.org"),
])
def test_the_mesh_api_of_the_vendors_cloud_is_its_api_host(spec, api):
    assert mesh_api({"driver": "netbird", **spec}) == api

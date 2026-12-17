"""The mesh converge's contracts, against a stand-in of the management API that models what the
vendor's OpenAPI document states for the calls the converge makes (`netbird_standin`): it writes
only objects it marked, and the policy set it derives admits the operator's group alone. The
account is the recorded inventory fixture, with hand-made objects of every kind added."""

from __future__ import annotations

import io
import json
import shutil
from copy import deepcopy
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit

import pytest
from ansible_collections.fundament.network.plugins.filter.netbird_plan import netbird_plan
from ansible_collections.fundament.network.plugins.module_utils import netbird
from ansible_collections.fundament.network.plugins.module_utils.netbird import (
    NetbirdClient,
    NetbirdError,
    apply_steps,
    is_marked,
    read_account,
)
from netbird_standin import Standin

from fundament_model import ModelError, load_site
from fundament_model.mesh import mesh_wanted

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
ACCOUNT = json.loads((HERE / "fixtures" / "netbird-account.json").read_text())
API, TOKEN = "https://mesh.example.net", "TOKEN-CANARY-7C1E"
MARKED = "fundament edit-me; edits are overwritten"


def _account():
    """The recorded account with hand-made objects beside the product's: a resource of its
    network, a policy that borrows the name, a stale marked group, policy and nameserver group."""
    acct = deepcopy(ACCOUNT)
    acct["/api/networks/net-admin/resources"][0].update(
        {"name": "hand-box", "address": "198.51.100.99/32"})
    acct["/api/groups"].append({"id": "grp-stale", "name": "fundament:stale", "issued": "api",
                                "peers_count": 0, "resources_count": 0, "peers": [],
                                "resources": []})
    staff = {"id": "grp-staff", "name": "staff"}
    rule = {"name": "ssh", "enabled": True, "action": "accept", "bidirectional": False,
            "protocol": "tcp", "ports": ["22"], "sources": [staff],
            "destinations": [{"id": "grp-stale", "name": "fundament:stale"}]}
    acct["/api/policies"] += [
        {"id": "pol-stale", "name": "fundament:stale", "description": MARKED, "enabled": True,
         "source_posture_checks": [], "rules": [{"id": "rule-stale", **rule}]},
        {"id": "pol-borrowed", "name": "fundament:borrowed", "description": "by hand",
         "enabled": True, "source_posture_checks": [],
         "rules": [{"id": "rule-borrowed", **rule, "destinations": [staff]}]}]
    acct["/api/dns/nameservers"].append(
        {"id": "ns-old", "name": "fundament:old", "description": MARKED, "enabled": True,
         "nameservers": [{"ip": "198.51.100.10", "ns_type": "udp", "port": 53}],
         "groups": ["grp-staff"], "primary": False, "domains": ["old.example.net"],
         "search_domains_enabled": True})
    return acct


@pytest.fixture
def standin(monkeypatch):
    fake = Standin(_account(), TOKEN)
    monkeypatch.setattr(netbird, "open_url", fake)
    return fake


def _converge(site, check_mode=False):
    client = NetbirdClient(API, TOKEN)
    found = read_account(client)
    plan = netbird_plan(found, mesh_wanted(site))
    if not plan["refusals"]:
        apply_steps(client, found, plan["steps"], check_mode)
    return found, plan


def _hand_made(snapshot, ids_marked):
    """Every object of an account snapshot that is not the product's, by path and id."""
    out = {}
    for path, items in snapshot.items():
        kind = path.rsplit("/", 1)[-1]
        for item in items:
            if item["id"] not in ids_marked and not (
                    kind in ("routers",) and path.split("/")[3] in ids_marked):
                out[(path, item["id"])] = item
    return out


def test_the_mesh_converge_touches_only_objects_it_marked(second, standin):
    before = standin.snapshot()
    found = read_account(NetbirdClient(API, TOKEN))
    marked = {o["id"] for key, kind in (("groups", "group"), ("networks", "network"),
                                        ("policies", "policy"), ("nameservers", "nameserver"))
              for o in found[key] if is_marked(kind, o)}
    marked |= {r["id"] for n in found["networks"] if is_marked("network", n)
               for r in n["resources"] if is_marked("resource", r)}
    marked |= {r["id"] for n in found["networks"] if is_marked("network", n)
               for r in n["routers"]}
    hand = _hand_made(before, marked | {"net-admin"})
    assert {"grp-all", "grp-staff", "pol-default", "pol-staff", "pol-borrowed", "ns-house",
            "res-hv1"} <= {i for _, i in hand}  # the account holds hand-made ones of each kind

    _, plan = _converge(second)

    assert plan["refusals"] == []
    created = {s["name"] for s in plan["steps"] if s["op"] == "create"}
    assert {"fundament:mesh-resolve", "fundament:resolver"} <= created
    writes = standin.writes()
    assert writes
    for method, path, body in writes:
        if method == "POST":
            assert body["name"].startswith("fundament:") if "name" in body else True
        else:
            assert path.rsplit("/", 1)[-1] in marked, (method, path)
    after = standin.snapshot()
    assert {k: v for k, v in _hand_made(after, marked | {"net-admin"}).items() if k in hand} \
        == hand
    assert not standin.groups.get("grp-stale") and "pol-stale" not in standin.policies
    # A converged account is a plan of nothing: a second run writes nothing.
    standin.calls.clear()
    _, again = _converge(second)
    assert again["steps"] == [] and standin.writes() == []

    # A hand-made object of a derived name is a refusal, never an overwrite.
    borrowed = next(r for r in standin.resources.values() if r["name"] == "fundament:hv1")
    borrowed["description"] = "by hand"
    standin.calls.clear()
    found, refused = _converge(second)
    assert any("fundament:hv1" in r and "hand-made" in r for r in refused["refusals"])
    assert standin.writes() == []
    # A step on an object that is not marked is refused whatever the plan says.
    hostile = [{"op": "delete", "kind": "group", "name": "staff", "id": "grp-staff"},
               {"op": "update", "kind": "policy", "name": "Default", "id": "pol-default",
                "body": {"name": "Default", "enabled": False, "rules": []}}]
    with pytest.raises(NetbirdError, match="not an object the product marked"):
        apply_steps(NetbirdClient(API, TOKEN), found, hostile)
    assert standin.writes() == []


def test_only_the_operators_devices_reach_the_house_over_the_mesh(second, standin, tmp_path):
    wanted = mesh_wanted(second)
    assert wanted["source_group"] == "staff"
    assert wanted["policies"] and wanted["nameservers"]
    for policy in wanted["policies"]:
        assert policy["sources"] == ["staff"]
    for ns in wanted["nameservers"]:
        assert ns["groups"] == ["staff"]

    _converge(second)
    found = read_account(NetbirdClient(API, TOKEN))
    ours = [p for p in found["policies"] if is_marked("policy", p)]
    assert {p["name"] for p in ours} == {p["name"] for p in wanted["policies"]}
    for policy in ours:
        for rule in policy["rules"]:
            assert rule["sources"] == ["staff"] and rule["action"] == "accept"
    for ns in (n for n in found["nameservers"] if is_marked("nameserver", n)):
        assert ns["groups"] == ["staff"]
    # The vendor's built-in group is nobody's source but its own default policy's.
    assert [p["name"] for p in found["policies"] if any(
        "All" in r["sources"] for r in p["rules"])] == ["Default"]

    # No source group stated, or none in the account: nothing is written, the group never made.
    site = tmp_path / "example-two"
    shutil.copytree(ROOT / "tests/model/fixtures/sites/example-two", site)
    (site / "site.yml").write_text((site / "site.yml").read_text().replace(
        ", members: staff", ""))
    standin.calls.clear()
    plan = netbird_plan(read_account(NetbirdClient(API, TOKEN)), mesh_wanted(load_site(site)))
    assert any("no members" in r for r in plan["refusals"])
    standin.groups["grp-staff"]["name"] = "devs"
    plan = netbird_plan(read_account(NetbirdClient(API, TOKEN)), mesh_wanted(second))
    assert any("no group named staff" in r for r in plan["refusals"])
    assert standin.writes() == [] and "staff" not in {g["name"] for g in standin.groups.values()}


def test_the_mesh_token_is_sent_to_https_only(second, standin, tmp_path):
    # The client refuses a base that is not https before it sends a request.
    with pytest.raises(NetbirdError, match="not an https URL"):
        read_account(NetbirdClient("http://mesh.example.net", TOKEN))
    assert standin.calls == []
    # A management stated as http, with no `api`, is refused at load: the API base derives from it.
    site = tmp_path / "example-two"
    shutil.copytree(ROOT / "tests/model/fixtures/sites/example-two", site)
    (site / "site.yml").write_text((site / "site.yml").read_text().replace(
        "management: https://", "management: http://"))
    with pytest.raises(ModelError, match="management .* is not an https URL"):
        load_site(site)


def test_a_removed_flows_policy_is_deleted_although_another_write_fails(second, standin,
                                                                         monkeypatch):
    def refuse_groups(url, data=None, headers=None, method=None, **kw):
        if method == "POST" and urlsplit(url).path == "/api/groups":
            raise HTTPError(url, 422, "refused", {},
                            io.BytesIO(b'{"message": "the API refuses this group"}'))
        return standin(url, data=data, headers=headers, method=method, **kw)

    monkeypatch.setattr(netbird, "open_url", refuse_groups)
    client = NetbirdClient(API, TOKEN)
    found = read_account(client)
    plan = netbird_plan(found, mesh_wanted(second))
    assert {"pol-stale", "ns-old"} <= {s["id"] for s in plan["steps"] if s["op"] == "delete"}
    with pytest.raises(NetbirdError, match="the API refuses this group") as failed:
        apply_steps(client, found, plan["steps"])
    assert "pol-stale" not in standin.policies and "ns-old" not in standin.nameservers
    assert {"policy", "nameserver"} <= {e["kind"] for e in failed.value.applied
                                        if e["op"] == "delete"}

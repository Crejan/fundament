"""converge.yml and the pre-flight (runner design note 6), without a play: the playbook's
shape against the model's TIERS, and `preflight.check` on the example fixture."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model import HostKey, host_keys, load_site
from fundament_model.entities import TIERS
from fundament_model.inventory import inventory

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
CORE = ROOT / "collections" / "ansible_collections" / "fundament" / "core"


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


@pytest.fixture(scope="module")
def plays():
    return yaml.safe_load((CORE / "playbooks" / "converge.yml").read_text())


def test_phase_0_runs_first_always_and_stops_every_host(plays):
    zero = plays[0]
    assert zero["hosts"] == "all" and zero["gather_facts"] is False
    assert zero["any_errors_fatal"] is True and zero["tags"] == ["always"]
    actions = [next(k for k in t if "." in k) for t in zero["tasks"]]
    assert actions == ["fundament.core.preflight", "fundament.core.secret_gate"]
    assert all(t["run_once"] is True for t in zero["tasks"])


def test_one_play_per_tier_in_the_model_order(plays):
    tiers = plays[1:]
    assert [p["hosts"] for p in tiers] == [
        f"{{{{ fundament_run.tiers.{t} }}}}" for t in TIERS]
    for play, tier in zip(tiers, TIERS, strict=True):
        assert play["force_handlers"] is True and play["gather_facts"] is True
        [task] = play["tasks"]
        assert task["tags"] == "always"
        assert task["loop"] == f"{{{{ fundament_run.tier_roles.{tier} | default([]) }}}}"
        assert task["ansible.builtin.include_role"]["apply"] == {
            "tags": "{{ item.tags + [item.phase] }}"}
        assert "inventory_hostname not in fundament_run.hub_only" in task["when"]


def test_the_playbook_names_no_host():
    text = (CORE / "playbooks" / "converge.yml").read_text()
    assert "delegate_to" not in text and "inventory_hostname ==" not in text


@pytest.fixture(scope="module")
def site():
    return load_site(EXAMPLE)


@pytest.fixture(scope="module")
def inv(site):
    return inventory(site)


class Store:
    def __init__(self, present=(), warnings=()):
        self.present, self._warnings = set(present), list(warnings)

    def exists(self, ref):
        return ref in self.present

    def walk_warnings(self):
        return self._warnings


def plan(inv, targets, hub_only=()):
    tiers = {t: [] for t in TIERS}
    for host in sorted(set(targets) | set(hub_only)):
        tiers[inv.hosts[host]["fundament_tier"]].append(host)
    return {"site_dir": str(EXAMPLE), "commit": "c1", "run_id": "r", "targets": list(targets),
            "hub_only": list(hub_only), "hubs": {}, "tier_roles": {}, "tiers": tiers}


def check(site, inv, hosts, run, store=None, site_dirs=None, head="c1", tiers=None):
    from fundament_cli.converge import preflight

    return preflight.check(
        site, inv, hosts, run, site_dirs=site_dirs or {str(EXAMPLE)},
        host_tiers=tiers or {h: inv.hosts.get(h, {}).get("fundament_tier") for h in hosts},
        head=head, store=store or Store())


def test_a_clean_run_passes_with_the_walk_warning(site, inv):
    run = plan(inv, ["anchor1", "hv1"], hub_only=["jump"])
    out = check(site, inv, ["anchor1", "hv1", "jump"], run, Store(warnings=["near"]))
    assert out.refusals == [] and out.warnings == ["near"]


@pytest.mark.parametrize("case, rule", [
    ("foreign", "ghost: not a model host"),
    ("two-sites", "name 2 site directories"),
    ("moved", "HEAD is c2, the run checked c1"),
    ("finding", "desk1: no connection derives (desk1: the controller reaches no ssh"),
    ("pct", "acme1: the pct transport is not shipped yet"),
    ("play-target", "robot1: "),
    ("not-a-target", "spoke1: in the play but not a target of this run"),
    ("tier", "anchor1: tier client in the inventory"),
    ("hub-unreachable", "desk1: no connection derives"),
    ("no-address", "fw: no ansible_host"),
])
def test_each_refusal_names_the_host_and_the_rule(site, inv, case, rule):
    hosts, targets = ["anchor1"], ["anchor1"]
    kwargs = {}
    if case == "foreign":
        hosts = hosts + ["ghost"]
    elif case == "two-sites":
        kwargs["site_dirs"] = {str(EXAMPLE), "/elsewhere"}
    elif case == "moved":
        kwargs["head"] = "c2"
    elif case in ("finding", "pct", "play-target"):
        host = {"finding": "desk1", "pct": "acme1", "play-target": "robot1"}[case]
        hosts, targets = hosts + [host], targets + [host]
    elif case == "not-a-target":
        hosts = hosts + ["spoke1"]
    hub_only = {"hub-unreachable": ["desk1"], "no-address": ["fw"]}.get(case, [])
    hosts = hosts + hub_only
    run = plan(inv, targets, hub_only)
    if case == "tier":
        kwargs["tiers"] = {"anchor1": "client"}
        run["tiers"] = {t: (["anchor1"] if t == "storage" else []) for t in TIERS}
    out = check(site, inv, hosts, run, **kwargs)
    assert any(r.startswith(rule) or rule in r for r in out.refusals), out.refusals


def test_a_play_target_with_its_slot_filled_passes(site, inv, monkeypatch):
    from fundament_cli.converge import preflight

    assert host_keys(site)["robot1"] == HostKey("host/robot1/ssh-host-key", False)
    run = plan(inv, ["robot1"])
    out = preflight.check(site, inv, ["robot1"], run, site_dirs={str(EXAMPLE)},
                          host_tiers={"robot1": inv.hosts["robot1"]["fundament_tier"]},
                          head="c1", store=Store({"host/robot1/ssh-host-key"}))
    assert out.refusals == []
    out = preflight.check(site, inv, ["robot1"], run, site_dirs={str(EXAMPLE)},
                          host_tiers={"robot1": inv.hosts["robot1"]["fundament_tier"]},
                          head="c1", store=Store())
    assert out.refusals == ["robot1: its host-key slot host/robot1/ssh-host-key is empty; "
                            "import the host's public key with `fundament secret put`"]


def test_store_failures_carry_the_exit_code():
    from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import exit_code

    from fundament_secrets import SecretError, SecretMissing, StoreLocked

    assert exit_code(StoreLocked("x")) == {"fundament_exit": 4}
    assert exit_code(SecretMissing("x")) == {"fundament_exit": 3}
    assert exit_code(SecretError("x")) == {}


def test_the_collection_imports_only_the_public_preflight_of_the_runner():
    """Review 1 finding 9: the product collection depends on the runner package through one
    public module, never its private ones."""
    import re

    found = set()
    for path in CORE.rglob("*.py"):
        for module, names in re.findall(r"from (fundament_cli[\w.]*) import ([\w, ]+)",
                                        path.read_text()):
            found.add((module, names.strip()))
    assert found == {("fundament_cli.converge", "preflight")}, found


def test_the_configuration_fixes_fifty_settings(tmp_path):
    from fundament_cli.converge.ansible_cfg import settings

    rows = settings(tmp_path, tmp_path, tmp_path, "/usr/bin/ssh")
    assert len(rows) == 50 and len({(s, k) for s, k, _v, _r in rows}) == 50

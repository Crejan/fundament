"""converge.yml and the pre-flight (runner design note 6), without a play: the playbook's
shape against the model's TIERS, and `preflight.check` on the example fixture."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model import HostKey, host_keys, load_site, run_slots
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
    # the gate takes the run's slots, the set the pre-flight compares (ruling 5)
    # and writes the public halves into the checkout, the site loading from the snapshot
    assert zero["tasks"][1]["fundament.core.secret_gate"] == {
        "slots": "{{ fundament_run.slots }}",
        "public_dir": "{{ fundament_run.checkout }}/public"}
    assert all(t["run_once"] is True for t in zero["tasks"])


def test_one_play_per_tier_in_the_model_order(plays):
    tiers = plays[1:]
    assert [p["hosts"] for p in tiers] == [
        f"{{{{ fundament_run.tiers.{t} }}}}" for t in TIERS]
    for play, tier in zip(tiers, TIERS, strict=True):
        assert play["force_handlers"] is True and play["gather_facts"] is True
        [gate, task] = play["tasks"]
        assert gate["tags"] == "always" and "ansible.builtin.assert" in gate
        assert task["tags"] == "always"
        assert task["loop"] == f"{{{{ fundament_run.tier_roles.{tier} | default([]) }}}}"
        assert task["ansible.builtin.include_role"]["name"] == "{{ item.run }}"
        assert task["ansible.builtin.include_role"]["apply"] == {
            "tags": "{{ item.tags + [item.phase, item.role] }}"}
        assert "inventory_hostname not in fundament_run.hub_only" in task["when"]


@pytest.mark.parametrize("distribution, version, distributions, release, holds", [
    ("Debian", "12.5", ["Debian"], "12", True),
    ("Debian", "12", ["Debian"], "12", True),
    ("Debian", "13.1", ["Debian"], "12", False),
    ("Debian", "120.1", ["Debian"], "12", False),  # the appended dot is the trap
    ("Ubuntu", "24.04", ["Ubuntu"], "24.04", True),
    ("Ubuntu", "24.10", ["Ubuntu"], "24.04", False),
    ("Debian", "NA", ["Debian"], "12", False),
    ("Rocky", "9.4", ["RedHat", "Rocky", "AlmaLinux"], "9", True),
    ("Ubuntu", "24.04", ["Debian"], "24.04", False),
])
def test_the_gate_holds_model_and_host_to_each_other(distribution, version, distributions,
                                                     release, holds):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    loader = DataLoader()
    plays = loader.load_from_file(str(CORE / "playbooks" / "converge.yml"),
                                  trusted_as_template=True)
    variables = {"ansible_facts": {"distribution": distribution,
                                   "distribution_version": version},
                 "fundament_os": {"distributions": distributions, "release": release}}
    templar = Templar(loader=loader, variables=variables)
    gates = [p["tasks"][0]["ansible.builtin.assert"]["that"] for p in plays[1:]]
    assert all(g == gates[0] for g in gates)
    assert all(templar.evaluate_conditional(c) for c in gates[0]) is holds


def test_core_holds_no_host_side_content():
    """The boundary: no role in core, and a core module only documents the action of its name,
    so the next host module does not land there."""
    assert not (CORE / "roles").exists()
    modules = {p.name for p in (CORE / "plugins" / "modules").glob("*.py")}
    assert modules == {p.name for p in (CORE / "plugins" / "action").glob("*.py")}


def test_the_playbook_names_no_host():
    text = (CORE / "playbooks" / "converge.yml").read_text()
    assert "delegate_to" not in text and "inventory_hostname ==" not in text


@pytest.fixture(scope="module")
def site():
    return _with_half(load_site(EXAMPLE))


def _with_half(site):
    """The fixture as a site after `fundament secret init`: the public half is read."""
    from dataclasses import replace

    return replace(site, automation_public="ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKey x")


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
    return {"site_dir": str(EXAMPLE), "checkout": str(EXAMPLE), "commit": "c1", "run_id": "r",
            "targets": list(targets),
            "hub_only": list(hub_only), "hubs": {}, "tier_roles": {}, "tiers": tiers,
            "slots": list(run_slots(load_site(EXAMPLE), [*targets, *hub_only]))}


def check(site, inv, hosts, run, store=None, site_dirs=None, snapshot=None, tiers=None,
          checkouts=()):
    from fundament_cli.converge import preflight

    return preflight.check(
        site, inv, hosts, run, site_dirs=site_dirs or {str(EXAMPLE)},
        host_tiers=tiers or {h: inv.hosts.get(h, {}).get("fundament_tier") for h in hosts},
        snapshot=snapshot, checkouts=list(checkouts), store=store or Store())


def test_a_clean_run_passes_with_the_walk_warning(site, inv):
    run = plan(inv, ["anchor1", "hv1"], hub_only=["jump"])
    out = check(site, inv, ["anchor1", "hv1", "jump"], run, Store(warnings=["near"]))
    assert out.refusals == [] and out.warnings == ["near"]


@pytest.mark.parametrize("case, rule", [
    ("foreign", "ghost: not a model host"),
    ("two-sites", "name 2 site directories"),
    ("elsewhere", "the play's site directory /elsewhere is not the run's snapshot"),
    ("not-snapshot", "is not the run's snapshot under"),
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
    elif case == "elsewhere":
        kwargs["site_dirs"] = {"/elsewhere"}
    elif case == "not-snapshot":
        kwargs["snapshot"] = f"{EXAMPLE} is not the run's snapshot under /run/site; ..."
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
                          snapshot=None, checkouts=[],
                          store=Store({"host/robot1/ssh-host-key"}))
    assert out.refusals == []
    out = preflight.check(site, inv, ["robot1"], run, site_dirs={str(EXAMPLE)},
                          host_tiers={"robot1": inv.hosts["robot1"]["fundament_tier"]},
                          snapshot=None, checkouts=[], store=Store())
    assert out.refusals == ["robot1: its host-key slot host/robot1/ssh-host-key is empty; "
                            "import the host's public key with `fundament secret put`"]


def test_a_run_slot_set_other_than_the_models_is_refused(site, inv):
    """Ruling 5: the pre-flight recomputes run_slots and compares; the gate takes the
    run's set, so the two agree or the run stops."""
    run = plan(inv, ["anchor1"])
    run["slots"] = [r for r in run["slots"] if r != "host/anchor1/ssh-host-key"] + [
        "host/fw/api-key"]
    out = check(site, inv, ["anchor1"], run)
    assert out.refusals == [
        "the run's slots differ from the model's for its hosts (not in the run: "
        "host/anchor1/ssh-host-key; not the model's: host/fw/api-key); the gate takes the "
        "run's set"]


def test_the_product_checkout_changed_after_the_check_is_refused(site, inv, tmp_path,
                                                                 monkeypatch):
    """The child re-runs the boundary's own check on the product checkout; the site is the
    run's snapshot and is not checked again (decision 46, ruling 4)."""
    import os
    import subprocess

    from fundament_cli.converge import preflight, release

    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    repo = tmp_path.resolve() / "product"
    repo.mkdir()
    for args in (["init", "-q", "--template=", "-b", "main"], ["add", "."],
                 ["commit", "-qm", "c", "--allow-empty"]):
        subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)
    monkeypatch.setattr(release, "product_checkout", lambda: repo)
    assert preflight.checkout_refusals() == []
    (repo / "x.py").write_text("edited after the check\n")
    [refusal] = preflight.checkout_refusals()
    assert refusal.startswith(f"changed after the boundary check: the product checkout {repo} "
                              "is refused: the tree is not clean")
    out = check(site, inv, ["anchor1"], plan(inv, ["anchor1"]), checkouts=[refusal])
    assert out.refusals == [refusal]


def test_the_product_checkout_is_rechecked(monkeypatch, tmp_path):
    from fundament_cli.converge import preflight, release

    monkeypatch.setattr(release, "product_checkout", lambda: tmp_path.resolve())
    refusals = preflight.checkout_refusals()
    assert any(f"the product checkout {tmp_path.resolve()} is refused" in r for r in refusals)


def test_the_site_must_be_the_runs_read_only_snapshot(tmp_path):
    from fundament_cli.converge import preflight

    run = tmp_path.resolve() / "run"
    snap = run / "site" / "example"
    snap.mkdir(parents=True)
    config = str(run / "ansible.cfg")
    assert "writable by its owner" in preflight.snapshot_refusal(str(snap), config)
    snap.chmod(0o500)
    try:
        assert preflight.snapshot_refusal(str(snap), config) is None
        assert "not the run's snapshot" in preflight.snapshot_refusal(str(EXAMPLE), config)
        other = tmp_path.resolve() / "other" / "ansible.cfg"
        assert "not the run's snapshot" in preflight.snapshot_refusal(str(snap), str(other))
        assert "ANSIBLE_CONFIG is not set" in preflight.snapshot_refusal(str(snap), None)
    finally:
        snap.chmod(0o700)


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


def test_the_configuration_fixes_fifty_one_settings(tmp_path):
    from fundament_cli.converge.ansible_cfg import settings

    rows = settings(tmp_path, tmp_path, tmp_path, "/usr/bin/ssh")
    assert len(rows) == 51 and len({(s, k) for s, k, _v, _r in rows}) == 51

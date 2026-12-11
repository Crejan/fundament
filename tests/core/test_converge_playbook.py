"""converge.yml and the pre-flight, without a play: the playbook's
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
    # the gate takes the run's slots, the set the pre-flight compares
    # and writes the public halves into the checkout, the site loading from the snapshot
    assert zero["tasks"][1]["fundament.core.secret_gate"] == {
        "slots": "{{ fundament_run.slots }}",
        "awaited": "{{ fundament_run.awaited }}",
        "public_dir": "{{ fundament_run.checkout }}/public"}
    assert all(t["run_once"] is True for t in zero["tasks"])


def test_one_play_per_tier_in_the_model_order(plays):
    tiers = plays[1:-1]
    assert [p["hosts"] for p in tiers] == [
        f"{{{{ fundament_run.tiers.{t} }}}}" for t in TIERS]
    for play, tier in zip(tiers, TIERS, strict=True):
        assert play["force_handlers"] is True and play["gather_facts"] is False
        [operator_run, facts, gate, lists, task] = play["tasks"]
        # An on-demand guest's run state is read before any contact, then the facts
        assert operator_run["ansible.builtin.include_tasks"] == {
            "file": "tasks/operator_run.yml", "apply": {"tags": "always"}}
        assert operator_run["when"] == "fundament_operator_run is defined"
        assert "ansible.builtin.setup" in facts and facts["tags"] == "always"
        assert gate["tags"] == "always" and "ansible.builtin.assert" in gate
        assert task["tags"] == "always"
        # The lists are refreshed after the gate and before the first role, whatever --tags
        # selects, and not on a host that runs no role.
        assert lists["ansible.builtin.include_role"] == {
            "name": "fundament.linux.package_lists", "apply": {"tags": "always"}}
        assert lists["tags"] == "always"
        assert lists["when"] == "inventory_hostname not in fundament_run.hub_only"
        assert task["loop"] == "{{ fundament_run.waves }}"
        assert task["ansible.builtin.include_tasks"] == "tasks/roles.yml"
        assert task["vars"] == {
            "fundament_tier_roles": f"{{{{ fundament_run.tier_roles.{tier} | default([]) }}}}"}
    [apply] = yaml.safe_load((CORE / "playbooks" / "tasks" / "roles.yml").read_text())
    assert apply["tags"] == "always" and apply["loop"] == "{{ fundament_tier_roles }}"
    assert apply["ansible.builtin.include_role"]["name"] == "{{ fundament_row.run }}"
    assert apply["ansible.builtin.include_role"]["apply"] == {
        "tags": "{{ fundament_row.tags + [fundament_row.phase, fundament_row.role] }}"}
    assert "inventory_hostname not in fundament_run.hub_only" in apply["when"]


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
    gates = [p["tasks"][2]["ansible.builtin.assert"]["that"] for p in plays[1:-1]]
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
    # The one delegation is to the guest's node, as the projection names it
    tasks = yaml.safe_load((CORE / "playbooks" / "tasks" / "operator_run.yml").read_text())
    assert {t["delegate_to"] for t in tasks if "delegate_to" in t} == {
        "{{ fundament_operator_run.node }}"}


# The roles that write the host's own sshd configuration or reload it.
SSHD_ROLES = {f"fundament.linux.{r}" for r in (
    "admin_keys", "identity_client", "ldap_client", "login_gate", "ssh_server", "ssh_host_cert")}


@pytest.mark.parametrize("name", ["example", "example-two"])
def test_host_key_role_runs_before_every_sshd_role(name):
    """A managed host with a committed half switches its key before anything else touches
    sshd; one without a half does not run the role (its first converge makes the half)."""
    from fundament_model import role_list
    from fundament_model.people import converged

    site = load_site(EXAMPLE.parent / name)
    ran = 0
    for host in site.hosts:
        roles = [e.role for e in role_list(site, host)]
        if "fundament.linux.ssh_host_key" not in roles:
            assert not converged(site, host) or host not in site.host_key_public \
                or not roles, host
            continue
        ran += 1
        first = roles.index("fundament.linux.ssh_host_key")
        assert all(roles.index(r) > first for r in SSHD_ROLES & set(roles)), host
    assert ran == sum(1 for h in site.host_key_public if role_list(site, h))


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
            "slots": list(run_slots(load_site(EXAMPLE), targets, hub_only))}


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
    elif case in ("finding", "play-target"):
        host = {"finding": "desk1", "play-target": "robot1"}[case]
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
    """The pre-flight recomputes run_slots and compares; the gate takes the
    run's set, so the two agree or the run stops."""
    run = plan(inv, ["anchor1"])
    run["slots"] = [r for r in run["slots"] if r != "host/anchor1/ssh-host-key"] + [
        "host/fw/api-key"]
    out = check(site, inv, ["anchor1"], run)
    assert out.refusals == [
        "the run's slots differ from the model's for its hosts (not in the run: "
        "host/anchor1/ssh-host-key; not the model's: host/fw/api-key); the gate takes the "
        "run's set"]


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



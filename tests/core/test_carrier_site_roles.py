"""A play target's site roles run on its carrier, against the target over ssh: the load's
rules, the carrier's key slot, the play's plan and the role's remote mode. No ssh connection
is made here."""

from __future__ import annotations

import json
import re
import shutil
from argparse import Namespace
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

from fundament_cli.converge import play as play_module
from fundament_cli.converge import targets
from fundament_cli.converge.ansible_cfg import PLAY_VARS
from fundament_cli.converge.cli import Context
from fundament_cli.converge.errors import Refused
from fundament_model import ModelError, load_site
from fundament_model.inventory import inventory
from fundament_model.profile_table import (
    carried_refs,
    carried_targets,
    params_for,
    site_role_list,
)
from fundament_model.secret_slots import derive, host_slots, run_slots
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "linux" / "roles"
        / "site_role")
PLAYBOOK = (ROOT / "collections" / "ansible_collections" / "fundament" / "linux" / "playbooks"
            / "site_roles.yml")
ARM = "example.site.arm_files"
KEY = "host/jump/carrier-key"


@pytest.fixture
def copy(tmp_path):
    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root)
    return root


def _arm(root: Path, host: str = "robot1") -> None:
    """A site role on a class the play target robot1 (behind jump) or `host` carries."""
    role = root / "collections/ansible_collections/example/site/roles/arm_files"
    (role / "meta").mkdir(parents=True)
    (role / "tasks").mkdir()
    (role / "meta/argument_specs.yml").write_text(
        "---\nargument_specs:\n  main:\n    short_description: Lab files on an arm.\n"
        "    options:\n      arm_files_proxy: {type: str, default: '', description: The proxy.}\n")
    (role / "tasks/main.yml").write_text("---\n- name: Nothing\n  ansible.builtin.meta: noop\n")
    with open(root / "catalogue/classes.yml", "a") as f:
        f.write("arm:\n  description: A vendor arm behind its carrier.\n  profiles: [arm]\n")
    profiles = root / "catalogue/profiles.yml"
    profiles.write_text(profiles.read_text().replace(
        "profiles:\n", f"profiles:\n  arm:\n    - {{role: {ARM}, phase: service}}\n", 1))
    path = root / "hosts" / f"{host}.yml"
    text = path.read_text()
    path.write_text(text.replace("classes: [", "classes: [arm, ", 1) if "classes: [" in text
                    else text + "classes: [arm]\n")


def _half(root: Path) -> None:
    _private, public = SshKey().generate({})
    folder = root / "public/host/jump"
    folder.mkdir(parents=True)
    (folder / "carrier-key.pub").write_bytes(public.public_half + b"\n")


def test_a_site_row_on_a_play_target_loads_and_the_converge_never_runs_it(copy):
    _arm(copy)
    site = load_site(copy)
    inv = inventory(site)
    assert inv.hosts["robot1"]["fundament_roles"] == []
    assert ARM not in {r["role"] for r in inv.hosts["jump"]["fundament_roles"]}
    rows = targets.tier_roles(site, inv)
    assert ARM not in {e.role for tier in rows.values() for e in tier}


def _arm_bound(root: Path, *keys: str) -> None:
    """`arm_files` on robot1 with `keys` bound from the model's entity names."""
    _arm(root)
    profiles = root / "catalogue/profiles.yml"
    profiles.write_text(profiles.read_text().replace(
        "phase: service}", "phase: service, bind: [site_services, site_segments, site_hosts]}", 1))
    _bound_keys(root, *keys)


def _bound_keys(root: Path, *keys: str) -> None:
    meta = root / "collections/ansible_collections/example/site/roles/arm_files/meta"
    options = {f"arm_files_{k}": {"type": "str", "required": True, "description": "Bound."}
               for k in keys}
    (meta / "argument_specs.yml").write_text(yaml.safe_dump({"argument_specs": {"main": {
        "short_description": "Lab files on an arm.", "options": options}}}))
    (meta / "fundament.yml").write_text(yaml.safe_dump({"bound": sorted(options)}))


def test_a_site_roles_param_bound_to_the_model_follows_the_model(copy):
    keys = ("service_handbook_address", "segment_backend_prefix", "host_jump__backend_address")
    _arm_bound(copy, *keys)

    def bound() -> list[str]:
        values = params_for(load_site(copy), "robot1")
        return [values[f"{ARM}.arm_files_{k}"].value for k in keys]

    assert bound() == ["198.51.100.2", "198.51.100.0/26", "198.51.100.3"]
    copy_text = (copy / "services.yml").read_text()
    (copy / "services.yml").write_text(copy_text.replace(
        "  provided_by: {host: store}\n  segments: [backend]\n  endpoints:",
        "  provided_by: {host: jump}\n  segments: [backend]\n  endpoints:", 1))
    segments = (copy / "segments.yml").read_text()
    (copy / "segments.yml").write_text(segments.replace("198.51.100.0/26", "198.51.100.0/27", 1))
    assert bound() == ["198.51.100.3", "198.51.100.0/27", "198.51.100.3"]
    _bound_keys(copy, "service_nowhere_address")
    with pytest.raises(ModelError, match="arm_files_service_nowhere_address: the binding has no"):
        load_site(copy)


def test_a_site_row_on_a_host_neither_managed_nor_a_play_target_is_refused(copy):
    _arm(copy, "vm1")
    with pytest.raises(ModelError, match=re.escape(
            f"host vm1: site role {ARM} reaches a host that is neither managed nor a play "
            "target")):
        load_site(copy)


def test_a_play_targets_site_roles_need_a_carrier(copy):
    _arm(copy)
    path = copy / "hosts/robot1.yml"
    path.write_text(path.read_text().replace("reach: {via: jump}\n", ""))
    with pytest.raises(ModelError, match=re.escape(
            "host robot1: its site roles run on its carrier, and it names none")):
        load_site(copy)


def test_the_carrier_key_derives_only_for_a_carrier_of_site_rows(copy):
    assert KEY not in {d.ref for d in derive(load_site(EXAMPLE))[0]}
    _arm(copy)
    path = copy / "hosts/robot1.yml"
    path.write_text(path.read_text().replace("become: none", "become: sudo-password"))
    site = load_site(copy)
    slot = {d.ref: d.slot for d in derive(site)[0]}[KEY]
    assert (slot.kind, slot.gate, slot.generator) == ("blob", "generate", "ssh-key")
    # The carrier renders the target's become password in the play; its converge gates it not.
    assert "host/robot1/become-password" in host_slots(site, "jump")
    assert "host/robot1/become-password" not in run_slots(site, ["jump"])
    assert KEY in run_slots(site, ["jump"])
    assert any(f.startswith("host jump: public/host/jump/carrier-key.pub is missing")
               for f in site.findings)
    _half(copy)
    assert not any("carrier-key" in f for f in load_site(copy).findings)


def test_a_play_target_is_carried_only_for_a_site_role(copy):
    # An appliance behind jump with product rows only: they run by its own playbooks.
    path = copy / "hosts/fw.yml"
    path.write_text(path.read_text() + "login: {user: root, become: none}\nreach: {via: jump}\n")
    site = load_site(copy)
    assert carried_targets(site, "jump") == ()
    assert KEY not in {d.ref for d in derive(site)[0]}
    assert not any("carrier-key" in f for f in site.findings)
    assert not {r for r in host_slots(site, "jump") if r.startswith("host/fw/")}
    # A site role bound to it makes it carried; its product rows still never reach the play.
    _arm(copy, "fw")
    site = load_site(copy)
    assert carried_targets(site, "jump") == ("fw",)
    assert KEY in {d.ref for d in derive(site)[0]}
    assert [e.role for e in site_role_list(site, "fw")] == [ARM]
    assert not {r for r in carried_refs(site, "jump") if r.startswith("host/fw/api-")}


def _plan(copy: Path, tmp_path: Path, monkeypatch) -> tuple[dict, Path]:
    """`fundament play linux.site_roles -e host=robot1` up to the child: its plan and run files."""
    site = load_site(copy)
    run = tmp_path / "run"
    run.mkdir()
    seen = {}

    def run_playbook(site_text, facts, plan_of):
        ctx = Context(site, inventory(site), copy, copy, "c", "r", run, ROOT / "collections")
        plan = plan_of(ctx)
        plan.write(run)
        seen["hosts"] = plan.hosts
        return 0

    monkeypatch.setattr(play_module, "run_playbook", run_playbook)
    args = Namespace(playbook="linux.site_roles", extra=["host=robot1"], check=False, at=None,
                     diff=False, site=str(copy))
    play_module.play(args, {})
    return {**seen, **DataLoader().load_from_file(str(run / PLAY_VARS))}, run


def test_the_play_targets_the_carrier_and_stages_the_target_over_ssh(copy, tmp_path,
                                                                     monkeypatch):
    _arm(copy)
    _half(copy)
    plan, run = _plan(copy, tmp_path, monkeypatch)
    entry = plan["fundament_play"]["site_roles"]["robot1"]
    assert plan["hosts"] == ("robot1",)  # its host-key slot must be imported before the play
    assert entry["carrier"] == "jump" and [r["role"] for r in entry["rows"]] == [ARM]
    target = entry["target"]
    assert {k: target[k] for k in ("host", "address", "user", "become", "key_ref")} == {
        "host": "robot1", "address": "198.51.100.10", "user": "robot", "become": "none",
        "key_ref": KEY}
    assert target["known_hosts"] == str(run / "known_hosts.seed")
    assert (run / "site-params/robot1" / f"{ARM}.yml").is_file()
    assert json.loads((run / "site-params/robot1/connection.refs.json").read_text()) == {}
    # The play's hosts: the carrier, never the target.
    hosts = yaml.safe_load(PLAYBOOK.read_text())[0]["hosts"]
    templar = Templar(loader=DataLoader(), variables=plan)
    assert templar.template(trust_as_template(hosts)).strip() == "jump"


def test_the_play_refuses_a_carrier_without_its_public_half(copy, tmp_path, monkeypatch):
    _arm(copy)
    with pytest.raises(Refused, match=re.escape("public/host/jump/carrier-key.pub is missing")):
        _plan(copy, tmp_path, monkeypatch)


def _tasks() -> dict[str, dict]:
    out: dict[str, dict] = {}

    def walk(tasks):
        for task in tasks:
            out[task["name"]] = task
            for key in ("block", "rescue", "always"):
                walk(task.get(key, []))

    walk(DataLoader().load_from_file(str(ROLE / "tasks" / "main.yml"), trusted_as_template=True))
    return out


def test_the_inner_run_reaches_the_target_by_ssh_with_the_staged_key_and_no_agent(tmp_path):
    from ansible.plugins.loader import init_plugin_loader

    init_plugin_loader()
    tasks = _tasks()
    for name in ("Run the role against the play target", "Run the role against the play "
                 "target in check mode"):
        argv = tasks[name]["ansible.builtin.command"]["argv"]
        assert argv[argv.index("-c") + 1] == "ssh"
        assert argv[argv.index("-i") + 1] == "{{ site_role_target.host }},"
        assert "@connection.yml" in argv
    for name in ("Run the role", "Run the role in check mode"):  # the local mode stays
        argv = tasks[name]["ansible.builtin.command"]["argv"]
        assert argv[argv.index("-c") + 1] == "local"
    key = tasks["Deliver the carrier's key to the stage"]["fundament.core.secret_file"]
    assert (key["mode"], key["owner"]) == ("0600", "root")
    seed = tmp_path / "known_hosts.seed"
    seed.write_text("robot1 ssh-ed25519 AAAAone\nother ssh-ed25519 AAAAtwo\n")
    stage = "/var/lib/fundament/site-role"
    variables = {"site_role_stage": stage, "site_role_log": "/var/log/l",
                 "ansible_diff_mode": False, "site_role_copy": {"takes_secrets": False},
                 "site_role_remote": True, "site_role_target": {
                     "host": "robot1", "address": "198.51.100.10", "user": "robot",
                     "become": "sudo", "requiretty": False, "known_hosts": str(seed)}}

    def render(name: str) -> str:
        return Templar(loader=DataLoader(), variables=variables).template(
            trust_as_template((ROLE / "templates" / name).read_text()))

    config = render("ssh_config.j2")
    for line in ("Host robot1", "HostName 198.51.100.10", "User robot", "HostKeyAlias robot1",
                 f"IdentityFile {stage}/key", "IdentityAgent none", "ForwardAgent no",
                 "StrictHostKeyChecking yes", f"UserKnownHostsFile {stage}/known_hosts"):
        assert f"  {line}\n" in config or config.startswith(f"{line}\n") or f"\n{line}\n" in config
    assert "ForwardAgent yes" not in config
    pin = tasks["Pin the play target's host key lines"]
    lines = Templar(loader=DataLoader(), variables=variables).template(pin["loop"])
    kept = [line for line in lines if Templar(loader=DataLoader(), variables={
        **variables, "site_role_host_key": line}).evaluate_conditional(pin["when"])]
    assert kept == ["robot1 ssh-ed25519 AAAAone"]
    assert pin["ansible.builtin.known_hosts"]["path"] == "{{ site_role_stage }}/known_hosts"
    cfg = render("ansible.cfg.j2")
    assert f"ssh_args = -F {stage}/ssh_config" in cfg and "become = True" in cfg

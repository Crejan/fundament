"""On the controller (the implicit localhost) the secret lookup renders a provider slot only
for a play whose run declares it: `fundament play` writes the play's `controller_refs`, a
converge writes none. The run files come from the play runner up to the child; no play runs
and no store opens."""

from __future__ import annotations

import re
from argparse import Namespace
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader

from fundament_cli.converge import play as play_module
from fundament_cli.converge.ansible_cfg import PLAY_VARS
from fundament_cli.converge.cli import Context
from fundament_model import (
    controller_refs,
    host_slots,
    load_site,
    provider_credential,
    provision_inputs,
    public_dns_inputs,
    run_slots,
    web_deploy_inputs,
)
from fundament_model.hosted import admin_key_ref, hosted_ldap
from fundament_model.inventory import inventory
from fundament_model.leaver import asks
from fundament_model.mesh import mesh_inputs
from fundament_model.secret_slots import derive

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
COLLECTIONS = ROOT / "collections" / "ansible_collections" / "fundament"
REFUSED = "not a provider slot this run's controller tasks read"


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


@pytest.fixture
def play_vars(tmp_path, monkeypatch):
    """What `fundament play <playbook>` hands a task on the controller."""
    # The agent-session refusal has its own test; here the run stops before the child.
    monkeypatch.setattr(play_module, "agent_refusal", lambda playbook: None)

    def run(fixture: str, playbook: str) -> dict:
        site_dir, out = SITES / fixture, tmp_path / playbook
        out.mkdir()
        site = load_site(site_dir)

        def run_playbook(site_text, facts, plan_of):
            ctx = Context(site, inventory(site), site_dir, site_dir, "c", "r", out,
                          ROOT / "collections")
            plan_of(ctx).write(out)
            return 0

        monkeypatch.setattr(play_module, "run_playbook", run_playbook)
        play_module.play(Namespace(playbook=playbook, extra=[], check=False, diff=False, at=None,
                                   site=str(site_dir)), {})
        return {**DataLoader().load_from_file(str(out / PLAY_VARS)),
                "fundament_site_dir": str(site_dir), "inventory_hostname": "localhost"}

    return run


def converge_vars(fixture: str) -> dict:
    """A converge's task on the controller: a delegated secret action, or a lookup there."""
    site = load_site(SITES / fixture)
    return {"fundament_site_dir": str(SITES / fixture), "inventory_hostname": "localhost",
            "fundament_run": {"slots": list(run_slots(site, list(site.hosts)))}}


def test_mesh_admin_token_is_read_by_the_mesh_plays_alone(play_vars):
    """The management token, an admin of the whole mesh account, is in no host's scope and no
    converge's gate; on the controller the mesh inventory's run renders it, a converge's or
    another play's controller task is refused before the store."""
    from ansible.errors import AnsibleLookupError
    from ansible.plugins.loader import lookup_loader
    from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (
        scope_refusal,
    )

    site = load_site(SITES / "example-two")
    token = mesh_inputs(site)["token_ref"]
    assert not any(token in host_slots(site, h) for h in site.hosts)
    assert token not in run_slots(site, list(site.hosts))
    assert scope_refusal(play_vars("example-two", "network.mesh_inventory"), token) is None
    lookup = lookup_loader.get("fundament.core.secret")
    for variables in (converge_vars("example-two"),
                      play_vars("example-two", "cloud.list_cloud_bases")):
        with pytest.raises(AnsibleLookupError, match=f"secret: {token}: {REFUSED}"):
            lookup.run([token], variables)


@pytest.mark.parametrize("fixture", ["example", "example-two", "example-hosted"])
def test_a_controller_play_reads_the_provider_slots_its_run_declares_alone(play_vars, fixture):
    """Each play's declaration admits every provider slot it names and no other one of the
    site; a converge's admits none."""
    from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (
        scope_refusal,
    )

    site = load_site(SITES / fixture)
    provider = {str(d.ref) for d in derive(site)[0] if str(d.ref).startswith("site/provider/")}
    plays = controller_refs(site)
    assert plays
    for play, refs in plays.items():
        variables = play_vars(fixture, play)
        assert [r for r in refs if scope_refusal(variables, r)] == [], play
        assert all(REFUSED in scope_refusal(variables, r) for r in provider - refs), play
    assert all(REFUSED in scope_refusal(converge_vars(fixture), r) for r in provider)


def test_a_controller_play_loses_no_slot_its_model_query_hands_the_lookup():
    """What the cloud and deploy playbooks bind their secret lookups from is declared."""
    site = load_site(SITES / "example")
    plays = controller_refs(site)
    placed = provision_inputs(site, "spoke1")
    assert {placed["token_ref"], placed["dns"]["token_ref"]} <= plays["cloud.provision"]
    assert placed["token_ref"] in plays["cloud.build_cloud_node_image"]
    assert {placed["token_ref"], placed["dns"]["token_ref"]} <= plays["cloud.delete_cloud_vm"]
    assert public_dns_inputs(site)["token_ref"] in plays["cloud.sync_public_dns"]
    assert web_deploy_inputs(site, "pages")["key_ref"] in plays["cloud.web_deploy"]


# -- what the playbooks themselves read ----------------------------------------------------------

# The actions that ask the gate before they read: every one of them, from their sources.
GATED = {p.stem for p in COLLECTIONS.glob("*/plugins/action/*.py")
         if "scope_refusal(" in p.read_text(encoding="utf-8")}
LOOKUP = re.compile(r"""fundament\.core\.secret['"]\s*,\s*([^)]+)\)""")
# `add_host` names that are always a model host. Any other templated name may be the controller.
MODEL_HOSTS = {"{{ vpn_asked.host }}", "{{ item.host }}", "{{ item.name }}"}


def _short(key: str) -> str:
    return key.rsplit(".", 1)[-1]


def _argument(task: dict, *names: str) -> object:
    return next((value for key, value in task.items() if _short(key) in names), None)


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _reads(task: dict, directory: Path) -> Iterator[str]:
    """What a task asks the gate for: the ref a lookup or `secret_file` is handed, as written,
    or the name of an action that finds its ref in the model."""
    texts = list(_strings({k: v for k, v in task.items()
                           if k not in ("block", "rescue", "always")}))
    template = _argument(task, "template")
    if template and "{{" not in template["src"]:
        texts.append((directory / template["src"]).read_text(encoding="utf-8"))
    for text in texts:
        yield from (ref.strip() for ref in LOOKUP.findall(text))
    for key, args in task.items():
        if _short(key) in GATED:
            ref = args.get("ref") if isinstance(args, dict) else None
            yield ref.strip("{} ") if ref else _short(key)


def _flat(tasks: list) -> Iterator[dict]:
    for task in tasks:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _flat(task.get(key) or [])


def _role_reads(name: str, seen: set[str]) -> Iterator[str]:
    """The gated reads anywhere in a product role and in the roles it runs: every task file,
    template, default and variable, whichever of them a run takes."""
    assert "{{" not in name, f"a controller task runs the role {name}: this check cannot read it"
    if name in seen:
        return
    seen.add(name)
    namespace, collection, role = name.split(".")
    assert namespace == "fundament", name
    root = COLLECTIONS / collection / "roles" / role
    assert (root / "tasks").is_dir(), name
    for path in sorted(root.glob("tasks/**/*.yml")):
        for task in _flat(yaml.safe_load(path.read_text(encoding="utf-8")) or []):
            yield from _reads(task, root / "templates")
            if run := _argument(task, "include_role", "import_role"):
                yield from _role_reads(run["name"], seen)
    for path in sorted(p for kind in ("templates", "defaults", "vars")
                       for p in root.glob(f"{kind}/**/*") if p.is_file()):
        yield from (ref.strip() for ref in LOOKUP.findall(path.read_text(encoding="utf-8")))


class Playbook:
    """The gated reads of one playbook's tasks on the controller, includes followed."""

    def __init__(self, path: Path, controller_asks: set[str]):
        self.controller_asks = controller_asks
        self.groups: set[str] = set()  # those `add_host` may have put the controller in
        self.reads: set[str] = set()
        self._playbook(path)

    def _playbook(self, path: Path) -> None:
        for play in yaml.safe_load(path.read_text(encoding="utf-8")):
            if imported := _argument(play, "import_playbook"):
                if imported.startswith("fundament."):
                    _, collection, name = imported.split(".")
                    self._playbook(COLLECTIONS / collection / "playbooks" / f"{name}.yml")
                else:
                    self._playbook(path.parent / imported)
                continue
            controller = play["hosts"] == "localhost" or play["hosts"] in self.groups
            lists = ("pre_tasks", "roles", "tasks", "post_tasks", "handlers")
            if controller:
                assert not play.get("roles"), f"{path}: a controller play runs a role"
                self.reads.update(_reads({k: v for k, v in play.items() if k not in lists},
                                         path.parent))
            for key in lists:
                if key != "roles":
                    self._tasks(play.get(key) or [], path.parent, path.parent, controller)

    def _tasks(self, tasks: list, directory: Path, playbooks: Path, controller: bool) -> None:
        """`directory` is where an include looks, `playbooks` where a template does."""
        for task in tasks:
            here = controller or task.get("delegate_to") == "localhost"
            if added := _argument(task, "add_host"):
                name = added["name"]
                itself = name == "{{ inventory_hostname }}"
                if (controller if itself else
                        name == "localhost" or ("{{" in name and name not in MODEL_HOSTS)):
                    self.groups.update([added["groups"]] if added.get("groups") else [])
            if here:
                self.reads.update(_reads(task, playbooks))
                if run := _argument(task, "include_role", "import_role"):
                    self.reads.update(_role_reads(run["name"], set()))
            for key in ("block", "rescue", "always"):
                self._tasks(task.get(key) or [], directory, playbooks, here)
            if included := _argument(task, "include_tasks", "import_tasks"):
                # A holder's file on the controller: only for a holder the model asks there.
                asked = re.fullmatch(r"ask\.file == '(\w+)'", str(task.get("when")))
                if here and asked and asked[1] not in self.controller_asks:
                    continue
                file = directory / (included["file"] if isinstance(included, dict) else included)
                self._tasks(yaml.safe_load(file.read_text(encoding="utf-8")), file.parent,
                            playbooks, here)


def _people_key(site) -> set[str]:
    hosted = hosted_ldap(site)
    return {admin_key_ref(hosted.name)} if hosted is not None else set()


def _placements(site) -> list[dict]:
    return [provision_inputs(site, name) for name, h in site.hosts.items() if h.cloud]


def _public_dns(site) -> set[str]:
    return {i["dns"]["token_ref"] for i in _placements(site) if i.get("dns")} | (
        {public_dns_inputs(site)["token_ref"]}
        if any(p.get("type") == "public-dns" for p in site.info.providers.values()) else set())


# What each read, as a playbook writes it, is on a site: the model query the playbook binds it
# from. A read that is not here fails the check until its slots are named.
SLOTS = {
    "workspace_person": _people_key,
    "mesh.token_ref": lambda site: {mesh_inputs(site)["token_ref"]} if any(
        p.get("type") == "mesh" for p in site.info.providers.values()) else set(),
    "cloud_inputs.token_ref": lambda site: {i["token_ref"] for i in _placements(site)},
    "cloud_inputs.dns.token_ref": _public_dns,
    "cloud_dns.token_ref": _public_dns,
    "web_deploy.key_ref": lambda site: {
        web_deploy_inputs(site, name)["key_ref"] for name, svc in site.services.items()
        if svc.type == "static-site"
        and any("target" in s for s in (svc.params.get("sites") or {}).values())},
}
# The one play that binds `cloud_inputs` from every account, not from a placement.
PLAY_SLOTS = {("cloud.list_cloud_bases", "cloud_inputs.token_ref"): lambda site: {
    provider_credential(site, name, account)["token_ref"]
    for name, p in site.info.providers.items() if p.get("type") == "cloud"
    for account in p.get("accounts") or {}}}


def test_every_secret_a_controller_task_reads_is_declared_for_its_play():
    """The gate refuses on the controller what `controller_refs` does not name for the play, so
    a read it lacks fails only when an operator runs the play. Every playbook of the release is
    read, and every secret its controller tasks ask the gate for is declared for it, on each
    fixture site that has the slot."""
    sites = {name: load_site(SITES / name)
             for name in ("example", "example-two", "example-hosted")}
    controller_asks = {a["file"] for site in sites.values() for login in site.persons
                       for a in asks(site, login) if a["target"] == "localhost"}
    reads = {f"{path.parents[1].name}.{path.stem}": Playbook(path, controller_asks).reads
             for path in sorted(COLLECTIONS.glob("*/playbooks/*.yml"))}
    assert GATED and any(reads.values())
    for path in COLLECTIONS.glob("*/roles/*/tasks/**/*.yml"):
        for task in _flat(yaml.safe_load(path.read_text(encoding="utf-8")) or []):
            assert not (task.get("delegate_to") == "localhost" and list(_reads(task, path.parent))
                        ), f"{path}: a role reads a secret on the controller, unseen here"

    undeclared, found = [], set()
    for play, expressions in reads.items():
        for expression in sorted(expressions):
            slots_of = PLAY_SLOTS.get((play, expression)) or SLOTS.get(expression)
            assert slots_of, f"{play} reads {expression} on the controller: name its slots"
            for name, site in sites.items():
                slots = slots_of(site)
                found.update([(play, expression)] if slots else [])
                declared = controller_refs(site).get(play, frozenset())
                undeclared += [f"{play} on {name}: {ref}" for ref in sorted(slots - declared)]
    assert not undeclared, "read on the controller, not declared:\n" + "\n".join(undeclared)
    # A read that no fixture site has a slot for was not checked at all.
    assert found == {(play, e) for play, expressions in reads.items() for e in expressions}

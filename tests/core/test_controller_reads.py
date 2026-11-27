"""On the controller (the implicit localhost) the secret lookup renders a provider slot only
for a play whose run declares it: `fundament play` writes the play's `controller_refs`, a
converge writes none. The run files come from the play runner up to the child; no play runs
and no store opens."""

from __future__ import annotations

from argparse import Namespace
from pathlib import Path

import pytest
from ansible.parsing.dataloader import DataLoader

from fundament_cli.converge import play as play_module
from fundament_cli.converge.ansible_cfg import PLAY_VARS
from fundament_cli.converge.cli import Context
from fundament_model import (
    controller_refs,
    host_slots,
    load_site,
    provision_inputs,
    public_dns_inputs,
    run_slots,
    web_deploy_inputs,
)
from fundament_model.inventory import inventory
from fundament_model.mesh import mesh_inputs
from fundament_model.secret_slots import derive

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
REFUSED = "not a provider slot this run's controller tasks read"


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


@pytest.fixture
def play_vars(tmp_path, monkeypatch):
    """What `fundament play SITE <playbook>` hands a task on the controller."""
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
        play_module.play(Namespace(playbook=playbook, extra=[], check=False, diff=False,
                                   site_dir=str(site_dir)), {})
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
    assert placed["token_ref"] in plays["cloud.delete_cloud_vm"]
    assert public_dns_inputs(site)["token_ref"] in plays["cloud.sync_public_dns"]
    assert web_deploy_inputs(site, "pages")["key_ref"] in plays["cloud.web_deploy"]

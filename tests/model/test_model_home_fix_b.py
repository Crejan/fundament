"""home-fix-b: the cluster, guest backup and mesh peer bindings, their predicates and rows,
the cluster key slot and the mesh peer's slot scope, the deploy query."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, host_slots, web_deploy_inputs
from fundament_model.bindings import (
    Lookup,
    Refusal,
    bind_admin_keys,
    bind_mesh_peer,
    bind_proxmox_backup_job,
    bind_proxmox_cluster,
)
from fundament_model.profile_table import PREDICATES, role_list

KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleClusterKey root@%s"
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleHostKey%s root@%s"


def _publish(copy, host: str, key: str, line: str) -> None:
    path = copy.root / "public" / "host" / host
    path.mkdir(parents=True, exist_ok=True)
    (path / f"{key}.pub").write_text(line + "\n")


def test_predicates_and_rows(site, second):
    member, qnetd = PREDICATES["cluster_member"], PREDICATES["qnetd_provider"]
    jobs = PREDICATES["guest_backup_jobs"]
    assert member(second, "hv2") and not member(site, "hv1")
    assert qnetd(second, "quorum") and not qnetd(second, "hv1")
    assert jobs(second, "hv1") and not jobs(second, "hv2")
    assert PREDICATES["mesh_peer"](second, "hv1") and not PREDICATES["mesh_peer"](second, "hv2")
    roles = [r.role for r in role_list(second, "hv1")]
    assert roles.index("fundament.linux.admin_keys") < roles.index("fundament.virt.proxmox_cluster")
    assert roles.index("fundament.virt.proxmox_cluster") < roles.index(
        "fundament.virt.container_state_datasets")
    assert "fundament.virt.proxmox_backup_job" in roles and "fundament.network.mesh_peer" in roles
    assert "fundament.virt.qnetd" in [r.role for r in role_list(second, "quorum")]
    assert "fundament.virt.proxmox_cluster" not in [r.role for r in role_list(site, "hv1")]


def test_the_cluster_key_slot_takes_an_rsa_import_and_refuses_ed25519(second, tmp_path,
                                                                        monkeypatch):
    """fix-6: pvecm makes root's id_rsa as an rsa key, so an existing member's key imports
    with `put` (2048 bits, what older pvecm made, included) while `init` makes 4096; an
    ed25519 key is refused naming rsa."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
    from secret_fakes import build_store, sandboxed

    from fundament_model.secret_slots import derive
    from fundament_secrets import GeneratorError

    ref = "host/hv2/cluster-key"
    (slot,) = [d for d in derive(second)[0] if d.ref == ref]
    assert (slot.slot.generator, dict(slot.slot.params)) == ("ssh-key", {"type": "rsa",
                                                                        "bits": 4096})
    store = build_store(sandboxed(tmp_path, monkeypatch), slots=(slot,),
                        entities={"host": frozenset({"hv2"})})

    def pem(key):
        return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH,
                                 serialization.NoEncryption())

    with pytest.raises(GeneratorError, match=f"{ref}: .*takes type rsa, the key is ed25519"):
        store.put(ref, pem(ed25519.Ed25519PrivateKey.generate()))
    assert not store.exists(ref)
    store.put(ref, pem(rsa.generate_private_key(65537, 2048)))
    assert store.public_path(ref).read_text().startswith("ssh-rsa ")


def test_the_cluster_key_slot_derives_per_member_and_the_mesh_peer_reads_its_provider(second):
    assert "host/hv2/cluster-key" in host_slots(second, "hv2")
    assert "host/quorum/cluster-key" not in host_slots(second, "quorum")
    assert "site/provider/overlay/setup-key" in host_slots(second, "hv1")
    assert "site/provider/overlay/setup-key" not in host_slots(second, "hv2")


def test_the_cluster_binding_refuses_without_the_public_halves(copy_two):
    for host in ("hv1", "hv2"):
        (copy_two.root / "public" / "host" / host / "cluster-key.pub").unlink()
    (copy_two.root / "public" / "host" / "hv1" / "ssh-host-key.pub").unlink()
    loaded = copy_two.load()
    bound = bind_proxmox_cluster(loaded, "hv2")
    assert isinstance(bound["proxmox_cluster_key_public"], Refusal)
    assert isinstance(bound["proxmox_cluster_known_hosts"], Refusal)
    assert "fundament secret init host/hv2/cluster-key" in bound["proxmox_cluster_key_public"].why
    assert bind_admin_keys(loaded, "quorum")["admin_keys_cluster_keys"] == []


def test_the_cluster_binding(copy_two):
    for host in ("hv1", "hv2"):
        _publish(copy_two, host, "cluster-key", KEY % host)
        _publish(copy_two, host, "ssh-host-key", HOST_KEY % (host, host))
    loaded = copy_two.load()
    master, joiner = bind_proxmox_cluster(loaded, "hv1"), bind_proxmox_cluster(loaded, "hv2")
    assert master["proxmox_cluster_create"] and not joiner["proxmox_cluster_create"]
    assert master["proxmox_cluster_name"] == "pair" and master["proxmox_cluster_ha"] is True
    assert joiner["proxmox_cluster_key_ref"] == "host/hv2/cluster-key"
    assert joiner["proxmox_cluster_key_public"] == KEY % "hv2"
    members = master["proxmox_cluster_members"]
    assert set(members) == {"hv1", "hv2"}
    assert all(re.fullmatch(r"[0-9.]+", a) for a in members.values())
    assert joiner["proxmox_cluster_master_address"] == members["hv1"]
    assert joiner["proxmox_cluster_link_address"] == members["hv2"]
    # the joiner trusts the master, the master the quorum device; every member installs the client
    assert joiner["proxmox_cluster_known_hosts"] == {
        members["hv1"]: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleHostKeyhv1"}
    device = master["proxmox_cluster_quorum_device"]
    assert list(master["proxmox_cluster_known_hosts"]) == [device]
    assert master["proxmox_cluster_known_hosts"][device].startswith(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleHostKeyquorum")
    assert joiner["proxmox_cluster_quorum_device"] == master["proxmox_cluster_quorum_device"] != ""
    # root's key file on every member and on the device holds every member's cluster key
    for host in ("hv1", "hv2", "quorum"):
        keys = bind_admin_keys(loaded, host)["admin_keys_cluster_keys"]
        assert keys == [KEY % "hv1", KEY % "hv2"]
    assert bind_admin_keys(loaded, "store")["admin_keys_cluster_keys"] == []


def test_the_backup_job_binding(site, second, copy):
    bound = bind_proxmox_backup_job(second, "hv1")
    job = bound["proxmox_backup_job_jobs"]["nightly"]
    assert (job["all"], job["vmids"], job["exclude"], job["prune"], job["mailto"]) == (
        True, [], [second.hosts["quorum"].placement.vmid, 900], "keep-daily=7,keep-weekly=4",
        "ops@example.net")  # fix-3: 900 is a guest the model does not hold, excluded by id
    assert bound["proxmox_backup_job_storages"] == {}  # a dir storage is the storage phase's
    weekly = bind_proxmox_backup_job(site, "hv1")
    job = weekly["proxmox_backup_job_jobs"]["weekly"]
    assert (job["all"], job["vmids"], job["bwlimit"], job["storage"]) == (
        False, [site.hosts["jump"].placement.vmid], 51200, "local")
    # onto the NFS share the node mounts: the share's server on the segment both hold
    copy.replace("virt.yml", "storage: local\n    schedule: \"Sun 03:00\"",
                 "storage: scratch\n    schedule: \"Sun 03:00\"")
    store = bind_proxmox_backup_job(copy.load(), "hv1")["proxmox_backup_job_storages"]["scratch"]
    assert (store["export"], store["content"], store["nodes"], store["prune"]) == (
        "/srv/scratch", ["backup"], ["hv1"], "keep-last=2")
    assert re.fullmatch(r"[0-9.]+", store["server"])  # the mount table's source


def test_the_mesh_peer_binding(second, copy_two):
    bound = bind_mesh_peer(second, "hv1")
    assert bound["mesh_peer_setup_key"] == Lookup("site/provider/overlay/setup-key")
    assert bound["mesh_peer_management_url"] == "https://mesh.example.net"
    assert bound["mesh_peer_hostname"] == "hv1" and bound["mesh_peer_exit_node"] is False
    admin = second.segments["admin"]
    assert bound["mesh_peer_routes"] == [str(admin.prefix), str(admin.prefix6)]
    copy_two.replace("site.yml", "driver: netbird", "driver: other")
    other = copy_two.load()
    assert PREDICATES["mesh_peer"](other, "hv1")
    assert isinstance(bind_mesh_peer(other, "hv1")["mesh_peer_setup_key"], Refusal)


def test_the_deploy_query(site, copy):
    inputs = web_deploy_inputs(site, "pages")
    assert (inputs["site"], inputs["git"], inputs["ref"], inputs["build"], inputs["dist"]) == (
        "handbook", "https://git.example.org/handbook.git", "main", "build", "dist")
    assert (inputs["host"], inputs["account"], inputs["docroot"], inputs["transport"],
            inputs["keep"], inputs["key_ref"]) == (
        "web.example.net", "site", "htdocs", "sftp", ["downloads"],
        "site/provider/webspace/deploy-key")
    assert inputs["known_hosts"][0].startswith("web.example.net ssh-ed25519 ")
    with pytest.raises(ModelError, match="wiki is no static-site service"):
        web_deploy_inputs(site, "wiki")
    with pytest.raises(ModelError, match="one site with a target is deployed; it has none"):
        web_deploy_inputs(site, "handbook")
    copy.replace("services.yml", ",\n                 source: {git: \"https://git.example.org/"
                 "handbook.git\", build: build, dist: dist}", "")
    with pytest.raises(ModelError, match="no source"):
        web_deploy_inputs(copy.load(), "pages")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("site.yml", "docroot: htdocs", "docroot: /htdocs",
     "docroot is a relative path of plain segments"),
    ("site.yml", "keep: [downloads]", "keep: [\"down loads\"]",
     "keep entry 'down loads' is one plain name"),
    ("site.yml", "web.example.net ssh-ed25519", "other.example.net ssh-ed25519",
     "known_hosts is a list of the host's key lines"),
    ("services.yml", "build: build", "build: \"make build\"",
     "source: build 'make build' is not a valid name"),
    ("services.yml", "dist: dist", "dist: ../dist", "source: dist '../dist' is not a valid name"),
    ("services.yml", "https://git.example.org/handbook.git", "ftp://git.example.org/handbook.git",
     "source: git 'ftp://git.example.org/handbook.git' is not a valid name"),
])
def test_deploy_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()

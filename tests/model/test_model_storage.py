"""Storage and backups (R3.7): pools, datasets, shares, snapshots, volumes, backups.yml."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    backups_on,
    dataset_properties,
    datasets_on,
    export_options,
    guest,
    pools_on,
    prompt_guests,
    restorable,
    shares_on,
    snapshot_policy,
    volumes_on,
)
from fundament_model.datasets import Restorable


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_pools(site, second):
    (tank, vault) = pools_on(site, "hv1")
    assert tank.layout == {"vdev": "mirror", "drives": (
        "/dev/disk/by-id/ata-EXAMPLE-0001", "/dev/disk/by-id/ata-EXAMPLE-0002")}
    assert (tank.options, tank.properties, tank.key) == (
        {"ashift": 12}, {"compression": "zstd", "sync": "standard"}, "file")
    assert (vault.key, vault.layout) == ("prompt", None)
    assert pools_on(second, "hv1")[0].key == "none"


def test_datasets_and_their_properties(site):
    assert [d.name for d in datasets_on(site, "hv1")] == [
        "tank/certs", "tank/guests", "tank/homes", "tank/received", "vault/vms"]
    homes = site.storage.datasets["tank/homes"]
    assert (homes.parent, homes.homes, homes.received) == (True, {"quota": "20G"}, False)
    assert site.storage.datasets["tank/received"].received
    # A parent caps its children one by one: quota there, refquota elsewhere.
    assert dataset_properties(site, "tank/homes") == {
        "compression": "lz4", "atime": "off", "mountpoint": "/tank/homes", "quota": "200G"}
    assert dataset_properties(site, "tank/guests")["recordsize"] == "16K"


def test_snapshot_policy_inherits(site):
    assert snapshot_policy(site, "tank/homes").name == "frequent"
    assert snapshot_policy(site, "tank/homes").offset == 15
    assert snapshot_policy(site, "tank/guests").name == "standard"
    assert snapshot_policy(site, "vault/vms") is None


def test_shares_by_protocol(site, second):
    assert [s.name for s in shares_on(site, "store", "nfs")] == ["homes", "scratch"]
    homes = site.storage.shares["homes"]
    assert homes.export_options == {"crossmnt": True}  # what the site declared
    assert export_options(site, homes) == {"rw": True, "sync": True, "root_squash": True,
                                           "crossmnt": True, "subtree_check": False}
    assert (homes.owner, homes.group, homes.mode) == ("root", "root", "0755")
    (family,) = shares_on(second, "store", "smb")
    assert export_options(second, family) == {}
    assert family.smb == {"writable": True, "force_group": "family", "create_mode": "0660"}
    assert shares_on(second, "store", "nfs") == []


def test_volumes(site):
    (vol,) = volumes_on(site, "spoke1")
    assert (vol.mount, vol.size, vol.device) == ("/srv/data", 100, None)
    assert volumes_on(site, "hv1") == []


def test_a_passphrase_pool_holds_its_guests_back(site, copy):
    assert prompt_guests(site, "hv1") == ["vm1"]
    copy.replace("hosts/vm1.yml", ", onboot: false}", "}")
    assert guest(copy.load(), "vm1").onboot is False
    copy.replace("hosts/vm1.yml", "disk: 64}", "disk: 64, onboot: true}")
    fails(copy, "vm vm1: onboot on pool vault, which a hand unlocks after every boot")


def test_backups(site, second):
    backups = site.backups
    assert backups.defaults == {"lock_wait": 600, "dataset_timeout": 3600}
    assert backups.repositories["offsite"].provider == "vault-box"
    assert backups.pool_classes["rotation"].numbers == (1, 2)
    assert [e.name for e in backups_on(site, "hv1")] == ["homes", "replica"]
    homes = backups.entries["homes"]
    assert (homes.source, homes.target, homes.settings) == (
        ("zfs", ("tank/homes",)), ("restic", "offsite"), {"timeout": "4h", "stale_after": "2d"})
    assert homes.prune["schedule"] == "weekly" and homes.check["read_groups"] == 2
    assert restorable(site, "wiki") == Restorable("wiki", "wiki-state", "wiki-dump",
                                                  "wiki-stop", "wiki-load")
    assert restorable(site, "files") is None
    assert second.info.providers["far-box"]["accounts"]["site"]["uid"] == 2001


@pytest.mark.parametrize("rel, old, new, problem", [
    ("storage.yml", "    key: file\n", "", "pool tank: missing key"),
    ("storage.yml", "key: prompt", "key: tpm", "key 'tpm' is not one of"),
    ("storage.yml", "vdev: mirror", "vdev: raid5", "vdev 'raid5' is not one of"),
    ("storage.yml", "ata-EXAMPLE-0002", "../sdb", "drive /dev/disk/by-id/../sdb is not a"),
    ("storage.yml", "drives: [/dev/disk/by-id/ata-EXAMPLE-0001,", "drives: [/dev/sda,",
     "drive /dev/sda is not a /dev/disk/by-id/ path"),
    ("storage.yml", "{compression: zstd, sync: standard}", "{encryption: off}",
     "pool tank: property encryption is fixed by the product"),
    ("storage.yml", "{recordsize: 16K}", "{dedup: on}", "unknown propert(ies) dedup"),
    ("storage.yml", "snapshots: frequent", "snapshots: weekly",
     "dataset tank/homes: no snapshot policy weekly"),
    ("storage.yml", "  tank/received:\n    received: true",
     "  tank/received:\n    homes: {quota: 5G}", "hv1 has a homes parent already"),
    ("storage.yml", "    sec: sys\n", "", "share scratch: an nfs share states sec"),
    ("storage.yml", 'mode: "0755"', "mode: 755", "mode 755 is an octal string"),
    ("storage.yml", "{host: spoke1, mount: /srv/data, size: 100, type: ssd}",
     "{host: spoke1, mount: /srv/data, size: 100G, type: ssd}",
     "volume data: size '100G' is not an"),
    ("backups.yml", "source: {zfs: [tank/homes]}", "source: {dump: x}", "source is {zfs:"),
    ("backups.yml", "target: {zpool_class: rotation}", "target: {zpool_class: weekly}",
     "backup replica: no pool class weekly"),
    ("backups.yml", "    host: jump\n    source: {service: wiki}",
     "    host: jump\n    source: {service: files}",
     "backup wiki-state: service files is a nfs, whose type declares no restore"),
    ("backups.yml", "{provider: vault-box,", "{provider: dns-host,",
     "repository offsite: provider dns-host is no offsite-backup provider"),
    ("backups.yml", "    host: hv1\n    source: {zfs: [tank/homes]}",
     "    host: store\n    source: {zfs: [tank/homes]}",
     "backup homes: root tank/homes is on hv1, not on store"),
    ("backups.yml", "lock_wait: 600", "lock_timeout: 600", "defaults: unknown key(s)"),
    ("site.yml", "kind: sftp-box", "kind: tape", "provider vault-box: kind is one of"),
    ("site.yml", "port: 23,", "port: 23, quota: 1T,", "unknown key(s) quota"),
    ("services.yml", "backup: wiki-state", "backup: homes",
     "service wiki: backup homes does not take the service as its source"),
])
def test_storage_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_every_backed_up_dataset_sits_under_an_entry(copy):
    copy.replace("backups.yml", "source: {zfs: [tank]}", "source: {zfs: [tank/guests]}")
    copy.replace("backups.yml", "source: {zfs: [tank/homes]}", "source: {zfs: [tank/guests]}")
    fails(copy, "dataset tank/homes: backup is set, but no backup entry's zfs roots hold it")


def test_an_smb_share_takes_no_sec_and_no_binds(copy):
    copy.write("services.yml", {**copy.data("services.yml"), "smbfiles": {
        "type": "smb", "provided_by": {"host": "store"}, "segments": ["office"]}})
    copy.write("storage.yml", {**copy.data("storage.yml"), "shares": {
        **copy.data("storage.yml")["shares"], "media": {
            "service": "smbfiles", "export": "/srv/media", "clients": {"segment": "office"},
            "sec": "sys"}}})
    fails(copy, "share media: an smb share has no sec and no binds")


def test_a_mount_row_lands_in_a_container_only(copy):
    copy.replace("storage.yml", "  tank/received:\n    received: true",
                 "  tank/received:\n    received: true\n    mounts: [{host: vm1, path: /srv/r}]")
    fails(copy, "dataset tank/received: mount on vm1, a vm; mount slots are a container's")


def test_a_share_bind_lands_in_a_container_only(copy):
    copy.replace("storage.yml", "{host: jump, path: /scratch, ro: true, subdir: shared}",
                 "{host: vm1, path: /scratch}")
    fails(copy, "share scratch bind on vm1: a vm; mount slots are a container's")


def test_a_vm_on_a_passphrase_pool_relates_through_its_storage(site):
    assert site.hosts["vm1"].placement.storage == "secure"
    assert site.virt.storages["secure"].backing == "vault/vms"
    assert prompt_guests(site, "hv1") == ["vm1"]


def test_a_received_dataset_inherits_no_snapshot_policy(site, copy):
    # Local autosnaps on a receive destination would branch it on every sync.
    assert snapshot_policy(site, "tank/received") is None
    copy.replace("storage.yml", "  tank/received:\n    received: true",
                 "  tank/received:\n    received: true\n    snapshots: frequent")
    assert snapshot_policy(copy.load(), "tank/received").name == "frequent"


def test_an_smb_share_takes_no_nfs_options(copy):
    copy.write("services.yml", {**copy.data("services.yml"), "smbfiles": {
        "type": "smb", "provided_by": {"host": "store"}, "segments": ["office"]}})
    copy.write("storage.yml", {**copy.data("storage.yml"), "shares": {
        **copy.data("storage.yml")["shares"], "media": {
            "service": "smbfiles", "export": "/srv/media", "clients": {"segment": "office"},
            "options": {"rw": False}}}})
    fails(copy, "share media: an smb share takes no nfs options")


REPLICAS = ("  backup1: {host: hv1, key: file}\n  backup2: {host: hv1, key: file}\n")


def test_a_replica_pool_points_at_its_source_pools_key(copy):
    """The rotation's pools receive tank's encrypted datasets: one key, tank's."""
    from fundament_model.secret_slots import derive

    copy.replace("storage.yml", "pools:\n", f"pools:\n{REPLICAS}")
    slots, shared, problems = derive(copy.load())
    assert problems == []
    assert shared == {"host/desk1/disk-passphrase": "site/disk-passphrase",
                      "host/hv1/zfs-key-backup1": "host/hv1/zfs-key-tank",
                      "host/hv1/zfs-key-backup2": "host/hv1/zfs-key-tank"}
    assert not any("backup1" in d.ref or "backup2" in d.ref for d in slots)


def test_a_replica_pool_shares_a_file_key(copy):
    replicas = REPLICAS.replace("backup2: {host: hv1, key: file}", "backup2: {host: hv1, "
                                "key: none}")
    copy.replace("storage.yml", "pools:\n", f"pools:\n{replicas}")
    fails(copy, "pool backup2: a replica of tank (entry replica) opens with its file key; "
                "both say key: file (here none, tank file)")


def test_a_replica_needs_one_source_pool(copy):
    copy.replace("storage.yml", "pools:\n", f"pools:\n{REPLICAS}")
    copy.replace("backups.yml", "source: {zfs: [tank]}", "source: {zfs: [tank, vault/vms]}")
    fails(copy, "pool backup1: a replica of entry replica, whose zfs roots name no one source "
                "pool to share the key of")


def test_a_dataset_carries_its_pool_name_on_the_host(second):
    from fundament_model import zfs_dataset

    # tank-hv2 is the site key of hv2's pool, which the host names tank.
    zfs = zfs_dataset(second, "tank-hv2/vms")
    assert (zfs.host, zfs.name, zfs.mountpoint) == ("hv2", "tank/vms", "/tank/vms")
    assert dataset_properties(second, "tank-hv2/vms")["mountpoint"] == "/tank/vms"
    assert [d.name for d in datasets_on(second, "hv2")] == ["tank-hv2/vms"]
    assert zfs_dataset(second, "tank/family").name == "tank/family"  # name and key agree
    # A pool root, as a replica or backup source names it: the host's pool name.
    root = zfs_dataset(second, "tank-hv2")
    assert (root.key, root.host, root.name, root.mountpoint) == (
        "tank-hv2", "hv2", "tank", "/tank")
    with pytest.raises(ModelError, match="no dataset or pool tank-hv9"):
        zfs_dataset(second, "tank-hv9")

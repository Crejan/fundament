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
from fundament_model.backup_plan import offsite_findings
from fundament_model.backup_plan import settings as backup_settings
from fundament_model.bindings import bind_nfs_server
from fundament_model.datasets import Restorable
from fundament_model.guests import guest_mounts


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_pools(site, second):
    (tank, vault, _nas) = pools_on(site, "hv1")
    assert tank.layout == {"vdev": "mirror", "drives": (
        "/dev/disk/by-id/ata-EXAMPLE-0001", "/dev/disk/by-id/ata-EXAMPLE-0002")}
    assert (tank.options, tank.properties, tank.key) == (
        {"ashift": 12}, {"compression": "zstd", "sync": "standard"}, "file")
    assert (vault.key, vault.layout) == ("prompt", None)
    assert pools_on(second, "hv1")[0].key == "none"


def test_datasets_and_their_properties(site):
    assert [d.name for d in datasets_on(site, "hv1")] == [
        "nas/scratch", "tank/certs", "tank/guests", "tank/homes", "tank/received", "vault/vms"]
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
    assert [s.name for s in shares_on(site, "store", "nfs")] == ["homes", "scratch",
                                                                 "user-scratch"]
    homes = site.storage.shares["homes"]
    assert homes.export_options == {"crossmnt": True}  # what the site declared
    assert export_options(site, homes) == {"rw": True, "sync": True, "root_squash": True,
                                           "crossmnt": True, "subtree_check": False}
    assert (homes.owner, homes.group, homes.mode) == ("root", "root", "0755")
    (family,) = shares_on(second, "store", "smb")
    assert export_options(second, family) == {}
    assert family.smb == {"writable": True, "force_group": "family", "create_mode": "0660"}
    assert [s.name for s in shares_on(second, "store", "nfs")] == ["family-nfs", "scratch"]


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
    assert backups.defaults == {"lock_wait": "23400s", "dataset_timeout": 3600}
    assert backups.repositories["offsite"].provider == "vault-box"
    assert backups.pool_classes["rotation"].numbers == (1, 2)
    assert [e.name for e in backups_on(site, "hv1")] == ["homes", "replica"]
    homes = backups.entries["homes"]
    assert (homes.source, homes.target, homes.settings) == (
        ("zfs", ("tank/homes",)), ("restic", "offsite"), {"timeout": "8h", "stale_after": "2d"})
    assert homes.prune["schedule"] == "weekly" and homes.check["read_groups"] == 2
    assert restorable(site, "wiki") == Restorable("wiki", "wiki-state", "wiki-dump",
                                                  "wiki-stop", "wiki-load")
    assert restorable(site, "files") is None
    assert second.info.providers["far-box"]["accounts"]["site"]["uid"] == 2001


def test_check_names_an_offsite_repository_that_lacks_its_host_or_host_key(copy):
    pinned = ', known_hosts: ["backup.example.net ssh-ed25519 AAAAexample"]'
    # The fixture's provider is under an example name; a real one with its key line is silent.
    placeholder = offsite_findings(copy.load())
    assert [line.split(" (")[0] for line in placeholder] == [
        "host hv1: repository offsite", "host jump: repository offsite"]
    assert all("states host backup.example.net, a documentation or example name" in line
               for line in placeholder)
    copy.replace("site.yml", "host: backup.example.net", "host: box.provider.net")
    assert offsite_findings(copy.load()) == []
    copy.replace("backups.yml", pinned, "")
    site = copy.load()
    lines = offsite_findings(site)
    assert [line.split(": states no known_hosts line")[0] for line in lines] == [
        "host hv1: repository offsite (backup homes)",
        "host jump: repository offsite (backup wiki-state)"]
    assert set(lines) <= set(site.findings)
    # No run reaches a planned host: its line comes with the word's removal.
    for host in ("jump", "robot1"):  # robot1 is reached through jump
        copy.append(f"hosts/{host}.yml", "planned: true\n")
    assert [line.split(":")[0] for line in offsite_findings(copy.load())] == ["host hv1"]
    copy.replace("site.yml", "host: box.provider.net", 'host: ""')
    fails(copy, "provider vault-box: missing host")


@pytest.mark.parametrize("host, example", [
    ("rsync.example.net", True), ("Box.Example.COM.", True), ("example.org", True),
    ("box.invalid", True), ("box.test", True), ("box.example", True),
    ("box.myexample.net", False), ("example.net.provider.de", False), ("latest", False)])
def test_which_provider_hosts_are_example_names(copy, host, example):
    copy.replace("site.yml", "host: backup.example.net", f"host: {host}")
    assert bool(offsite_findings(copy.load())) is example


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
    ("backups.yml", "timeout: 8h\n    stale_after: 2d\n    prune",
     "timeout: 1h\n    stale_after: 2d\n    prune",
     "backup homes: timeout 1h is not longer than lock_wait"),
    ("backups.yml", "target: {restic: offsite}\n    schedule: daily\n    timeout: 8h",
     "target: {restic: offsite}\n    engine: zfs_send\n    schedule: daily\n    timeout: 8h",
     "backup homes: engine zfs_send takes a source of"),
    ("backups.yml", "lock_wait: 23400s", "lock_timeout: 600", "defaults: unknown key(s)"),
    ("site.yml", "kind: sftp-box", "kind: tape", "provider vault-box: kind is one of"),
    ("site.yml", "port: 23,", "port: 23, quota: 1T,", "unknown key(s) quota"),
    ("services.yml", "backup: wiki-state", "backup: homes",
     "service wiki: backup homes does not take the service as its source"),
    # A tree that is a dataset's mountpoint, a mount row onto the pool's host
    ("backups.yml", "source: {zfs: [tank/homes]}", "source: {tree: [/tank/homes/]}",
     "backup homes: tree /tank/homes/ is the mountpoint of dataset tank/homes; back the "
     "dataset up from its snapshot"),
    ("backups.yml", "source: {zfs: [tank/homes]}", "source: {tree: [etc/pve]}",
     "backup homes: tree etc/pve is not an absolute path"),
    ("storage.yml", "mounts: [{host: acme1, path: /srv/certificates}]",
     "mounts: [{host: hv1, path: /tank/certs}]",
     "dataset tank/certs: mount on hv1, the pool's own host, where it is native at /tank/certs"),
])
def test_storage_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_one_program_writes_and_prunes_a_repository(copy):
    """`restic prune` beside a preserve backup deletes at once, on a lock preserve never takes:
    the entries of one repository are all preserve's, on every host, or none is."""
    copy.replace("backups.yml", "    host: hv1\n    source: {zfs: [tank/homes]}",
                 "    host: hv1\n    engine: preserve\n    source: {zfs: [tank/homes]}")
    fails(copy, "repository offsite: backup homes writes it with engine preserve and backup "
                "wiki-state without it")
    copy.replace("backups.yml", "    host: jump\n    source: {service: wiki}",
                 "    host: jump\n    engine: preserve\n    source: {service: wiki}")
    copy.load()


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


def test_a_received_dataset_inherits_no_snapshot_policy(site, copy):
    # Local autosnaps on a receive destination would branch it on every sync.
    assert snapshot_policy(site, "tank/received") is None
    copy.replace("storage.yml", "  tank/received:\n    received: true",
                 "  tank/received:\n    received: true\n    snapshots: frequent")
    assert snapshot_policy(copy.load(), "tank/received").name == "frequent"


def test_a_snapshot_root_takes_its_whole_tree(site, copy):
    """sanoid takes the backup roots; snapshot_root adds a tree backed up or not, keeps the
    policies of its datasets and leaves a received one without its own alone."""
    from fundament_model.backup_plan import sanoid

    copy.replace("storage.yml", "  vault:\n    host: hv1\n    key: prompt",
                 "  vault:\n    host: hv1\n    key: prompt\n    snapshots: standard\n"
                 "    snapshot_root: true")
    copy.replace("storage.yml", "    snapshots: standard\n  vault:",
                 "    snapshots: standard\n    snapshot_root: true\n  vault:")
    plan = sanoid(copy.load(), "hv1")
    assert plan["sources"] == {"tank": "standard", "tank/homes": "frequent",
                               "vault": "standard"}
    assert plan["excluded"] == ["tank/received"]


def test_a_received_dataset_under_a_backup_root_is_never_snapshotted(site):
    """The root's recursive section would branch a receive destination on every sync."""
    from fundament_model.backup_plan import sanoid, sanoid_counts

    assert sanoid(site, "hv1")["excluded"] == ["tank/received"]
    assert sanoid_counts(site, "tank/received") is None


def test_a_snapshot_root_needs_a_policy(copy):
    copy.replace("storage.yml", "  vault:\n    host: hv1\n    key: prompt",
                 "  vault:\n    host: hv1\n    key: prompt\n    snapshot_root: true")
    copy.replace("storage.yml", "  tank/received:\n    received: true",
                 "  tank/received:\n    received: true\n    snapshot_root: true")
    fails(copy, "pool vault: snapshot_root without a snapshot policy")
    fails(copy, "dataset tank/received: snapshot_root without a snapshot policy")


def test_a_pool_without_a_backup_gets_the_snapshots_it_states(site, copy):
    """A host with no ZFS backup runs sanoid for its snapshot_root and not the collectors; a
    host with the backup role binds exactly what it did."""
    from fundament_model.bindings import bind_backup
    from fundament_model.profile_table import PREDICATES

    before = bind_backup(site, "hv1")
    copy.replace("storage.yml", "  vault:\n    host: hv1\n    key: prompt",
                 "  vault:\n    host: hv1\n    key: prompt\n"
                 "  scrap:\n    host: store\n    key: none\n    snapshots: standard\n"
                 "    snapshot_root: true")
    states = copy.load()
    assert not PREDICATES["backups"](site, "store")
    assert PREDICATES["backups"](states, "store")
    spare = bind_backup(states, "store")
    assert (spare["backup_has_sanoid"], spare["backup_has_zfs"]) == (True, False)
    assert spare["backup_sanoid"]["sources"] == {"scrap": "standard"}
    assert spare["backup_status"] == {}
    assert bind_backup(states, "hv1") == before
    assert before["backup_has_sanoid"] and before["backup_has_zfs"]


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


@pytest.mark.parametrize("name", ["backup_box_1", "Tank.0", "a:b"])
def test_a_pool_name_follows_zfs_grammar(copy, name):
    """The site key is a slug, the on-host name is whatever ZFS accepts, so a drive's
    real pool loads under its own spelling."""
    copy.replace("storage.yml", "pools:\n",
                 f"pools:\n  extra: {{host: hv1, key: none, name: {name}}}\n")
    assert copy.load().storage.pools["extra"].zpool == name


@pytest.mark.parametrize("name", ["1box", "mirror2", "log", "c0t0", "a b", "a/b"])
def test_a_pool_name_zfs_refuses_is_refused(copy, name):
    copy.replace("storage.yml", "pools:\n",
                 f"pools:\n  extra: {{host: hv1, key: none, name: '{name}'}}\n")
    fails(copy, f"pool extra: pool name {name!r} is not a letter, then letters, digits")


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


def test_an_export_owner_may_be_a_numeric_id(copy):
    """A container's shifted id has no name on the pool host."""
    copy.replace("storage.yml", "    owner: root\n    group: root\n",
                 "    owner: 101000\n    group: \"100100\"\n")
    site = copy.load()
    host = site.services[site.storage.shares["homes"].service].provider_host
    export = bind_nfs_server(site, host)["nfs_server_exports"]["/srv/homes"]
    assert (export["owner"], export["group"]) == ("101000", "100100")
    copy.replace("storage.yml", "    owner: 101000\n", "    owner: -1\n")
    fails(copy, "share homes: owner -1 is not a login name")


def test_sync_false_renders_async(copy):
    copy.replace("storage.yml", "options: {crossmnt: true}",
                 "options: {crossmnt: true, sync: false}")
    site = copy.load()
    host = site.services[site.storage.shares["homes"].service].provider_host
    line = bind_nfs_server(site, host)["nfs_server_exports"]["/srv/homes"]["options"]
    assert line == "rw,async,no_subtree_check,root_squash,crossmnt,sec=krb5p"


def test_a_home_under_a_parent_binds_where_zfs_mounts_it(copy):
    """How a site states a received home on the file server: a dataset row with a mount row."""
    copy.replace("storage.yml",
                 "    mounts: [{host: store, path: /srv/homes, slot: 2, shift: true}]\n",
                 "    properties: {mountpoint: /tank/people}\n"
                 "    mounts: [{host: store, path: /srv/homes, slot: 2, shift: true}]\n"
                 "  tank/homes/someone:\n    received: true\n"
                 "    mounts: [{host: store, path: /srv/homes/someone}]\n")
    mount = next(m for m in guest_mounts(copy.load(), "store")
                 if m.source == "dataset tank/homes/someone")
    assert mount.host_path == "/tank/people/someone"


def test_a_tree_source_loads_and_renders_beside_the_datasets(copy):
    """What is no dataset is read live, same repository, no snapshot."""
    copy.replace("backups.yml", "source: {zfs: [tank/homes]}",
                 "source: {zfs: [tank/homes], tree: [/etc/pve]}")
    with pytest.raises(ModelError, match="source is"):
        copy.load()  # one kind per entry, as before
    copy.replace("backups.yml", "source: {zfs: [tank/homes], tree: [/etc/pve]}",
                 "source: {tree: [/etc/pve, /var/lib/x]}")
    copy.replace("backups.yml", "source: {zfs: [tank]}", "source: {zfs: [tank, tank/homes]}")
    site = copy.load()
    flat = backup_settings(site, "hv1", "/m", True)["backups"]["homes"]
    assert (flat["source"], flat["engine"]) == ({"tree": ["/etc/pve", "/var/lib/x"]}, "restic")


def test_a_share_served_by_the_pools_host_is_the_native_mount(copy):
    """No mount row of a host onto itself; the export is the dataset's mountpoint."""
    copy.replace("storage.yml", "dataset: tank/homes\n    export: /srv/homes",
                 "dataset: tank/homes\n    export: /tank/homes")
    copy.replace("storage.yml", "export: /srv/user-scratch", "export: /nas/scratch")
    copy.replace("services.yml", "files:\n  type: nfs\n  provided_by: {host: store}",
                 "files:\n  type: nfs\n  provided_by: {host: hv1}")
    site = copy.load()
    assert "/tank/homes" in bind_nfs_server(site, "hv1")["nfs_server_exports"]
    copy.replace("storage.yml", "export: /tank/homes", "export: /srv/homes")
    fails(copy, "share homes: dataset tank/homes is native on hv1 at /tank/homes; the export "
                "is that path")


def test_a_scratch_dataset_binds_per_side(site, second):
    """nfs-scratch: the pool's host gets the dataset, the server the persons; dedup and its table
    quota travel in bytes, compression lands in the dataset's properties."""
    from fundament_model.bindings import bind_nfs_scratch, share_rows

    pool = bind_nfs_scratch(site, "hv1")
    assert pool["nfs_scratch_datasets"] == {"nas/scratch": {
        "mountpoint": "/nas/scratch", "pool": "nas", "quota": 50 * 1024 ** 3, "dedup": False,
        "dedup_table_quota": "auto"}}
    assert pool["nfs_scratch_exports"] == {}
    server = bind_nfs_scratch(site, "store")
    assert server["nfs_scratch_datasets"] == {} and server["nfs_scratch_kit_prefix"] == ""
    assert server["nfs_scratch_exports"] == {
        "/srv/user-scratch": {"persons": ["alice"], "retired": ["bob"]}}
    row = share_rows(site, "store")["user-scratch"]
    assert (row["owner"], row["group"], row["mode"]) == ("root", "root", "0755")
    assert dataset_properties(site, "nas/scratch")["compression"] == "zstd"
    tank = bind_nfs_scratch(second, "hv1")["nfs_scratch_datasets"]["tank/scratch"]
    assert (tank["dedup"], tank["dedup_table_quota"]) == (True, str(8 * 1024 ** 3))
    assert dataset_properties(second, "tank/scratch")["compression"] == "zstd-3"
    assert "xprtsec=mtls" in share_rows(second, "store")["scratch"]["options"]


def test_a_scratch_dataset_is_never_snapshotted_nor_backed_up(copy):
    """nfs-scratch: a tree snapshotted whole leaves it out; a backup root above it is refused."""
    from fundament_model.backup_plan import sanoid

    copy.replace("storage.yml", "  nas:\n    host: hv1\n    key: none\n",
                 "  nas:\n    host: hv1\n    key: none\n    snapshots: standard\n"
                 "    snapshot_root: true\n")
    assert "nas/scratch" in sanoid(copy.load(), "hv1")["excluded"]
    copy.replace("storage.yml", "scratch: {quota: 50G}", "scratch: {quota: 50G}\n    backup: true")
    fails(copy, "dataset nas/scratch: a scratch dataset holds rebuildable state only; no backup")
    copy.replace("storage.yml", "scratch: {quota: 50G}\n    backup: true", "scratch: {quota: 50G}")
    copy.replace("storage.yml", "nas/scratch", "tank/scratch")
    fails(copy, "dataset tank/scratch: under root tank of backup replica")


def test_dedup_takes_the_pools_table_quota(copy):
    copy.replace("storage.yml", "scratch: {quota: 50G}", "scratch: {quota: 50G, dedup: true}")
    fails(copy, "dataset nas/scratch scratch: dedup needs dedup_table_quota")


def test_a_scratch_served_by_its_pools_host_binds_both_sides_there(copy_hosted):
    """nfs-scratch: on a hosted-directory site the pool's host is the server; one host, both
    halves, the persons from the site's rows."""
    from fundament_model.bindings import bind_nfs_scratch

    bound = bind_nfs_scratch(copy_hosted.load(), "docs")
    assert list(bound["nfs_scratch_datasets"]) == ["data/scratch"]
    assert bound["nfs_scratch_exports"] == {"/data/scratch": {"persons": ["ann"], "retired": []}}

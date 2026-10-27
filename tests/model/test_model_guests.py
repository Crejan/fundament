"""Guests and cluster (R3.6): placement keys, virt.yml, the mount row, refusals, queries."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    cloud_templates,
    cluster_peers,
    connection,
    guest,
    guest_mounts,
    memory_budget,
)
from fundament_model.guests import ClusterPeer, Connection, GuestMount, MemoryBudget, Nic


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_virt_yml(site, second):
    assert site.virt.storages["guests"].backing == "tank/guests"
    assert second.virt.storages["local"].nodes == ("hv1", "hv2")
    image = site.virt.images["debian-cloud"]
    assert (image.kind, image.cloud_init, image.ostype, image.secure_boot) == (
        "cloud", "nocloud", "l26", True)
    pair = second.virt.clusters["pair"]
    assert (pair.members, pair.master, pair.link, pair.ha, pair.qdevice) == (
        ("hv1", "hv2"), "hv1", "admin", True, "quorum")
    assert site.virt.clusters == {}


def test_a_container_spec(site):
    spec = guest(site, "store")
    assert (spec.kind, spec.vmid, spec.node, spec.memory, spec.swap, spec.onboot) == (
        "container", 201, "hv1", 2048, 512, True)
    assert spec.startup == {"order": 1, "up": 30, "down": None}
    assert (spec.storage, spec.image.name) == ("guests", "debian-ct")
    assert spec.nics == (
        Nic("net0", "vmbr2", "office", "192.0.2.66/26", "2001:db8:0:20::66/64", "192.0.2.65",
            "02:00:00:00:02:01"),
        Nic("net1", "vmbr1", "backend", "198.51.100.2/26", None, "198.51.100.1", None))
    assert spec.options == {"unprivileged": True, "features": ("nesting", "mount=nfs"),
                            "devices": ("autofs",), "idmap": ()}
    assert guest(site, "jump").options["idmap"] == (("uid", 0, 100000, 65536),)


def test_a_vm_spec(site):
    spec = guest(site, "vm1")
    assert (spec.onboot, spec.efi_storage, spec.image.name) == (False, "secure", "debian-cloud")
    assert spec.options == {
        "firmware": "efi", "secure_boot": True, "machine": "q35", "cpu": "host",
        "cpu_affinity": "0-3", "balloon": False, "agent": True, "serial": True,
        "pci": ("0000:41:00.0", "0000:41:00.1"), "pci_primary": "0000:41:00.0",
        "usb": ("1d6b:0002",)}
    with pytest.raises(ModelError, match="hv1: no guest"):
        guest(site, "hv1")


def test_guest_mounts_keep_declared_slots(site, copy):
    assert guest_mounts(site, "store") == [
        GuestMount(2, "dataset tank/homes", "/tank/homes", "/srv/homes", False, None, True)]
    # jump receives its certificate by share: the issuer's store, read-only.
    assert guest_mounts(site, "jump") == [
        GuestMount(0, "certificates tank/certs", "/tank/certs", "/srv/certificates", True,
                   None, False),
        GuestMount(1, "share scratch", "/scratch", "/scratch", True, "shared", False)]
    copy.replace("storage.yml", "mounts: [{host: store, path: /srv/homes, slot: 2, shift: true}]",
                 "mounts: [{host: store, path: /srv/homes, slot: 0}]")
    copy.replace("storage.yml", "binds:\n      - {host: jump,", "binds:\n      - {host: store,")
    mounts = guest_mounts(copy.load(), "store")
    assert [(m.slot, m.source) for m in mounts] == [(0, "dataset tank/homes"),
                                                    (1, "share scratch")]


def test_memory_budget(site, second):
    # vm1 does not start with the node; store, jump, dir1 and acme1 do.
    assert memory_budget(site, "hv1") == MemoryBudget("hv1", 65536, 6912, 58624)
    assert memory_budget(site, "desk1") == MemoryBudget("desk1", 16384, 0, 16384)
    assert memory_budget(second, "hv1").total == 131072


def test_cluster_peers(site, second):
    assert cluster_peers(second, "hv1") == [
        ClusterPeer("hv2", "198.51.100.12", "hv2.admin.example.net")]
    assert cluster_peers(second, "hv2")[0].host == "hv1"
    assert cluster_peers(site, "hv1") == []


def test_cloud_templates(site):
    ((version, image),) = cloud_templates(site, "debian")
    assert (version, image.name) == ("12", "debian-cloud")
    assert cloud_templates(site, "alpine") == []


def test_connection(site):
    assert connection(site, "hv1") == Connection("ssh", "192.0.2.10", None)
    assert connection(site, "jump") == Connection("ssh", "192.0.2.67", None)
    assert connection(site, "store") == Connection("pct", "192.0.2.10", "hv1")
    with pytest.raises(ModelError, match="vm1: no flow admits admin-sources"):
        connection(site, "vm1")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/jump.yml", "  unprivileged: false", "  unprivileged: false\n  balloon: false",
     "host jump placement: balloon belong to a vm, not a container"),
    ("hosts/vm1.yml", "  serial: true", "  serial: true\n  devices: [tun]",
     "host vm1 placement: devices belong to a container, not a vm"),
    ("hosts/vm1.yml", '"41:00.1"]', '"42:00.0"]', "pci 0000:42:00.0 is not in hv1's passthrough"),
    ("hosts/vm1.yml", 'pci_primary: "0000:41:00.0"', 'pci_primary: "0000:43:00.0"',
     "pci_primary 0000:43:00.0 is not one of its pci devices"),
    ("hosts/vm1.yml", "usb: [\"1d6b:0002\"]", "usb: [\"hub\"]", "usb 'hub' is vendor:product"),
    ("hosts/vm1.yml", "cpu_affinity: 0-3", "cpu_affinity: some", "cpu_affinity 'some'"),
    ("hosts/vm1.yml", "image: debian-cloud", "image: debian-ct",
     "image debian-ct is a template; a container takes a template"),
    ("hosts/jump.yml", "devices: [tun]", "devices: [gpu]", "devices gpu not one of"),
    ("hosts/store.yml", "storage: guests", "storage: tape", "storage tape is no storage"),
    ("virt.yml", "nodes: [hv1]}\n  local", "nodes: [desk1]}\n  local",
     "pve storage guests: node desk1 is no host that carries guests"),
    ("virt.yml", "    - {version: \"12\", image: debian-cloud}",
     "    - {version: \"12\", image: debian-ct2}", "templates debian 12: no image debian-ct2"),
    ("virt.yml", "    cloud_init: nocloud", "    cloud_init: ignition", "cloud_init 'ignition'"),
    ("storage.yml", "{host: jump, path: /scratch, ro: true, subdir: shared}",
     "{host: jump, path: /scratch, subdir: ../etc}", "subdir ../etc is relative and stays"),
    ("storage.yml", "{host: jump, path: /scratch, ro: true, subdir: shared}",
     "{host: hv1, path: /scratch}", "share scratch bind on hv1: hv1 is no guest"),
    ("storage.yml", "classes: [hypervisor]}", "classes: [workstation]}",
     "share scratch bind on jump: parent hv1 does not mount the share"),
    ("storage.yml", "{host: jump, path: /scratch, ro: true, subdir: shared}",
     "{host: store, path: /scratch, slot: 2}", "slot 2 on store is dataset tank/homes's already"),
])
def test_guest_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_guest_segment_needs_a_parent_interface(copy):
    copy.replace("attachments/office.yml", "5: {owner: hv1, interface: vmbr2, static: true}\n", "")
    fails(copy, "container store: on segment office, where parent hv1 holds no interface to "
                "bridge it")


def test_secure_boot_needs_an_image_that_boots_with_it(copy):
    copy.replace("virt.yml", "    secure_boot: true\n", "")
    fails(copy, "vm vm1: secure_boot on, but image debian-cloud does not boot with it")


def test_cluster_refusals(copy):
    copy.write("virt.yml", {**copy.data("virt.yml"), "clusters": {
        "one": {"members": ["hv1", "desk1"], "master": "fw", "link": "admin", "qdevice": "files"},
        "two": {"members": ["hv1"], "master": "hv1", "link": "lab"}}})
    with pytest.raises(ModelError) as caught:
        copy.load()
    problems = "\n".join(caught.value.problems)
    for text in ("cluster one: master fw is no member",
                 "cluster one: member desk1 holds no address on link admin",
                 "cluster one: qdevice files is no qnetd service",
                 "cluster two: link lab is no segment",
                 "cluster two: hv1 is a member of cluster one already"):
        assert text in problems


@pytest.mark.parametrize("old, new, problem", [
    ("backing: tank/guests", "backing: nopool/guests",
     "pve storage guests: backing nopool/guests is no pool or dataset of storage.yml"),
    ("backing: tank/guests", "backing: tank/nothere",
     "pve storage guests: backing tank/nothere is no pool or dataset of storage.yml"),
    ("backing: /var/lib/vz", "backing: var/lib/vz",
     "pve storage local: a dir storage is backed by an absolute path"),
])
def test_a_storage_backing_exists(copy, old, new, problem):
    copy.replace("virt.yml", old, new)
    fails(copy, problem)


def test_a_zfspool_storage_lives_on_its_pool_host(copy):
    copy.replace("virt.yml", "{type: zfspool, backing: tank/guests, nodes: [hv1]}",
                 "{type: zfspool, backing: tank/guests, nodes: [hv1, desk1]}")
    copy.replace("hosts/desk1.yml", "classes: [laptop]", "classes: [laptop, hypervisor]")
    fails(copy, "pve storage guests: backing tank/guests is on hv1, not on desk1")


def test_connection_follows_the_effective_rules(copy):
    # An earlier deny for the admin sources beats the later allow to the segment.
    copy.append("policy.yml", "  no-admin-ssh: {from: admin-sources, to: {segment: admin}, "
                              "action: deny, order: early}\n")
    site = copy.load()
    with pytest.raises(ModelError, match="hv1: no flow admits admin-sources to an ssh endpoint"):
        connection(site, "hv1")


def test_connection_needs_an_ssh_endpoint(site):
    # ups1 sits on the admin segment the admin sources reach, but runs no sshd.
    with pytest.raises(ModelError, match="ups1: no flow admits admin-sources to an ssh endpoint"):
        connection(site, "ups1")

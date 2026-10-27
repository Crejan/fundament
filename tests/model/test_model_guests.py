"""Guests and cluster (R3.6): placement keys, virt.yml, the mount row, refusals, queries."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    cluster_peers,
    connection,
    guest,
    guest_mounts,
    memory_budget,
    rendered_flows,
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
    assert memory_budget(site, "hv1") == MemoryBudget("hv1", 65536, 8192, 6912, 50432)
    assert memory_budget(site, "desk1") == MemoryBudget("desk1", 16384, 2048, 0, 14336)
    assert memory_budget(second, "hv1").total == 131072


def test_cluster_peers(site, second):
    assert cluster_peers(second, "hv1") == [
        ClusterPeer("hv2", "198.51.100.12", "hv2.admin.example.net")]
    assert cluster_peers(second, "hv2")[0].host == "hv1"
    assert cluster_peers(site, "hv1") == []


def test_connection(site):
    assert connection(site, "hv1") == Connection("ssh", "192.0.2.10", None)
    assert connection(site, "jump") == Connection("ssh", "192.0.2.67", None)
    # No declared flow admits the controller to store's sshd on office; the diag agent's
    # caller flow does, but a forced command is no session (ruling 1, second round).
    assert connection(site, "store") == Connection("pct", "192.0.2.10", "hv1")
    assert connection(site, "dir1") == Connection("pct", "192.0.2.10", "hv1")  # unmanaged
    with pytest.raises(ModelError, match=re.escape(
            "vm1: the controller reaches no ssh endpoint on it, and it is no container to "
            "reach through its node (vm1 provides no service with an ssh endpoint)")):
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
     "pve storage guests: backing nopool/guests: hv1 has no pool named nopool in storage.yml"),
    ("backing: tank/guests", "backing: tank/nothere",
     "pve storage guests: backing tank/nothere: no dataset tank/nothere of storage.yml on hv1"),
    ("backing: /var/lib/vz", "backing: var/lib/vz",
     "pve storage local: a dir storage is backed by an absolute path"),
])
def test_a_storage_backing_exists(copy, old, new, problem):
    copy.replace("virt.yml", old, new)
    fails(copy, problem)


def test_a_zfspool_storage_needs_its_pool_on_every_node(copy):
    copy.replace("virt.yml", "{type: zfspool, backing: tank/guests, nodes: [hv1]}",
                 "{type: zfspool, backing: tank/guests, nodes: [hv1, desk1]}")
    copy.replace("hosts/desk1.yml", "classes: [laptop]", "classes: [laptop, hypervisor]")
    fails(copy, "pve storage guests: backing tank/guests: desk1 has no pool named tank in "
                "storage.yml")


def test_one_zfspool_storage_spans_the_nodes(second):
    # Two nodes, one pool name each (keys tank and tank-hv2): one storage on both.
    assert second.storage.pools["tank-hv2"].zpool == "tank"
    assert second.storage.pools["tank"].zpool == "tank"  # the key unless stated
    assert second.virt.storages["vmdata"].nodes == ("hv1", "hv2")


@pytest.mark.parametrize("old, new, problem", [
    ("  tank-hv2: {host: hv2, name: tank,", "  tank-hv2: {host: hv1, name: tank,",
     "pool tank: hv1 has a pool named tank already (tank-hv2)"),
    ("  vmdata: {type: zfspool, backing: tank, nodes: [hv1, hv2]}",
     "  vmdata: {type: zfspool, backing: tank/vms, nodes: [hv1, hv2]}",
     "pve storage vmdata: backing tank/vms: no dataset tank/vms of storage.yml on hv1"),
])
def test_bad_pools_across_nodes_are_refused(second_copy, old, new, problem):
    rel = "storage.yml" if "tank-hv2" in old else "virt.yml"
    second_copy.replace(rel, old, new)
    fails(second_copy, problem)


def test_connection_follows_the_effective_rules(copy):
    # An earlier deny for the admin sources beats the later allows (the segment, the diag
    # agent's caller flow) on every address of the host.
    copy.append("policy.yml", "  no-admin-ssh: {from: admin-sources, to: {service: sshd}, "
                              "action: deny, order: early}\n")
    site = copy.load()
    with pytest.raises(ModelError, match=re.escape(
            "192.0.2.10: flow no-admin-ssh (deny) on hv1")):
        connection(site, "hv1")


def test_connection_checks_the_controller_not_any_admin_source(copy):
    """The VPN pool `remote` is still admitted; the controller on admin is not, so no
    ssh is guessed from another member (review t14)."""
    copy.append("policy.yml", "  no-admin-ssh: {from: {segment: admin}, to: {service: sshd}, "
                              "action: deny, order: early}\n")
    site = copy.load()
    with pytest.raises(ModelError, match=re.escape(
            "hv1: the controller reaches no ssh endpoint on it, and it is no container to "
            "reach through its node (192.0.2.10: flow no-admin-ssh (deny) on hv1; "
            "192.0.2.69: flow no-admin-ssh (deny) on hv1; 198.51.100.1: flow no-admin-ssh "
            "(deny) on hv1; 2001:db8:0:10::10: flow no-admin-ssh (deny) on hv1; "
            "2001:db8:0:20::69: flow no-admin-ssh (deny) on hv1)")):
        connection(site, "hv1")


def test_connection_needs_an_ssh_endpoint(site):
    # ups1 sits on the admin segment the controller reaches, but runs no sshd.
    with pytest.raises(ModelError, match=re.escape("(ups1 provides no service with an ssh "
                                                   "endpoint)")):
        connection(site, "ups1")


@pytest.mark.parametrize("old, new, problem", [
    ("controller: {segment: admin}\n", "",
     "site example controller: admin-sources has members, so site.yml names the "
     "controller's source"),
    ("controller: {segment: admin}", "controller: {segment: office}",
     "site example controller: 192.0.2.64/26, 2001:db8:0:20::/64 lies outside admin-sources"),
    ("controller: {segment: admin}", "controller: {segment: lab}",
     "site example controller: no such segment lab"),
    ("controller: {segment: admin}", "controller: {host: jump}",
     "site example controller: expected <group> or {segment: <name>}"),
])
def test_the_controller_is_declared_inside_the_admin_sources(copy, old, new, problem):
    copy.replace("site.yml", old, new)
    fails(copy, problem)


def test_the_onboot_guests_fit_the_node(copy):
    """A loader check where the profile declares memory (65536 MiB on hv1)."""
    copy.replace("hosts/store.yml", "memory: 2048,", "memory: 10000000,")
    fails(copy, "host hv1: the guests that start with it take 10004864 MiB, its profile has "
                "65536 MiB and keeps 8192 MiB for the host")


def test_a_guest_that_does_not_start_with_the_node_is_not_counted(copy):
    copy.replace("hosts/vm1.yml", "memory: 8192,", "memory: 10000000,")  # onboot: false
    assert memory_budget(copy.load(), "hv1").guests == 6912


def test_a_silent_profile_keeps_the_budget_a_query(copy):
    copy.replace("hosts/store.yml", "memory: 2048,", "memory: 10000000,")
    hw = copy.root / "catalogue" / "hardware"
    for path in hw.glob("*.yml"):
        text = path.read_text()
        if "memory:" in text:
            path.write_text("\n".join(line for line in text.splitlines()
                                      if not line.startswith("memory")) + "\n")
    site = copy.load()
    assert memory_budget(site, "hv1").total is None


def test_a_container_refused_through_its_node_names_the_node(copy_two):
    """A site whose nodes run no sshd: its container store is refused because its node
    hv1 is, and the message says so."""
    copy_two.replace("services.yml", "sshd:\n  type: ssh\n  provided_by: {class: managed}\n", "")
    second = copy_two.load()
    with pytest.raises(ModelError, match=re.escape(
            "store: reached through node hv1, which the controller does not reach (hv1: the "
            "controller reaches no ssh endpoint on it, and it is no container to reach "
            "through its node (hv1 provides no service with an ssh endpoint))")):
        connection(second, "store")


def test_a_command_account_flow_is_no_controller_path(copy):
    """Ruling 1 (second round): with every declared admin flow gone, the diag agent's
    caller flow still opens sshd on hv1 from admin, and connection is refused all the same."""
    policy = copy.data("policy.yml")
    for name in ("manage", "admin-ssh", "admin-bastion", "scrape"):
        del policy["flows"][name]
    copy.write("policy.yml", policy)
    site = copy.load()
    assert "command-diag-agent-hv1" in {f.name for f in rendered_flows(site)}
    with pytest.raises(ModelError, match=re.escape(
            "hv1: the controller reaches no ssh endpoint on it, and it is no container to "
            "reach through its node (192.0.2.10: no rule on hv1 admits it;")):
        connection(site, "hv1")


def test_connection_answers_over_ipv6(copy):
    """Ruling 12: a controller on the IPv4-only guest segment and the VPN pool; no rule
    admits guest to hv1's sshd, so IPv4 is denied, and admin-ssh admits the pool's IPv6
    prefix to hv1's admin address."""
    copy.replace("policy.yml", "  admin-sources: {segments: [admin, remote]}\n",
                 "  admin-sources: {segments: [admin, remote, guest]}\n"
                 "  controllers: {segments: [guest, remote]}\n")
    copy.replace("site.yml", "controller: {segment: admin}\n", "controller: controllers\n")
    assert connection(copy.load(), "hv1") == Connection("ssh", "2001:db8:0:10::10", None)


def test_a_guest_without_memory_counts_its_kind_default(copy):
    """Ruling 9 (second round): acme1 drops its 256 MiB and counts the container default
    (512); its spec keeps no memory."""
    from fundament_model.guests import GUEST_MEMORY_DEFAULT

    copy.replace("hosts/acme1.yml", "chassis: {memory: 256, ", "chassis: {")
    site = copy.load()
    assert guest(site, "acme1").memory is None
    assert memory_budget(site, "hv1").guests == 6912 - 256 + GUEST_MEMORY_DEFAULT["container"]


def test_the_reserve_stays_free(copy):
    """The guests fit the total (65536 MiB) but not the total less the reserve (8192)."""
    copy.replace("hosts/store.yml", "memory: 2048,", "memory: 60000,")
    fails(copy, "host hv1: the guests that start with it take 64864 MiB, its profile has "
                "65536 MiB and keeps 8192 MiB for the host")


@pytest.mark.parametrize("old, new, problem", [
    ("memory_reserve: 8192\n", "",
     "hardware generic-server: memory needs memory_reserve, the MiB the host keeps for itself"),
    # Review round 1 finding 3: an explicit null is no reserve either.
    ("memory_reserve: 8192\n", "memory_reserve: null\n",
     "hardware generic-server: memory needs memory_reserve, the MiB the host keeps for itself"),
    ("memory: 65536\n", "",
     "hardware generic-server: memory_reserve without memory; declare both or neither"),
    ("memory_reserve: 8192\n", "memory_reserve: 65536\n",
     "hardware generic-server: memory_reserve 65536 is not below memory 65536"),
])
def test_a_profile_with_memory_declares_its_reserve(copy, old, new, problem):
    copy.replace("catalogue/hardware/generic-server.yml", old, new)
    fails(copy, problem)


def test_a_declared_ssh_flow_equal_to_a_caller_flow_loads_and_counts(copy):
    """Review round 1 finding 2: hv1's only sshd on admin, the diag agent called from admin.
    The declared flow says what the caller flow says but means a session: it is no
    duplicate, and connection reaches hv1 through it."""
    copy.append("services.yml", "hv1-ssh:\n  type: ssh\n  provided_by: {host: hv1}\n"
                                "  segments: [admin]\n")
    policy = copy.data("policy.yml")
    for name in ("manage", "admin-ssh"):
        del policy["flows"][name]
    policy["flows"]["ops-hv1"] = {"from": {"segment": "admin"},
                                  "to": {"service": "hv1-ssh"}, "action": "allow"}
    copy.write("policy.yml", policy)
    site = copy.load()
    assert "command-diag-agent-hv1" in {f.name for f in rendered_flows(site)}
    assert connection(site, "hv1") == Connection("ssh", "192.0.2.10", None)


def test_a_class_image_is_a_guests_default(site):
    assert guest(site, "jump").image.name == "debian-ct"  # bastion, no image of its own
    assert guest(site, "store").image.name == "debian-ct"  # named in its placement
    assert guest(site, "acme1").image is None  # no class of its has an image


def test_two_default_images_are_refused(copy):
    copy.append("virt.yml", "  debian-ct2:\n    kind: template\n    family: debian\n"
                            "    arch: amd64\n    source: http://images.example.org/d.tar.zst\n"
                            "    cloud_init: none\n    classes: [bastion]\n")
    fails(copy, "container jump: images debian-ct, debian-ct2 are both the default of its "
                "classes; name one in the placement")


def test_an_image_names_known_classes(copy):
    copy.replace("virt.yml", "    classes: [bastion]", "    classes: [lectern]")
    fails(copy, "image debian-ct: class lectern is not in the catalogue")

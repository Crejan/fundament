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
)
from fundament_model._check import Check
from fundament_model.bindings import bind_lxc_container
from fundament_model.derived import rendered_flows
from fundament_model.entities import Ref
from fundament_model.guests import ClusterPeer, Connection, GuestMount, MemoryBudget, Nic
from fundament_model.inventory import unreachable_targets
from fundament_model.load_virt import placement_of
from fundament_model.resolve import site_addresses


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_virt_yml(site, second):
    assert site.virt.storages["guests"].backing == "tank/guests"
    assert second.virt.storages["local-lvm"].nodes == ("hv1", "hv2")
    image = site.virt.images["debian-cloud"]
    assert (image.kind, image.cloud_init, image.ostype, image.secure_boot) == (
        "cloud", "nocloud", "l26", True)
    pair = second.virt.clusters["pair"]
    assert (pair.members, pair.master, pair.link, pair.ha, pair.quorum_device) == (
        ("hv1", "hv2"), "hv1", "admin", True, "quorum")
    assert site.virt.clusters == {}


def test_a_cluster_keeps_the_name_pvecm_knows(copy_two):
    # A live cluster may be named otherwise than its key; the role compares that name.
    data = copy_two.data("virt.yml")
    data["clusters"]["pair"]["name"] = "Pair-1"
    copy_two.write("virt.yml", data)
    loaded = copy_two.load()
    assert loaded.virt.clusters["pair"].cluster_name == "Pair-1"
    data["clusters"]["pair"]["name"] = "pair_of_nodes_too_long"
    copy_two.write("virt.yml", data)
    with pytest.raises(ModelError):
        copy_two.load()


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
    assert guest(site, "acme1").options["idmap"] == (
        ("uid", 0, 100000, 65536), ("gid", 0, 100000, 65536),
        ("gid", 165536, 165536, 4294801759))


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


def test_guest_mounts_are_paths_with_a_pinned_slot_kept(site, copy):
    """A mount is its guest and its path; only a pinned row carries a number, the rest
    come in the order of their source and the role numbers them from the live config."""
    assert guest_mounts(site, "store") == [
        GuestMount(None, "dataset nas/scratch", "/nas/scratch", "/srv/user-scratch", False, None,
                   False),
        GuestMount(2, "dataset tank/homes", "/tank/homes", "/srv/homes", False, None, True),
        *(GuestMount(None, f"dataset tank/homes/{h}", f"/tank/homes/{h}", f"/srv/homes/{h}",
                     False, None, True, True) for h in ("alice", "demo"))]
    # jump receives its certificate by share: its own directory of the issuer's store, read-only.
    assert guest_mounts(site, "jump") == [
        GuestMount(None, "certificates tank/certs", "/tank/certs", "/etc/ssl/acme", True,
                   "wiki.example.org", False),
        GuestMount(None, "share scratch", "/scratch", "/scratch", True, "shared", False)]
    copy.replace("storage.yml", "mounts: [{host: store, path: /srv/homes, slot: 2, shift: true}]",
                 "mounts: [{host: store, path: /srv/homes, slot: 0}]")
    copy.replace("storage.yml", "binds:\n      - {host: jump,", "binds:\n      - {host: store,")
    mounts = guest_mounts(copy.load(), "store")
    assert [(m.slot, m.source) for m in mounts] == [(None, "dataset nas/scratch"),
                                                    (0, "dataset tank/homes"),
                                                    (None, "dataset tank/homes/alice"),
                                                    (None, "dataset tank/homes/demo"),
                                                    (None, "share scratch")]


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
    # caller flow does, but a forced command is no session.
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
    ("storage.yml", "{host: jump, path: /scratch, ro: true, subdir: shared}",
     "{host: store, path: /srv/homes}", "share scratch: /srv/homes on store is mounted already"),
])
def test_guest_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


WIDE = "{type: gid, inside: 165536, outside: 165536, count: 4294801759}"
BASE_GID = "    - {type: gid, inside: 0, outside: 100000, count: 65536}\n"


@pytest.mark.parametrize("old, new, problem", [
    ("  idmap:", "  unprivileged: false\n  idmap:", "idmap on a privileged container"),
    (BASE_GID, "", "state the whole map, the ids 0-65535 usually as `{type: gid, inside: 0, "
     "outside: 100000, count: 65536}`"),
    ("{type: gid, inside: 0, outside: 100000, count: 65536}",
     "{type: gid, inside: 0, outside: 100000, count: 60000}",
     "idmap states no gid row for the ids 60000-65535"),
    (WIDE, WIDE.replace("inside: 165536", "inside: 60000"),
     "idmap gid rows 1 and 2 overlap inside the container from 60000 to 65535"),
    (WIDE, WIDE.replace("outside: 165536", "outside: 150000"),
     "idmap gid rows 1 and 2 overlap on the node from 150000 to 165535"),
    ("count: 4294801759", "count: 4294801760", "ends at 4294967295, past 4294967294"),
])
def test_a_container_with_an_id_map_states_the_whole_map(copy, old, new, problem):
    copy.replace("hosts/acme1.yml", old, new)
    fails(copy, problem)


def test_cluster_refusals(copy):
    copy.write("virt.yml", {**copy.data("virt.yml"), "clusters": {
        "one": {"members": ["hv1", "desk1"], "master": "fw", "link": "admin",
                "quorum_device": "nowhere"},
        "two": {"members": ["hv1"], "master": "hv1", "link": "lab", "quorum_device": "store"}}})
    with pytest.raises(ModelError) as caught:
        copy.load()
    problems = "\n".join(caught.value.problems)
    for text in ("cluster one: master fw is no member",
                 "cluster one: member desk1 holds no address on link admin",
                 "cluster one: quorum_device nowhere is no host",
                 "cluster two: quorum_device store provides no qnetd service",
                 "cluster two: link lab is no segment",
                 "cluster two: hv1 is a member of cluster one already"):
        assert text in problems


# The quorum device is a qnetd provider on the link and no member.
@pytest.mark.parametrize("old, new, problem", [
    ("quorum_device: quorum", "quorum_device: hv2",
     "cluster pair: quorum_device hv2 is a member; the device votes from outside the cluster"),
    ("quorum_device: quorum", "quorum_device: store",
     "cluster pair: quorum_device store provides no qnetd service"),
])
def test_quorum_device_refusals(copy_two, old, new, problem):
    copy_two.replace("virt.yml", old, new)
    fails(copy_two, problem)


def test_a_quorum_device_off_the_link_is_refused(copy_two):
    copy_two.replace("attachments/admin.yml", "50: {owner: quorum, interface: net0}", "")
    copy_two.append("attachments/office.yml", "50: {owner: quorum, interface: net0}\n")
    fails(copy_two, "cluster pair: quorum_device quorum holds no address on link admin")


# Guest backups, the hypervisor's own.
def test_guest_backups(site, second):
    nightly = second.virt.guest_backups["nightly"]
    assert (nightly.host, nightly.storage, nightly.guests, nightly.exclude, nightly.mode,
            nightly.compress, nightly.keep, nightly.content) == (
        "hv1", "dumps", "all", ("quorum",), "snapshot", "zstd", {"daily": 7, "weekly": 4},
        ("backup",))
    assert nightly.exclude_ids == (900,)  # A guest the model does not hold, by id
    weekly = site.virt.guest_backups["weekly"]
    assert (weekly.guests, weekly.hosts, weekly.bandwidth, weekly.mail) == (
        None, ("jump",), 51200, None)


@pytest.mark.parametrize("old, new, problem", [
    ("host: hv1\n    storage: dumps", "host: hv2\n    storage: dumps",
     "guest backup nightly: host hv2 is a member of cluster pair, whose jobs the master hv1 "
     "holds"),
    ("storage: dumps", "storage: vmdata",
     "guest backup nightly: storage vmdata is zfspool; dumps go to a dir storage or an NFS "
     "share"),
    ("storage: dumps", "storage: nowhere",
     "guest backup nightly: storage nowhere is no NFS share of storage.yml and no storage of "
     "virt.yml"),
    ("exclude: [quorum, 900]", "exclude: [desk1]",
     "guest backup nightly: desk1 is no guest of hv1, hv2"),
    # An id that is a modelled guest's goes by name; an id is a positive integer
    ("exclude: [quorum, 900]", "exclude: [quorum, 202]",
     "guest backup nightly: exclude id 202 is the modelled guest jump; exclude it by name"),
    ("exclude: [quorum, 900]", "exclude: [quorum, 0]",
     "guest backup nightly: exclude 0 is neither a guest name nor a guest id"),
    ("exclude: [quorum, 900]", "exclude: [quorum, 900, 900]",
     "guest backup nightly: exclude lists 900 twice"),
    ("keep: {daily: 7, weekly: 4}", "keep: {}",
     "guest backup nightly keep: names at least one of last, hourly, daily, weekly, monthly, "
     "yearly"),
    ("guests: all\n    exclude: [quorum, 900]",
     "guests: {classes: [managed]}\n    exclude: [quorum]",
     "guest backup nightly: exclude goes with guests: all"),
])
def test_guest_backup_refusals(copy_two, old, new, problem):
    copy_two.replace("virt.yml", old, new)
    fails(copy_two, problem)


def test_a_guest_backup_onto_an_smb_share_is_refused(copy_two):
    copy_two.replace("virt.yml", "storage: dumps", "storage: family")
    fails(copy_two, "guest backup nightly: storage family is no NFS share")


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


def test_one_zfspool_storage_spans_the_nodes(second):
    # Two nodes, one pool name each (keys tank and tank-hv2): one storage on both.
    assert second.storage.pools["tank-hv2"].zpool == "tank"
    assert second.storage.pools["tank"].zpool == "tank"  # the key unless stated
    assert second.virt.storages["vmdata"].nodes == ("hv1", "hv2")


def test_connection_follows_the_effective_rules(copy):
    # An earlier deny for the admin sources beats the later allows (the segment, the diag
    # agent's caller flow) on every address of the host.
    copy.append("policy.yml", "  no-admin-ssh: {from: admin-sources, to: {service: sshd}, "
                              "action: deny, order: early}\n")
    site = copy.load()
    with pytest.raises(ModelError, match=re.escape(
            "192.0.2.10: flow no-admin-ssh (deny) on hv1")):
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


def test_the_reserve_stays_free(copy):
    """The guests fit the total (65536 MiB) but not the total less the reserve (8192)."""
    copy.replace("hosts/store.yml", "memory: 2048,", "memory: 60000,")
    fails(copy, "host hv1: the guests that start with it take 64864 MiB, its profile has "
                "65536 MiB and keeps 8192 MiB for the host")




def test_a_volume_hands_a_directory_to_a_guest_of_its_host(copy):
    copy.replace("storage.yml", "data: {host: spoke1, mount: /srv/data, size: 100, type: ssd}",
                 "data: {host: spoke1, mount: /srv/data, size: 100, type: ssd}\n"
                 "  chat: {host: hv1, mount: /srv/chat, size: 10, "
                 "mounts: [{host: store, path: /chat, subdir: state, shift: true}]}")
    assert GuestMount(None, "volume chat", "/srv/chat", "/chat", False, "state", True) \
        in guest_mounts(copy.load(), "store")


def test_an_appliance_placement_takes_vm_options():
    c = Check()
    raw = {"parent": "hv1", "vmid": 901, "firmware": "bios"}
    placement = placement_of(c, raw, "appliance", "host fw")
    assert not c.problems
    assert placement.vm["firmware"] == "bios" and placement.vm["machine"] == "q35"


# A guest's attachment on its own tunnel interface

def _with_tunnel(copy, interface: str, row: str) -> None:
    copy.replace("hosts/jump.yml", "classes: [bastion]\n",
                 "classes: [bastion]\ndefault_route: backend\n")
    copy.replace("hosts/jump.yml", "  - {name: net1, type: ethernet}\n",
                 "  - {name: net1, type: ethernet}\n  - " + interface + "\n")
    copy.append("attachments/remote.yml", row)


def test_a_guests_tunnel_needs_no_bridge_on_its_node_and_is_no_nic(copy):
    _with_tunnel(copy, "{name: wg0, type: wireguard}",
                 "11: {owner: jump, interface: wg0, static: true}\n")
    site = copy.load()
    rec = next(a for a in site_addresses(site) if a.owner == "jump" and a.segment == "remote")
    assert (rec.interface, rec.mac) == ("wg0", None)
    spec = guest(site, "jump")
    assert [n.interface for n in spec.nics] == ["net0", "net1"]
    assert spec.tunnels == ("wireguard",)
    bound = bind_lxc_container(site, "hv1")
    assert bound["lxc_container_modules"] == ["wireguard"]
    assert [n["interface"] for n in bound["lxc_container_guests"]["jump"]["nics"]] == [
        "net0", "net1"]


def test_a_node_whose_guests_dial_no_tunnel_loads_no_module(site):
    assert guest(site, "jump").tunnels == ()
    assert bind_lxc_container(site, "hv1")["lxc_container_modules"] == []


def test_a_guests_row_on_a_port_still_needs_the_parents_bridge(copy):
    _with_tunnel(copy, "{name: wg0, type: wireguard}",
                 "11: {owner: jump, interface: net1, static: true}\n")
    fails(copy, "container jump: on segment remote, where parent hv1 holds no address and "
                "carries no bridge")


def _backend_guest(copy, kind: str = "container") -> None:
    """A guest whose one address is on hv1's host-only bridge, and a flow that opens its sshd
    to the controller: that flow alone once made a direct ssh connection."""
    copy.write("hosts/back1.yml", {
        "kind": kind, "os": "debian-12", "classes": ["managed"],
        "interfaces": [{"name": "net0", "type": "ethernet"}],
        "placement": {"parent": "hv1", "vmid": 209, "storage": "guests",
                      **({"image": "debian-ct"} if kind == "container" else {})}})
    copy.append("attachments/backend.yml", "4: {owner: back1, interface: net0, static: true}\n")
    copy.append("policy.yml", "  back1-ssh: {from: admin-sources, to: {service: sshd}, "
                              "action: allow}\n")
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, backend]}")


def test_a_guest_behind_a_host_only_bridge_is_reached_through_its_parent(copy):
    """The controller routes to no host-only bridge, so a guest on one alone is never
    a direct address: its parent is the jump where the guest's rules admit the parent there
    (the implicit jump flow, from the parent's one address there), else a container falls
    back to pct."""
    _backend_guest(copy)
    site = copy.load()
    assert connection(site, "back1") == Connection("ssh", "198.51.100.4", "hv1")
    jump = next(f for f in rendered_flows(site) if f.name == "jump-hv1-back1")
    assert jump.source == Ref("address", "hv1/backend")
    # A carrier reached through its parent is no carrier: a jump has one hop.
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: back1}")
    found = unreachable_targets(copy.load())["robot1"]
    assert (found.via, found.rule) == ("back1", "back1 is reached through hv1 itself, and a "
                                                "jump has one hop")
    copy.append("site.yml", "policy: {kinds: {jump: manual}}\n")
    assert connection(copy.load(), "back1") == Connection("pct", "192.0.2.10", "hv1")


def test_a_vm_behind_a_host_only_bridge_without_a_hop_is_refused(copy):
    _backend_guest(copy, kind="vm")
    copy.append("site.yml", "policy: {kinds: {jump: manual}}\n")
    with pytest.raises(ModelError, match=re.escape(
            "back1: the controller reaches no ssh endpoint on it, and it is no container to "
            "reach through its node (198.51.100.4: backend is routed from no other segment")):
        connection(copy.load(), "back1")


def test_an_on_demand_container_is_the_operators_to_run(site, copy):
    """Autostart off, flagged to its node's role, and its node and tool projected,
    so a converge leaves it as it finds it and a stopped one is left out of a run."""
    from fundament_model.inventory import inventory

    assert not guest(site, "acme1").operator_run  # ephemeral: the node's, as before
    assert "fundament_operator_run" not in inventory(site).hosts["acme1"]
    copy.replace("hosts/acme1.yml", "presence: ephemeral", "presence: on-demand")
    changed = copy.load()
    spec = guest(changed, "acme1")
    assert (spec.operator_run, spec.onboot) == (True, False)
    row = bind_lxc_container(changed, "hv1")["lxc_container_guests"]["acme1"]
    assert (row["operator_run"], row["onboot"]) == (True, False)
    assert inventory(changed).hosts["acme1"]["fundament_operator_run"] == {
        "node": "hv1", "manager": "pct", "id": "204"}
    copy.replace("hosts/acme1.yml", "disk: 2}", "disk: 2, onboot: true}")
    fails(copy, "container acme1: onboot on a guest of presence on-demand")


def test_a_guests_encrypted_directory_is_opened_by_its_host_only(copy):
    """The volume is the node's: its row opens it before the guests' rows run, no guest runs the
    row, and the guest receives the directory as a mount its root owns (`pct` shifts nothing)."""
    from fundament_model.bindings import bind_guest_volumes
    from fundament_model.profile_table import role_list

    copy.replace("storage.yml", "volumes:\n",
                 "volumes:\n  vault-data: {host: hv1, mount: /srv/vault, size: 20, mounts: "
                 "[{host: store, path: /srv/vault, subdir: files, shift: true}]}\n")
    site = copy.load()
    opens = "fundament.virt.guest_volumes"
    node = [r.role for r in role_list(site, "hv1")]
    assert node.index(opens) < node.index("fundament.virt.lxc_container")
    assert [h for h in site.hosts if opens in {r.role for r in role_list(site, h)}] == ["hv1"]
    assert bind_guest_volumes(site, "hv1")["guest_volumes_volumes"] == {"vault-data": {
        "mount": "/srv/vault", "size": 20, "device": "", "slot": "host/hv1/luks-vault-data",
        "subdirs": ["files"]}}
    guests = bind_lxc_container(site, "hv1")["lxc_container_guests"]
    # The guest's own start unit requires the mount: a volume that did not open fails that start.
    assert bind_guest_volumes(site, "hv1")["guest_volumes_units"] == {
        f"pve-container@{guests['store']['vmid']}.service": ["/srv/vault"]}
    [mount] = [m for m in guests["store"]["mounts"] if m["dest"] == "/srv/vault"]
    assert (mount["src"], mount["dest"], mount["shift"], mount["owner"]) == (
        "/srv/vault/files", "/srv/vault", True, 100000)

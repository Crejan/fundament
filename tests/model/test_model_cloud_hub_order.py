"""The cloud hub as a site states it, converged role by role: each role finds what an earlier one
left. The hub is the example site's tunnel anchor as a rented VM of the classes `cloud-hub` and
`hypervisor`, with WireGuard and IKEv2 interfaces, a guests' bridge, a resolver for it, a dir
storage, an encrypted volume and two guests, one of them behind a published port."""

from __future__ import annotations

from fundament_model import role_list
from fundament_model.bindings import bind_cloud_hub_firewall, bind_proxmox, bind_unbound_resolver
from fundament_model.resolve import host_addresses, site_addresses

HUB = "anchor1"


def _hub(copy) -> None:
    copy.write(f"hosts/{HUB}.yml", {
        "kind": "cloud_vm", "os": "debian-13", "classes": ["cloud-hub", "hypervisor"],
        "default_route": "uplink",
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0a:01"},
                       {"name": "wgn", "type": "wireguard", "listen_port": 51820},
                       {"name": "ipsec0", "type": "ipsec"},
                       {"name": "vmbr9", "type": "bridge"}],
        "placement": {"provider": "cloudy", "account": "svc", "instance_type": "small-2",
                      "location": "eu-1", "image": {"template": "debian"},
                      "os_volume": {"size": 20}},
        "names": [{"name": "anchor-gw", "public": True}]})
    copy.write("attachments/remote.yml", {
        1: {"owner": HUB, "interface": "ipsec0", "static": True},
        10: {"owner": "spoke1", "interface": "wg0", "static": True}})
    copy.write("attachments/uplink.yml", {2: {"owner": "fw", "interface": "wan0", "static": True},
                                          3: {"owner": HUB, "interface": "eth0", "static": True}})
    copy.replace("services.yml", "anchor:\n  type: node-anchor",
                 "ike:\n  type: ikev2\n  provided_by: {host: anchor1}\n  segments: [uplink]\n"
                 "anchor:\n  type: node-anchor")
    # The guests' resolver is the hub's own, on their bridge.
    copy.append("services.yml", "hubdns:\n  type: dns\n  provided_by: {host: anchor1}\n"
                "  segments: [edge-bridge]\n  params: {suffixes: [intra.example]}\n")
    copy.replace("segments.yml", "  members: admins\n  egress: deny\n  role: vpn",
                 "  members: admins\n  role: vpn")
    copy.append("segments.yml", "edge-bridge:\n  masquerade: true\n  role: backend\n"
                "  prefix: 198.51.100.224/28\n  gateway: 1\n")
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, edge-bridge]}")
    copy.write("attachments/edge-bridge.yml", {
        1: {"owner": HUB, "interface": "vmbr9", "static": True},
        10: {"owner": "web1", "static": True}, 11: {"owner": "db1", "static": True}})
    for name, vmid, n in (("web1", 401, 1), ("db1", 402, 2)):
        copy.write(f"hosts/{name}.yml", {
            "kind": "container", "os": "debian-12", "classes": ["managed"],
            "interfaces": [{"name": "net0", "type": "ethernet", "mac": f"02:00:00:00:0c:0{n}"}],
            "placement": {"parent": HUB, "vmid": vmid, "storage": "hubdir", "image": "debian-ct",
                          "chassis": {"memory": 512, "vcpus": 1, "disk": 4}}})
    virt = copy.data("virt.yml")
    virt["storages"]["hubdir"] = {"type": "dir", "backing": "/srv/data/pve", "nodes": [HUB]}
    copy.write("virt.yml", virt)
    storage = copy.data("storage.yml")
    storage["volumes"]["guests"] = {
        "host": HUB, "mount": "/srv/data", "size": 100,
        "mounts": [{"host": "web1", "path": "/srv", "subdir": "web1", "shift": True}]}
    copy.write("storage.yml", storage)


# Each pair: the role that runs first, the role that needs what it left, and what that is.
LEFT = [
    ("fundament.network.wireguard", "fundament.cloud.cloud_hub_firewall",
     "the tunnel the default drop admits ssh on is up"),
    ("fundament.linux.admin_keys", "fundament.cloud.cloud_hub_firewall",
     "the management path is final before the default drop"),
    ("fundament.network.wg_fallback_ssh", "fundament.cloud.cloud_hub_firewall",
     "the fallback door stands before the default drop"),
    ("fundament.cloud.cloud_hub_firewall", "fundament.virt.proxmox_install",
     "no Proxmox listener exists before the firewall stands"),
    ("fundament.linux.host_tls", "fundament.virt.proxmox_install",
     "apt refreshes its cache before the enterprise source the packages drop answers 401"),
    ("fundament.virt.proxmox", "fundament.virt.proxmox_listeners",
     "the daemons and /etc/default/pveproxy are the packages'"),
    ("fundament.virt.proxmox", "fundament.network.unbound_resolver",
     "the enterprise source is disabled before any later apt refresh"),
    ("fundament.virt.proxmox", "fundament.cloud.node_anchor", "the same"),
    ("fundament.virt.proxmox", "fundament.network.ikev2_responder", "the same"),
    ("fundament.virt.proxmox", "fundament.virt.guest_volumes", "the same"),
    ("fundament.virt.guest_volumes", "fundament.virt.container_state_datasets",
     "a dir storage on the volume is made after the volume is mounted"),
    ("fundament.virt.container_state_datasets", "fundament.virt.lxc_container",
     "pct create needs the storage"),
    ("fundament.virt.guest_volumes", "fundament.virt.lxc_container",
     "a guest never starts on a directory of a volume that is not mounted"),
    ("fundament.virt.proxmox_listeners", "fundament.cloud.cloud_hub_listener_check",
     "the check reads the listeners after every daemon has bound"),
]


def test_a_cloud_hubs_roles_each_find_what_an_earlier_one_left(copy):
    _hub(copy)
    order = [r.role for r in role_list(copy.load(), HUB)]
    for first, then, left in LEFT:
        assert first in order and then in order, (first, then)
        assert order.index(first) < order.index(then), f"{then} runs before {first}: {left}"
    # Nothing runs between the install and the baseline that disables the enterprise source,
    # and the last role of the host is the check of its listeners.
    install = order.index("fundament.virt.proxmox_install")
    assert order[install + 1] == "fundament.virt.proxmox"
    assert order[-1] == "fundament.cloud.cloud_hub_listener_check"


def test_a_rented_vm_with_guests_states_its_way_out_as_an_interface_and_no_provider_address_enters_a_rule(  # noqa: E501
        copy):
    """The hub names the provider-assigned port its default route leaves by and holds no
    attachment, so no address of the provider's network is in the model for a rule to carry;
    the guests' masquerade and the hub's guest egress rule take that port."""
    _hub(copy)
    hub = copy.data(f"hosts/{HUB}.yml")
    hub["default_route"] = "eth0"
    copy.write(f"hosts/{HUB}.yml", hub)
    for segment in ("uplink", "admin"):
        rows = copy.data(f"attachments/{segment}.yml")
        copy.write(f"attachments/{segment}.yml",
                   {k: v for k, v in rows.items() if v.get("owner") != HUB})
    copy.replace("services.yml", "segments: [uplink]\nanchor:", "segments: [remote]\nanchor:")
    site = copy.load()
    (row,) = bind_cloud_hub_firewall(site, HUB)["cloud_hub_firewall_guest_egress"]
    assert row == {"source": "198.51.100.224/28", "out_interface": "eth0"}
    assert not [a for a in host_addresses(site_addresses(site), HUB) if a.interface == "eth0"]


def test_a_host_resolves_the_names_of_the_guests_on_its_own_bridge(copy):
    """The hub's resolver file names its own Unbound first, and that Unbound holds the name of a
    guest on the hub's bridge: the lookup of a program on the hub (the responder's fetch of the
    signer's list) is answered there. What keeps a program from being asked past that file is
    the resolver file's role, shown on a trial machine."""
    _hub(copy)
    copy.replace("segments.yml", "edge-bridge:\n  masquerade: true",
                 "edge-bridge:\n  zone: edge\n  masquerade: true")
    copy.replace("services.yml", "suffixes: [intra.example]",
                 "suffixes: [intra.example], upstreams: [203.0.113.53]")
    web = copy.data("hosts/web1.yml")
    web["names"] = [{"name": "web1", "at": "edge-bridge"}]
    copy.write("hosts/web1.yml", web)
    site = copy.load()
    address = next(a.address for a in host_addresses(site_addresses(site), "web1"))
    held = {n["name"]: n["address"]
            for n in bind_unbound_resolver(site, HUB)["unbound_resolver_names"]}
    assert held[f"web1.edge.{site.info.base_domain}"] == address
    node = bind_proxmox(site, HUB)
    assert node["proxmox_resolver_owner"] == "product"
    assert node["proxmox_dns_servers"][0] == "127.0.0.1"

"""A pool the host terminates IKEv2 for reaches the hub host itself by the flows of the site, and
only through the responder."""

from __future__ import annotations

import ipaddress
import json
import shutil
import subprocess
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_model.bindings import bind_cloud_hub_firewall, bind_ikev2_responder

ROLE = Path(__file__).resolve().parents[2] / (
    "collections/ansible_collections/fundament/cloud/roles/cloud_hub_firewall")
INSIDE = Path(__file__).with_name("hub_pool_namespace.py")
RESPONDER = ROLE.parents[2] / "network/roles/ikev2_responder"
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name("ansible-playbook")


def _hub_responder(copy):
    """The example site's anchor as the hub that is also the IKEv2 responder of the pool `remote`,
    whose members include the controller's segment, and a flow of the admin sources to every
    ssh daemon."""
    copy.write("hosts/anchor1.yml", {
        "kind": "machine", "os": "debian-12", "classes": ["managed", "cloud-hub"],
        "default_route": "uplink",
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0a:01"},
                       {"name": "wgn", "type": "wireguard", "listen_port": 51820},
                       {"name": "ipsec0", "type": "ipsec"}],
        "names": [{"name": "anchor-gw", "at": "uplink", "public": True}]})
    copy.write("attachments/remote.yml", {
        1: {"owner": "anchor1", "interface": "ipsec0", "static": True},
        10: {"owner": "spoke1", "interface": "wg0", "static": True}})
    copy.write("attachments/uplink.yml", {2: {"owner": "fw", "interface": "wan0", "static": True},
                                          3: {"owner": "anchor1", "interface": "eth0",
                                              "static": True}})
    copy.replace("services.yml", "anchor:\n  type: node-anchor",
                 "ike:\n  type: ikev2\n  provided_by: {host: anchor1}\n  segments: [uplink]\n"
                 "anchor:\n  type: node-anchor")
    copy.replace("segments.yml", "  members: admins\n  egress: deny\n  role: vpn",
                 "  members: admins\n  role: vpn")
    # A guest behind the host's bridge, the spokes' way: the forward table's.
    copy.append("segments.yml", "edge-bridge:\n  masquerade: true\n  role: backend\n"
                "  prefix: 198.51.100.224/28\n  gateway: 1\n")
    copy.write("attachments/edge-bridge.yml", {
        1: {"owner": "anchor1", "interface": "brx", "static": True},
        10: {"owner": "box1", "static": True}})
    host = copy.data("hosts/anchor1.yml")
    host["interfaces"].append({"name": "brx", "type": "bridge"})
    copy.write("hosts/anchor1.yml", host)
    copy.write("hosts/box1.yml", {"kind": "machine", "os": "debian-12", "classes": ["managed"],
                                  "interfaces": [{"name": "eth0", "type": "ethernet",
                                                  "mac": "02:00:00:00:0b:01"}]})
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, edge-bridge]}")
    copy.replace("policy.yml", "  admin-bastion:", "  admin-ssh-all: {from: admin-sources, "
                 "to: {service: sshd}, action: allow}\n  admin-bastion:")


def test_the_hub_binds_what_a_pool_may_reach_on_the_host_itself_by_its_flows(copy):
    _hub_responder(copy)
    site = copy.load()
    bound = bind_cloud_hub_firewall(site, "anchor1")
    pool = "198.51.100.128/26"
    rows = {(r["flow"], r.get("proto"), r.get("port")): r for r in bound[
        "cloud_hub_firewall_pool_flows"]}
    # The ssh flow and the scrape, from the pool alone, to the host's own addresses.
    ssh = rows["admin-ssh-all", "tcp", "22"]
    assert ssh["from"] == [pool] and "198.51.100.65/32" in ssh["to"]
    assert rows["scrape", "tcp", "9100"]["from"] == [pool]
    # Nothing else a flow states reaches it: no row of a source outside a pool or of the IKE
    # listener, which is public.
    assert all(ipaddress.ip_network(f).subnet_of(ipaddress.ip_network(pool))
               for r in rows.values() for f in r["from"])
    assert not any(r["flow"].startswith("listener-") for r in rows.values())
    # A pool's scrape is no clear-text source, and the tunnel's interface is the WireGuard one:
    # the `ipsec` interface of the pool is no kernel device.
    assert pool not in bound["cloud_hub_firewall_metrics_sources"]
    # The tunnel carries what the rows name: the host's own addresses are in the child's
    # selectors, or the client never sends the traffic into the tunnel.
    selectors = bind_ikev2_responder(site, "anchor1")["ikev2_responder_connections"][0]["local_ts"]
    assert {t for r in rows.values() for t in r["to"]} <= set(selectors)
    assert pool not in selectors
    assert bound["cloud_hub_firewall_ssh_interface"] == "wgn"


def _playbook(path: Path, bound: dict) -> None:
    """The role's own iptables tasks, as they are, with its inputs: what the real run does to the
    host's rules, without the package, the sysctl and the handler a namespace has none of."""
    tasks = [t for t in yaml.safe_load((ROLE / "tasks/main.yml").read_text())
             if "iptables" in yaml.safe_dump(t)]
    for task in tasks:
        task.pop("notify", None)
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    path.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {**defaults, **bound}, "tasks": tasks}]))


def _forward_table(site) -> str:
    """The responder's forward table as its role renders it for the host."""
    inputs = {**yaml.safe_load((RESPONDER / "defaults/main.yml").read_text()),
              **yaml.safe_load((RESPONDER / "vars/main.yml").read_text()),
              **bind_ikev2_responder(site, "anchor1")}
    environment = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    return environment.from_string((RESPONDER / "templates/forward.nft.j2").read_text()).render(
        **inputs)


def _can_run_namespaces() -> str | None:
    """Why the check cannot run here, or None."""
    for tool in ("unshare", "ip", "nc", "iptables", "nft"):
        if shutil.which(tool) is None:
            return f"no {tool} on PATH"
    if not ANSIBLE_PLAYBOOK.exists():
        return "no ansible-playbook beside the interpreter"
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "ip", "link", "add",
                            "x0", "type", "dummy"], capture_output=True)
    return None if probe.returncode == 0 else "no user and network namespaces to create"


@pytest.mark.skipif(_can_run_namespaces() is not None, reason=_can_run_namespaces() or "")
def test_a_pool_reaches_the_gateway_host_itself_only_by_its_flows_and_only_through_the_tunnel(
        copy, tmp_path):
    """The role's rules against a real ESP tunnel between two namespaces: the pool's address
    through the tunnel reaches what its flows name on the host and nothing else, and the same
    address in clear, as a forged one arrives from outside, reaches nothing. Run with
    `iptables` on PATH (the distribution's `iptables`, nftables-backed) and permission to create
    user and network namespaces; skipped, with the reason, where it cannot."""
    _hub_responder(copy)
    site = copy.load()
    bound = bind_cloud_hub_firewall(site, "anchor1")
    # The metrics port is a flow of the pool and an address of the host the flow names.
    node, admin, guest = "198.51.100.65", "192.0.2.20", "198.51.100.234"
    cases = [
        {"label": "ssh_on_a_flow_through", "through": "tunnel", "address": node, "port": 22},
        {"label": "scrape_on_a_flow_through", "through": "tunnel", "address": node, "port": 9100},
        {"label": "any_port_on_a_flow_for_any_through", "through": "tunnel", "address": admin,
         "port": 23},
        {"label": "no_flow_through", "through": "tunnel", "address": node, "port": 23},
        {"label": "ssh_to_a_guest_on_the_bridge_through", "through": "tunnel", "address": guest,
         "port": 22},
        {"label": "no_flow_to_a_guest_through", "through": "tunnel", "address": guest, "port": 23},
        {"label": "ssh_to_a_guest_in_clear", "through": "clear", "address": guest, "port": 22},
        {"label": "ssh_in_clear", "through": "clear", "address": node, "port": 22},
        {"label": "scrape_in_clear", "through": "clear", "address": node, "port": 9100},
    ]
    _playbook(tmp_path / "play.yml", bound)
    (tmp_path / "forward.nft").write_text(_forward_table(site))
    plan = {"playbook": str(tmp_path / "play.yml"), "nft": str(tmp_path / "forward.nft"),
            "pool_address": "198.51.100.140", "addresses": [node, admin],
            "selectors": bind_ikev2_responder(site, "anchor1")["ikev2_responder_connections"][0][
                "local_ts"],
            "guest": {"address": guest, "gateway": "198.51.100.225"}, "cases": cases,
            "scratch": str(tmp_path), "ansible_playbook": str(ANSIBLE_PLAYBOOK)}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    run = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount",
                          sys.executable, "-I", str(INSIDE), str(tmp_path / "plan.json")],
                         capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stdout + run.stderr
    result = json.loads(run.stdout.splitlines()[-1])
    assert result["opened"] == {
        "ssh_on_a_flow_through": True, "scrape_on_a_flow_through": True,
        "any_port_on_a_flow_for_any_through": True, "no_flow_through": False,
        "ssh_to_a_guest_on_the_bridge_through": True, "no_flow_to_a_guest_through": False,
        "ssh_to_a_guest_in_clear": False, "ssh_in_clear": False, "scrape_in_clear": False}
    assert result["changed"] == 0, "a second run changes nothing"

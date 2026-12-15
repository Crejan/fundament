"""A gateway on a cloud VM whose responder is down: no pool, so no tunnel for the controller.

The site is example-two with the controller in the pool a cloud VM's responder ends, a
container on that VM's bridge and a second cloud VM that is its WireGuard spoke. The run's
own parts make the connections in network namespaces: the model's projection, the way the
runner chooses, the ssh configuration it writes and the firewalls the model renders, with a
real sshd on each host (`gateway_way_namespace.py`).
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge import cli, play, ways
from fundament_cli.converge.errors import Refused
from fundament_model import load_site
from fundament_model.inventory import inventory, rerouted
from fundament_model.masquerade import host_rules

ROOT = Path(__file__).resolve().parents[2]
SITE = ROOT / "tests/model/fixtures/sites/example-two"
NAMESPACE = Path(__file__).with_name("gateway_way_namespace.py")
_PATH = os.environ.get("PATH", "") + ":/usr/sbin:/sbin"
_HOSTS = ("gw", "guest", "spoke")


def _edit(root: Path, rel: str, old: str, new: str) -> None:
    text = (root / rel).read_text()
    assert old in text, f"{old!r} not in {rel}"
    (root / rel).write_text(text.replace(old, new))


def _write(root: Path, rel: str, data) -> None:
    (root / rel).write_text(yaml.safe_dump(data, sort_keys=False))


def _cloud_vm(**more):
    return {"kind": "cloud_vm", "os": "debian-12",
            "placement": {"provider": "nimbus", "account": "lookup", "instance_type": "small-2",
                          "location": "eu-1", "image": {"template": "debian"},
                          "os_volume": {"size": 20}}, **more}


def _cloud_site(tmp_path: Path) -> Path:
    root = tmp_path / "example-two"
    shutil.copytree(SITE, root)
    _write(root, "hosts/gw.yml", _cloud_vm(
        classes=["managed", "cloud-hub", "incus-host"],
        interfaces=[{"name": "eth0", "type": "ethernet"}, {"name": "ipsec0", "type": "ipsec"},
                    {"name": "wg0", "type": "wireguard", "listen_port": 51821,
                     "peers": [{"host": "spoke", "allowed": []}]},
                    {"name": "incusbr0", "type": "bridge"}],
        names=[{"name": "vpn", "public": True}]))
    _write(root, "hosts/spoke.yml", _cloud_vm(
        classes=["managed"],
        interfaces=[{"name": "eth0", "type": "ethernet"},
                    {"name": "wg0", "type": "wireguard",
                     "peers": [{"host": "gw", "allowed": ["roam"], "endpoint": {"name": "vpn"},
                                "keepalive": 25}]}],
        names=[{"name": "relay", "public": True}]))
    _write(root, "hosts/guest.yml", {
        "kind": "container", "classes": ["managed"],
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0b:02"}],
        "placement": {"parent": "gw", "vmid": 901, "chassis": {"memory": 512, "vcpus": 1}}})
    _write(root, "cloud.yml", {"templates": [{"provider": "nimbus", "families": ["debian"],
                                              "name": "_nb_ debian 12", "version": "12",
                                              "region": "eu-1"}]})
    with (root / "segments.yml").open("a") as handle:
        handle.write("star:\n  role: vpn\n  prefix: 203.0.113.0/28\n  gateway: 1\n"
                     "hub-net:\n  role: backend\n  prefix: 203.0.113.16/28\n  gateway: 1\n"
                     "  masquerade: true\n")
    _write(root, "attachments/star.yml", {
        1: {"owner": "gw", "interface": "wg0", "static": True},
        3: {"owner": "spoke", "interface": "wg0", "static": True}})
    _write(root, "attachments/hub-net.yml", {
        1: {"owner": "gw", "interface": "incusbr0", "static": True},
        2: {"owner": "guest", "interface": "eth0", "static": True}})
    _write(root, "attachments/roam.yml", {1: {"owner": "gw", "interface": "ipsec0",
                                              "static": True}})
    _write(root, "attachments/uplink.yml", {1: {"owner": "fw", "interface": "wan0",
                                                "static": True}})
    for host, interface in (("gw", "wg0"), ("spoke", "wg0")):
        directory = root / f"public/host/{host}"
        directory.mkdir(parents=True)
        shutil.copy(next((SITE / "public").rglob("wireguard-*.pub")),
                    directory / f"wireguard-{interface}.pub")
    _edit(root, "segments.yml", "  members: family\n  egress: deny\n  role: vpn\n"
          "  prefix: 192.0.2.128/27", "  members: family\n  role: vpn\n"
          "  prefix: 192.0.2.128/27")
    _edit(root, "segments.yml", "uplink:\n  role: public", "uplink:\n  egress: deny\n"
          "  role: public")
    _edit(root, "services.yml", "ike:\n  type: ikev2\n  provided_by: {host: fw}",
          "ike:\n  type: ikev2\n  provided_by: {host: gw}")
    _edit(root, "services.yml", "provided_by: {host: gw}\n  segments: [uplink]",
          "provided_by: {host: gw}\n  segments: []")
    _edit(root, "services.yml", "segment: [guest, office, roam]", "segment: [guest, office]")
    _edit(root, "hosts/fw.yml", "  - {name: ipsec0, type: ipsec, key: enc0}\n", "")
    _edit(root, "site.yml", "providers:\n", "providers:\n  dns-host: {type: public-dns, "
          "zone: example.net, driver: rfc2136}\n")
    _edit(root, "site.yml", "controller: {segment: admin}", "controller: {segment: roam}")
    _edit(root, "virt.yml", "images:\n", "images:\n  debian-incus: {kind: incus-image, "
          "os: debian-12, arch: amd64, source: 'images:debian/12', version: '12', "
          "cloud_init: none}\n")
    _edit(root, "policy.yml", "admin-sources: {segments: [admin]}",
          "admin-sources: {segments: [admin, roam]}")
    _edit(root, "policy.yml", "flows:\n",
          "flows:\n  roam-ssh: {from: roamers, to: {service: sshd}, action: allow}\n")
    return root


def _unavailable() -> str | None:
    tools = [shutil.which(t, path=_PATH) for t in ("unshare", "nsenter", "nft", "ip", "sshd",
                                                  "ssh-keygen")]
    if not all(tools):
        return "needs unshare, nsenter, nft, ip and OpenSSH's sshd"
    probe = subprocess.run(["unshare", "--user", "--map-current-user", "--keep-caps", "--net",
                            "true"], capture_output=True)
    return None if probe.returncode == 0 else "unprivileged user namespaces are not available"


def _ssh_rules(site, host: str) -> list[dict]:
    """The host's own rules for tcp 22, in order, as the model renders them."""
    return [{"action": r.action, "sources": list(r.sources),
             "destinations": list(r.destinations)}
            for r in host_rules(site, host)
            if r.family == 4 and r.proto in (None, "tcp")
            and (r.ports is None or 22 in range(r.ports.first, r.ports.last + 1))]


@pytest.mark.skipif(_unavailable() is not None, reason=str(_unavailable()))
def test_the_controller_converges_a_gateway_host_and_what_lies_behind_it_while_its_responder_is_down(  # noqa: E501
        tmp_path):
    root = _cloud_site(tmp_path)
    site = load_site(root)
    inv = inventory(site)
    # What the model says on its own: the pool's address, which exists while the responder runs.
    assert inv.hosts["gw"]["fundament_public"] == "vpn.example.net"
    assert inv.hosts["guest"]["fundament_jump"]["host"] == "gw"
    assert inv.hosts["spoke"]["fundament_behind"]["host"] == "gw"
    addresses = {h: inv.hosts[h]["ansible_host"] for h in _HOSTS}
    plan = {
        "site": str(root), "addresses": addresses,
        "rules": {h: _ssh_rules(site, h) for h in _HOSTS},
        # The gateway's own address on each of its links.
        "gateway": {"guest": "203.0.113.17", "spoke": "203.0.113.1"},
        "path": _PATH,
    }
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    run = subprocess.run(
        ["unshare", "--user", "--map-current-user", "--keep-caps", "--net",
         sys.executable, str(NAMESPACE), str(tmp_path / "plan.json")],
        capture_output=True, text=True, timeout=240, env={**os.environ, "PATH": _PATH})
    assert run.returncode == 0, run.stderr + run.stdout
    got = json.loads(run.stdout.splitlines()[-1])

    public = {"gw": "198.18.0.2", "spoke": "198.18.1.2"}
    down = got["down"]
    # The gateway at its public address, where its door is open; the guest through it; the
    # spoke through it, since its own firewall leaves its public address shut.
    assert down["ways"] == {"gw": {"address": public["gw"]}, "spoke": {"through": True}}
    assert down["reached"] == {
        "gw": ["198.18.0.1", public["gw"]],
        "guest": ["203.0.113.17", addresses["guest"]],
        "spoke": ["203.0.113.1", addresses["spoke"]]}
    assert any(line.startswith(f"to gw: its public name vpn.example.net ({public['gw']})")
               and f"{addresses['gw']} does not answer" in line for line in down["lines"])
    # The first contact, no key known yet: the public side first, the same way in.
    assert got["first"]["ways"] == {"gw": {"address": public["gw"]}}
    # The responder runs and the controller is in the pool: the tunnel, as the model says.
    assert got["up"]["ways"] == {}
    assert got["up"]["reached"]["gw"][1] == addresses["gw"]

    # The play's inventory source carries the same ways: the plugin dials what was probed.
    chosen = rerouted(inv, down["ways"])
    assert chosen.hosts["guest"]["fundament_jump"]["address"] == public["gw"]
    assert chosen.hosts["spoke"]["fundament_jump"]["address"] == public["gw"]
    source = tmp_path / "site.fundament.yml"
    source.write_text(json.dumps({"plugin": "fundament.core.site", "site": str(root),
                                  "ways": down["ways"]}))
    listed = subprocess.run(
        [sys.executable, "-m", "ansible", "inventory", "-i", str(source), "--list"],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"),
             "ANSIBLE_INVENTORY_ENABLED": "fundament.core.site"})
    assert listed.returncode == 0, listed.stderr
    hostvars = json.loads(listed.stdout, object_hook=lambda o: o.get("__ansible_unsafe", o))[
        "_meta"]["hostvars"]
    assert hostvars["gw"]["ansible_host"] == public["gw"]
    assert hostvars["spoke"]["fundament_jump"]["address"] == public["gw"]


def test_a_run_that_may_hop_through_a_gateway_takes_at_for_it(tmp_path):
    inv = inventory(load_site(_cloud_site(tmp_path)))
    tunnel = inv.hosts["spoke"]["ansible_host"]
    stated, known = "198.51.100.7", {"gw": {"k-gw"}, "spoke": {"k-spoke"}}

    def choose(at, known=known, tunnel_up=False, hosts=("spoke",)):
        def probe(_inv, host, address, hop):
            through = hop is not None and hop["address"] == stated
            return [f"k-{host}"] if through or (tunnel_up and address == tunnel) else []

        return ways.choose(inv, cli.contacted(inv, list(hosts)), known=known, at=at,
                           probe=probe, resolver=lambda name: [])

    # The VPN is down and no public name answers: the spoke through the gateway as stated.
    chosen, way, taken = choose({"gw": stated})
    assert way == {"gw": {"address": stated}, "spoke": {"through": True}}
    assert chosen.hosts["spoke"]["fundament_jump"]["address"] == stated
    assert f"to gw: {stated}, given by --at" in [w.line for w in taken]
    # The same command again once the tunnel answers: taken, not refused.
    _, way, taken = choose({"gw": stated}, tunnel_up=True)
    assert way == {"gw": {"address": stated}}
    assert f"to gw: {stated}, given by --at" in [w.line for w in taken]
    # No key of the gateway known here: a run on the spoke is not its first contact.
    with pytest.raises(Refused, match="--at gw: no key of it is known here"):
        choose({"gw": stated}, known={"spoke": {"k-spoke"}})
    # No run uses it: the spoke's own way is stated, or no host of the run is behind it.
    with pytest.raises(Refused, match="--at gw: no cloud VM this run connects to"):
        choose({"gw": stated, "spoke": "198.51.100.8"})
    with pytest.raises(Refused, match="--at gw: no cloud VM this run connects to"):
        choose({"gw": stated}, hosts=("fw",))


def test_a_play_decides_the_way_to_a_signer_on_a_cloud_spoke_while_the_responder_is_down(
        tmp_path):
    root = _cloud_site(tmp_path)
    _edit(root, "services.yml", "provided_by: {host: hv2}\n  segments: [admin]\n  params: {oidc",
          "provided_by: {host: spoke}\n  segments: [star]\n  params: {oidc")
    site = load_site(root)
    inv = inventory(site)
    # No `-e` value names the signer: the play decides its way all the same.
    hosts = cli.contacted(inv, list(play.unnamed_hosts(site, inv)))
    stated = "198.51.100.7"

    def probe(_inv, host, address, hop):
        return [f"k-{host}"] if hop is not None and hop["address"] == stated else []

    _, way, _ = ways.choose(inv, hosts, known={"gw": {"k-gw"}, "spoke": {"k-spoke"}},
                            at={"gw": stated}, probe=probe, resolver=lambda name: [])
    assert way["spoke"] == {"through": True}

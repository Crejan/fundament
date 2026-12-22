"""The netplan renderer, what its role removes and renders beside it, and the watchdog's
decision."""

from __future__ import annotations

import base64
import configparser
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import textwrap
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

from fundament_model.entities import Interface
from fundament_model.netconfig import netplan, pins, uplink_egress
from fundament_model.profile_table import bound_values

BOND = {"mode": "802.3ad"}
ROOT = Path(__file__).resolve().parents[2]
INTERFACES = ROOT / "collections/ansible_collections/fundament/network/roles/network_interfaces"
WATCHDOG = ROOT / ("collections/ansible_collections/fundament/network/roles/wg_fallback_ssh/"
                   "files/wg_fallback_ssh.py")


def _swap(site, host, *interfaces):
    hosts = {**site.hosts, host: replace(site.hosts[host], interfaces=interfaces)}
    return replace(site, hosts=hosts)


def _iface(name, kind="ethernet", **fields):
    base = dict(mac=None, members=(), parent=None, bridge=None, description=None, mtu=None,
                dhcp=False, coalesce=None, match=None, mode=None, primary=None, uplink=False,
                role=None, far_end=None, key=None, listen_port=None, peers=())
    return Interface(name=name, type=kind, **{**base, **fields})


def test_the_uplink_is_critical_and_an_undeclared_port_stays_out(site):
    plan = netplan(site, "desk1", BOND)
    overrides = {"route-metric": 90, "use-domains": True}
    assert plan["ethernets"]["lan0"] == {
        "renderer": "networkd", "dhcp4": True, "dhcp6": True, "critical": True,
        "dhcp-identifier": "mac", "accept-ra": True,
        "dhcp4-overrides": overrides, "dhcp6-overrides": overrides}
    assert "tp0" not in plan["ethernets"]
    assert plan["ethernets"]["cam0"] == {"addresses": ["203.0.113.1/24"], "mtu": 9000,
                                         "optional": True}


def _bonded(site):
    return _swap(site, "desk1",
                 _iface("lan0", "bond", members=("m0", "m1"), uplink=True, mac="02:00:00:00:03:01"),
                 _iface("m0", mac="02:00:00:00:03:01"), _iface("m1", mac="02:00:00:00:03:02"))


def test_a_bond_is_built_and_never_pinned(site):
    bonded = _bonded(site)
    plan = netplan(bonded, "desk1", BOND)
    assert plan["bonds"]["lan0"]["critical"] is True
    assert plan["bonds"]["lan0"]["macaddress"] == "02:00:00:00:03:01"
    assert plan["ethernets"] == {"m0": {"renderer": "networkd"}, "m1": {"renderer": "networkd"}}
    assert set(pins(bonded, "desk1")) == {"m0", "m1"}


def _saved(section, name, port=None, **keys):
    """A file as NetworkManager's netplan backend writes it, one definition."""
    match = {} if port is None else {"match": {"name": port}}
    return yaml.safe_dump({"network": {"version": 2, section: {
        name: {"renderer": "NetworkManager", **match, **keys}}}})


def test_a_users_saved_connection_survives_a_converge(site):
    saved = {
        "wifi": _saved("wifis", "NM-1", "wl0"),
        "free-port": _saved("ethernets", "NM-2", "tp0"),
        "vpn": _saved("nm-devices", "NM-3"),
        "uplink-changed": _saved("ethernets", "lan0"),  # merges into the uplink's stanza
        "uplink-second": _saved("ethernets", "NM-4", "lan0"),
        "secondary-changed": _saved("ethernets", "cam0"),
        "lab-vlan": _saved("vlans", "cam0.5", link="cam0"),
        "uplink-vlan": _saved("vlans", "lan0.5", link="lan0"),
    }
    files = {f"/etc/netplan/90-NM-{k}.yaml": v for k, v in saved.items()}
    others = [f"/etc/netplan/{n}" for n in ("00-installer-config.yaml", "01-network.yaml",
                                            "01-network-manager-all.yaml", "50-cloud-init.yaml")]
    variables = {"network_interfaces_netplan": netplan(site, "desk1", BOND),
                 "network_interfaces_netplan_files": {
                     "files": [{"path": p} for p in [*others, *files]]}}
    tasks = yaml.safe_load((INTERFACES / "tasks/main.yml").read_text())

    def loop(register):
        task = next(t for t in tasks if t.get("register") == register)
        return Templar(loader=DataLoader(), variables=variables).template(
            trust_as_template(task["loop"]))

    read = loop("network_interfaces_saved")
    assert read == list(files)
    variables["network_interfaces_saved"] = {"results": [
        {"item": p, "content": base64.b64encode(files[p].encode()).decode()} for p in read]}
    assert set(loop("network_interfaces_cleanup")) == {
        "/etc/netplan/00-installer-config.yaml", "/etc/netplan/01-network-manager-all.yaml",
        "/etc/netplan/50-cloud-init.yaml", "/etc/netplan/90-NM-uplink-changed.yaml",
        "/etc/netplan/90-NM-uplink-second.yaml", "/etc/netplan/90-NM-secondary-changed.yaml",
        "/etc/netplan/90-NM-uplink-vlan.yaml"}


def _render(template, variables):
    return Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template((INTERFACES / "templates" / template).read_text()))


def test_a_workstations_uplink_is_not_networkmanagers(site):
    prefix = "fundament.network.network_interfaces."
    for workstation, theirs in ((site, ("lan0",)), (_bonded(site), ("lan0", "m0", "m1"))):
        values, problems = bound_values(workstation, "desk1")
        assert problems == []
        bound = {k.removeprefix(prefix): p.value for k, p in values.items()
                 if k.startswith(prefix)}
        network = yaml.safe_load(_render("netplan.yaml.j2", bound))["network"]
        stanzas = {**network["ethernets"], **network.get("bonds", {})}
        assert {n: stanzas[n].get("renderer") for n in theirs} == dict.fromkeys(theirs, "networkd")

        # NetworkManager lets a client overrule netplan's udev mark, not its own keyfile list;
        # and a file that sets the key instead of appending replaces the list.
        lists = [_render("nm-uplink.conf.j2", bound),
                 (INTERFACES / "files/nm-unmanaged-bmc.conf").read_text()]
        listed = []
        for text in lists:
            conf = configparser.ConfigParser(interpolation=None, delimiters=("=",))
            conf.read_string(text)
            assert "unmanaged-devices" not in conf["keyfile"]
            listed += conf["keyfile"]["unmanaged-devices+"].split(",")
        assert {f"interface-name:={n}" for n in theirs} <= set(listed)

    tasks = (INTERFACES / "tasks/main.yml").read_text()
    assert "system-connections" not in tasks and ".nmconnection" not in tasks


def _interfaces(workstation):
    values, problems = bound_values(workstation, "desk1")
    assert problems == []
    prefix = "fundament.network.network_interfaces."
    return {k.removeprefix(prefix): p.value for k, p in values.items() if k.startswith(prefix)}


def test_the_uplink_leaves_by_its_ports_with_one_source_mac(site):
    assert uplink_egress(site, "desk1") == {"ports": ["lan0"], "mac": "02:00:00:00:03:01"}
    assert uplink_egress(_bonded(site), "desk1") == {"ports": ["m0", "m1"],
                                                     "mac": "02:00:00:00:03:01"}
    # The egress filter lets nothing through that the netplan does not state; a device the
    # netplan began to put on the uplink would be dropped until the filter derives its exemption.
    assert set(netplan(site, "desk1", BOND)) <= {"version", "renderer", "ethernets", "bonds"}


def test_the_filters_unit_waits_for_each_port_and_comes_before_the_network(site):
    # A dash is escaped in a unit's name; the model's port names allow one.
    unit = _render("uplink-egress.service.j2",
                   {"network_interfaces_egress": {"ports": ["wan-0"], "mac": "02:00:00:00:03:01"}})
    assert "After=nftables.service sys-subsystem-net-devices-wan\\x2d0.device" in unit
    assert "Before=network-pre.target systemd-networkd.service NetworkManager.service" in unit
    assert "ExecStop=" not in unit
    bonded = _render("uplink-egress.service.j2", _interfaces(_bonded(site)))
    assert "sys-subsystem-net-devices-m0.device sys-subsystem-net-devices-m1.device" in bonded


# What the hook sees is measured in a network namespace of the test's own: no host, no root. The
# bond's mode is no matter to it, active-backup stands in for 802.3ad, which has no partner here.
_IN_NAMESPACE = textwrap.dedent(r"""
    import json, socket, struct, subprocess, sys

    ruleset, mode = sys.argv[1:]
    def sh(*argv):
        subprocess.run(argv, check=True, capture_output=True)
    def ping(dev, target):
        subprocess.run(["ping", "-c1", "-W1", "-I", dev, target], capture_output=True)
    def dropped():
        out = json.loads(subprocess.run(["nft", "-j", "list", "table", "netdev",
                                         "fundament_uplink_egress"], check=True,
                                        capture_output=True, text=True).stdout)
        counts = {"tagged": 0, "foreign": 0}
        for item in out["nftables"]:
            rule = item.get("rule")
            if rule:
                packets = [e["counter"]["packets"] for e in rule["expr"] if "counter" in e]
                if packets:
                    kind = "tagged" if "8021q" in json.dumps(rule["expr"]) else "foreign"
                    counts[kind] += packets[0]
        return counts

    if mode == "plain":
        sh("ip", "link", "add", "lan0", "type", "veth", "peer", "name", "p0")
        sh("ip", "link", "set", "lan0", "address", "02:00:00:00:03:01")
        ports = ["lan0"]
        sh("ip", "link", "set", "p0", "up")
    else:
        sh("ip", "link", "add", "bond0", "type", "bond", "mode", "active-backup")
        sh("ip", "link", "set", "bond0", "address", "02:00:00:00:03:01")
        for i, port in enumerate(("m0", "m1")):
            sh("ip", "link", "add", port, "type", "veth", "peer", "name", f"p{i}")
            sh("ip", "link", "set", port, "address", f"02:00:00:00:03:0{i + 1}")
            sh("ip", "link", "set", port, "master", "bond0")
            sh("ip", "link", "set", f"p{i}", "up")
        sh("ip", "link", "set", "bond0", "name", "lan0")
        ports = ["m0", "m1"]
    sh("ip", "link", "set", "lan0", "up")
    for port in ports:
        sh("ip", "link", "set", port, "up")
    sh("nft", "-f", ruleset)

    sh("ip", "addr", "add", "192.0.2.1/24", "dev", "lan0")
    ping("lan0", "192.0.2.9")
    # LACP and LLDP leave a member with its own address; the same address on IP does not.
    own = bytes.fromhex("020000000302" if mode == "bond" else "020000000377")
    def frame(kind):
        return b"\x01\x80\xc2\x00\x00\x0e" + own + struct.pack("!H", kind) + bytes(46)
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    s.bind((ports[-1], 0))
    s.send(frame(0x88cc)); s.send(frame(0x8809))
    plain = dropped()
    try:
        s.send(frame(0x0800))
    except OSError:  # a frame the hook drops is refused to the sender
        pass
    after_ip = dropped()

    sh("ip", "link", "add", "link", "lan0", "name", "lan0.10", "type", "vlan", "id", "10")
    sh("ip", "link", "set", "lan0.10", "up")
    sh("ip", "addr", "add", "198.51.100.1/24", "dev", "lan0.10")
    ping("lan0.10", "198.51.100.9")
    after_vlan = dropped()
    sh("ip", "link", "add", "link", "lan0", "name", "mv0", "type", "macvlan")
    sh("ip", "link", "set", "mv0", "up")
    sh("ip", "addr", "add", "203.0.113.1/24", "dev", "mv0")
    ping("mv0", "203.0.113.9")
    print(json.dumps([plain, after_ip, after_vlan, dropped()]))
""")


# nft and ip live in sbin, which an unprivileged shell often has off its path.
_PATH = os.environ.get("PATH", "") + ":/usr/sbin:/sbin"


def _namespace_works():
    needs = [shutil.which(tool, path=_PATH) for tool in ("unshare", "nft", "ip", "ping")]
    if not all(needs):
        return "needs unshare, nft, ip and ping"
    probe = subprocess.run([needs[0], "-Urn", needs[2], "link", "add", "probe0", "type", "dummy"],
                           capture_output=True)
    return None if probe.returncode == 0 else "no user and network namespace for this user"


@pytest.mark.skipif((_why := _namespace_works()) is not None, reason=str(_why))
def test_nothing_tagged_or_foreign_leaves_a_workstations_uplink(site, tmp_path):
    kernel = subprocess.run(["uname", "-r"], capture_output=True, text=True).stdout
    if tuple(int(n) for n in kernel.split("-")[0].split(".")[:2]) < (5, 16):
        pytest.skip(f"kernel {kernel.strip()} has no nftables egress hook")
    (tmp_path / "namespace.py").write_text(_IN_NAMESPACE)
    for mode, workstation in (("plain", site), ("bond", _bonded(site))):
        ruleset = tmp_path / f"{mode}.nft"
        ruleset.write_text(_render("uplink-egress.nft.j2", _interfaces(workstation)))
        ran = subprocess.run(
            ["unshare", "-Urn", sys.executable, "-I", str(tmp_path / "namespace.py"),
             str(ruleset), mode], capture_output=True, text=True, env={**os.environ, "PATH": _PATH})
        assert ran.returncode == 0, ran.stderr
        own, ip_from_foreign, vlan, macvlan = json.loads(ran.stdout)
        # The uplink's own frames, and a member's LACP and LLDP, are let out.
        assert own == {"tagged": 0, "foreign": 0}
        # The same foreign source address is dropped as soon as it is no link-layer control frame.
        assert ip_from_foreign == {"tagged": 0, "foreign": 1}
        # A VLAN on top of the uplink is dropped, a macvlan with its own address likewise.
        assert vlan["tagged"] > 0 and vlan["foreign"] == 1
        assert macvlan["foreign"] > vlan["foreign"]


def _watchdog():
    spec = importlib.util.spec_from_file_location("wg_fallback_ssh", WATCHDOG)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_door_follows_the_one_peer_and_is_enforced_every_tick():
    w = _watchdog()
    assert w.decide(w.tunnel_state(None, 900) == w.LOST, False) == w.OPEN
    assert w.decide(w.tunnel_state(901, 900) == w.LOST, False) == w.OPEN
    assert w.decide(w.tunnel_state(10, 900) == w.LOST, True) == w.CLOSE
    assert w.decide(w.tunnel_state(10, 900) == w.LOST, False) == w.NONE
    assert w.handshake_age(["other 100", "peer 90"], "peer", 100.0) == 10.0
    assert w.handshake_age(["peer 0"], "peer", 100.0) is None


def test_a_door_of_an_older_setting_leaves_no_rule_behind():
    """A changed port leaves no old door: every INPUT rule of the door's tag that is not the
    current spec is deleted, a rule of another tag is left to its writer."""
    w = _watchdog()
    tag = "fundament-wg-fallback"
    rows = [f"-A INPUT -p tcp -m tcp --dport 2222 -m comment --comment {tag} -j ACCEPT",
            f"-A INPUT -p tcp -m tcp --dport 22 -m comment --comment {tag} -j ACCEPT",
            f"-A INPUT -p tcp -m tcp --dport 22 -m comment --comment {tag} -j ACCEPT",
            "-A INPUT -p tcp -m tcp --dport 2200 -m comment --comment other-writer -j ACCEPT"]

    class Firewall:
        def lines(self, *argv):
            assert argv == ("-S", "INPUT")
            return list(rows)

        def succeeded(self, *argv):
            assert argv[:2] == ("-D", "INPUT")
            rows.remove(next(row for row in rows if row.split()[2:] == list(argv[2:])))
            return True

    w.IptablesBackend(Firewall(), 22, tag).retire()
    assert rows == [f"-A INPUT -p tcp -m tcp --dport 22 -m comment --comment {tag} -j ACCEPT",
                    "-A INPUT -p tcp -m tcp --dport 2200 -m comment --comment other-writer "
                    "-j ACCEPT"]


def _stub(path: Path, body: str) -> str:
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return str(path)


def _door_on_a_gateway(tmp_path, **settings):
    """The watchdog of a host that is the site's IKEv2 responder, run against stand-ins that keep
    their state in files: a `systemctl` that answers for the one unit, an `iptables` whose INPUT
    holds the door's rule from `-I` until `-D`."""
    w = _watchdog()
    unit, door = tmp_path / "unit-state", tmp_path / "door"
    config = {
        "unit": "strongswan", "backend": "iptables", "state_file": str(tmp_path / "state"),
        "metrics_file": str(tmp_path / "wg_fallback.prom"),
        "wg_command": _stub(tmp_path / "wg", "exit 1\n"),
        "systemctl_command": _stub(tmp_path / "systemctl", f"""\
state=$(cat {unit} 2>/dev/null || echo inactive)
echo "$state"
[ "$state" = active ]
"""),
        "iptables_command": _stub(tmp_path / "iptables", f"""\
case "$1" in
  -C) [ -e {door} ] ;;
  -I) touch {door} ;;
  -D) rm -f {door} ;;
esac
"""), **settings}
    (tmp_path / "settings.json").write_text(json.dumps(config))
    settled = w.load_settings(tmp_path / "settings.json", w.SCHEMA)

    def tick(state: str | None):
        if state is not None:
            unit.write_text(state + "\n")
        w.Watchdog(settled).run()
        return door.exists()

    tick.exit_code = lambda: w.main(str(tmp_path / "settings.json"))

    return tick


def test_a_door_that_should_stand_and_does_not_fails_the_tick(tmp_path):
    """The converge waits for one tick before a firewall role shuts public SSH: a firewall that
    takes no rule stops it there instead of leaving the host with no way back."""
    refusing = _stub(tmp_path / "refusing", "exit 1\n")
    assert _door_on_a_gateway(tmp_path, iptables_command=refusing).exit_code() == 1
    assert _door_on_a_gateway(tmp_path).exit_code() == 0


def test_the_controller_reaches_a_gateway_host_whose_responder_is_down(tmp_path):
    """Public SSH is open while the responder does not run or has never run, closed while it
    runs, and enforced against the firewall's own answer on every tick: the host is the way
    into its own pool, so a handshake of no peer can stand in for it."""
    tick = _door_on_a_gateway(tmp_path)
    # Never installed: the first converge at the provider's address is no exception.
    assert tick(None) is True
    assert tick("active") is False
    assert tick("failed") is True
    assert tick("inactive") is True
    assert tick("active") is False
    # A rule another role removed while the responder is down is put back on the next tick.
    (tmp_path / "door").unlink(missing_ok=True)
    assert tick("activating") is True


CONVERGE = ROOT / "collections/ansible_collections/fundament/core/playbooks/converge.yml"
DOOR_ROLE = ROOT / "collections/ansible_collections/fundament/network/roles/wg_fallback_ssh"


def test_a_converge_that_shuts_public_ssh_needs_no_new_connection_after_it(tmp_path):
    """The responder shuts public SSH once it runs. A converge keeps the door open until its last
    task on the host: the watchdog shuts nothing while the converge's marker stands, the role
    places the marker ahead of the responder, and every tier's play ends its work on the host with
    the task that lifts the marker and ticks, only the controller's own mark after it."""
    hold = tmp_path / "hold"
    tick = _door_on_a_gateway(tmp_path, hold_file=str(hold))
    assert tick(None) is True
    hold.write_text("")
    assert tick("active") is True, "a door shut while the converge still has work on the host"
    assert tick("active") is True
    hold.unlink()
    assert tick("active") is False
    # A marker of a converge that died runs out, and the door shuts as it always did.
    hold.write_text("")
    os.utime(hold, (0, 0))
    assert tick("active") is False

    placed = [t["name"] for t in yaml.safe_load((DOOR_ROLE / "tasks/main.yml").read_text())]
    assert placed.index("Hold the door open while this converge runs") < placed.index(
        "Take one tick of the watchdog now")

    plays = [p for p in yaml.safe_load(CONVERGE.read_text()) if p.get("post_tasks")]
    assert len(plays) == 7
    for play in plays:
        names = [t["name"] for t in play["post_tasks"]]
        assert names == ["Let the door shut now that the roles are done",
                         "Mark that the host's roles ran to the end"], play["name"]
        lift = play["post_tasks"][0]["ansible.builtin.include_role"]
        assert (lift["name"], lift["tasks_from"]) == (
            "fundament.network.wg_fallback_ssh", "release.yml")

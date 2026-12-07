"""The resolver of a site's cloud part: a gateway host that is the IKEv2 responder, an Incus host
and the site's resolver, a second cloud VM on its WireGuard segment and a pool that is no client of
the resolver. What strongSwan, systemd-resolved, Unbound and Incus do with what is rendered is not
run here."""

from __future__ import annotations

import ipaddress
import json
import shutil
import subprocess
import sys

import jinja2
import pytest
import yaml
from test_model_hub_pool_flows import ANSIBLE_PLAYBOOK, INSIDE, ROLE, _playbook
from test_model_ikev2_responder import _cloud_responder, _second_pool

from fundament_model.bindings import (
    bind_cloud_hub_firewall,
    bind_ikev2_responder,
    bind_split_dns,
    bind_unbound_resolver,
    bind_unbound_stub_zones,
)
from fundament_model.profile_table import role_list
from fundament_model.query import live_names, public_names

NETWORK = ROLE.parents[2] / "network/roles"
STAR, BRIDGE = "203.0.113.0/28", "198.51.100.224/28"


def _cloud_part(copy):
    """The cloud responder `gw` with an Incus bridge, the centre of a WireGuard star and the
    resolver of the star and of the pool `roam`; the spoke `spk` dials it by its public name. The
    pool `ops` is no client of the resolver."""
    _cloud_responder(copy)
    _second_pool(copy)
    # The cloud VM holds no address on the site's own segments.
    office = copy.data("attachments/office.yml")
    del office[40]
    copy.write("attachments/office.yml", office)
    gw = copy.data("hosts/gw.yml")
    gw["classes"].append("incus-host")
    gw["interfaces"] += [{"name": "brx", "type": "bridge"},
                         {"name": "wg0", "type": "wireguard", "listen_port": 51821,
                          "peers": [{"host": "spk", "allowed": []}]}]
    copy.write("hosts/gw.yml", gw)
    spk = {**gw, "classes": ["managed"], "names": [{"name": "spk", "public": True}],
           "interfaces": [{"name": "eth0", "type": "ethernet"},
                          {"name": "wg0", "type": "wireguard",
                           "peers": [{"host": "gw", "allowed": [], "endpoint": {"name": "vpn"},
                                      "keepalive": 25}]}]}
    copy.write("hosts/spk.yml", spk)
    copy.append("segments.yml", f"star:\n  role: vpn\n  prefix: {STAR}\n  gateway: 1\n"
                f"  zone: star.vpn\ngw-net:\n  role: backend\n  masquerade: true\n"
                f"  prefix: {BRIDGE}\n  gateway: 1\n  zone: gw-net\n")
    copy.write("attachments/star.yml", {1: {"owner": "gw", "interface": "wg0", "static": True},
                                        2: {"owner": "spk", "interface": "wg0", "static": True}})
    copy.write("attachments/gw-net.yml", {1: {"owner": "gw", "interface": "brx", "static": True}})
    copy.append("services.yml", "cloud-resolver:\n  type: dns\n  provided_by: {host: gw}\n"
                "  segments: [star, roam]\n  params: {upstreams: [203.0.113.53]}\n")


def _render(role: str, template: str, **inputs) -> str:
    environment = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    return environment.from_string(
        (NETWORK / role / "templates" / template).read_text()).render(**inputs)


def _inside(address: str, span: str) -> bool:
    first, last = (ipaddress.ip_address(a) for a in span.split("-"))
    return first <= ipaddress.ip_address(address) <= last


def test_a_pool_reaches_the_resolver_its_responder_pushes_through_the_tunnel(copy_two):
    """What a client is handed as its resolver is an address the host puts on itself and hands no
    client, the tunnel carries it, the host's input chain admits it for what came out of the tunnel
    from that pool alone and Unbound binds it and answers the pool. A pool the model names as no
    client of the resolver is handed none and admitted to none."""
    _cloud_part(copy_two)
    site = copy_two.load()
    responder = bind_ikev2_responder(site, "gw")
    firewall = bind_cloud_hub_firewall(site, "gw")
    unbound = bind_unbound_resolver(site, "gw")
    connections = {c["name"]: c for c in responder["ikev2_responder_connections"]}
    pool = connections["roam"]
    [resolver] = pool["dns"]
    held = {a["address"]: a["interface"] for a in responder["ikev2_responder_addresses"]}
    assert held[resolver] == "ipsec0"
    unit = _render("ikev2_responder", "fundament-ikev2-address.service.j2", **responder)
    assert unit.count("ip link add ipsec0 type dummy") == 1
    assert f"ip address add {resolver}/32 dev ipsec0" in unit
    assert not any(_inside(a, r) for c in connections.values() for r in c["ranges"] for a in held)
    assert f"{resolver}/32" in pool["local_ts"]
    asked = {(r["proto"], r["port"]): (r["from"], r["to"])
             for r in firewall["cloud_hub_firewall_pool_flows"] if r.get("port") == "53"}
    assert asked == {(proto, "53"): ([pool["pool"]], [f"{resolver}/32"])
                     for proto in ("tcp", "udp")}
    assert resolver in unbound["unbound_resolver_listen"]
    assert pool["pool"] in unbound["unbound_resolver_allow"]
    # In clear, on any interface, the pool's address is admitted to nothing.
    assert not any(pool["pool"] in r["from"] for r in firewall["cloud_hub_firewall_resolver"])
    other = connections["ops"]
    assert other["dns"] == [] and f"{resolver}/32" not in other["local_ts"]
    assert other["pool"] not in unbound["unbound_resolver_allow"]


def _can_run_namespaces() -> str | None:
    """Why the check cannot run here, or None."""
    for tool in ("unshare", "ip", "nc", "iptables", "nft"):
        if shutil.which(tool) is None:
            return f"no {tool} on PATH"
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "ip", "link", "add",
                            "x0", "type", "dummy"], capture_output=True)
    return None if probe.returncode == 0 else "no user and network namespaces to create"


@pytest.mark.skipif(_can_run_namespaces() is not None, reason=_can_run_namespaces() or "")
def test_a_pool_reaches_the_resolver_its_responder_pushes_through_the_tunnel_in_namespaces(
        copy_two, tmp_path):
    """The hub firewall's own tasks, the responder's forward table and the commands of its address
    unit against a real ESP tunnel carrying the child's selectors: port 53 of the pushed address
    opens through the tunnel and not in clear, and the other pool's address does not open it."""
    _cloud_part(copy_two)
    site = copy_two.load()
    responder = bind_ikev2_responder(site, "gw")
    connections = {c["name"]: c for c in responder["ikev2_responder_connections"]}
    [resolver] = connections["roam"]["dns"]
    firewall = bind_cloud_hub_firewall(site, "gw")
    # The example has no node estate: the one input of the role this host cannot bind.
    firewall["cloud_hub_firewall_spoke_subnet"] = "198.18.0.0/24"
    _playbook(tmp_path / "play.yml", firewall)
    defaults = yaml.safe_load((NETWORK / "ikev2_responder/vars/main.yml").read_text())
    (tmp_path / "forward.nft").write_text(
        _render("ikev2_responder", "forward.nft.j2", **defaults, **responder))
    unit = _render("ikev2_responder", "fundament-ikev2-address.service.j2", **responder)
    cases = [{"label": "the_resolver_through", "through": "tunnel", "address": resolver,
              "port": 53},
             {"label": "no_flow_through", "through": "tunnel", "address": resolver, "port": 23},
             {"label": "the_resolver_in_clear", "through": "clear", "address": resolver,
              "port": 53}]
    plan = {"playbook": str(tmp_path / "play.yml"), "nft": str(tmp_path / "forward.nft"),
            "pool_address": str(connections["roam"]["ranges"][0].split("-")[0]),
            "addresses": [resolver], "selectors": connections["roam"]["local_ts"],
            "address_commands": [line.split("=", 1)[1].split() for line in unit.splitlines()
                                 if line.startswith("ExecStart=")],
            "guest": {"address": "198.51.100.234", "gateway": "198.51.100.225"}, "cases": cases,
            "scratch": str(tmp_path), "ansible_playbook": str(ANSIBLE_PLAYBOOK)}
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    run = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount",
                          sys.executable, "-I", str(INSIDE), str(tmp_path / "plan.json")],
                         capture_output=True, text=True, timeout=180)
    assert run.returncode == 0, run.stdout + run.stderr
    result = json.loads(run.stdout.splitlines()[-1])
    assert result["opened"] == {"the_resolver_through": True, "no_flow_through": False,
                                "the_resolver_in_clear": False}
    assert result["changed"] == 0, "a second run changes nothing"


def test_the_hosts_of_a_cloud_part_resolve_the_sites_private_names(copy_two):
    """The gateway host asks its own Unbound and the second cloud VM the gateway's address on their
    WireGuard segment, each routing the site's private names there and keeping its network's
    resolver for the public ones; that address is bound, answered and admitted. The guests of the
    Incus bridge reach its DHCP and DNS, which asks the host's resolver, and Unbound leaves the
    bridge's address to it."""
    _cloud_part(copy_two)
    site = copy_two.load()
    names = {n.fqdn for n in live_names(site)}
    zones = {z["zone"] for z in bind_unbound_stub_zones(site, "gw")["unbound_stub_zones_zones"]}
    assert names and zones
    public = {n for h in ("gw", "spk") for n in public_names(site, h)}

    def under(name: str, domains: list[str]) -> bool:
        return any(name == d or name.endswith(f".{d}") for d in domains)

    gateway, spoke = bind_split_dns(site, "gw"), bind_split_dns(site, "spk")
    assert gateway["split_dns_servers"] == ["127.0.0.1"]
    assert spoke["split_dns_servers"] == ["203.0.113.1"]
    for bound in (gateway, spoke):
        domains = bound["split_dns_domains"]
        assert all(under(n, domains) for n in (names | zones) - public)
        # What the public DNS answers for a cloud VM stays with the provider's resolver: the
        # spoke dials the gateway by such a name before its tunnel is up.
        assert not any(under(n, domains) for n in public)
        assert site.info.base_domain not in domains
        conf = _render("split_dns", "site-names.conf.j2", **bound)
        assert f"DNS={bound['split_dns_servers'][0]}\n" in conf
        assert "Domains=" + " ".join(f"~{d}" for d in domains) in conf

    unbound = bind_unbound_resolver(site, "gw")
    assert "203.0.113.1" in unbound["unbound_resolver_listen"]
    assert STAR in unbound["unbound_resolver_allow"]
    firewall = bind_cloud_hub_firewall(site, "gw")
    assert {(r["interface"], r["to"], r["proto"], r["port"], tuple(r["from"]))
            for r in firewall["cloud_hub_firewall_resolver"]} == {
        ("wg0", "203.0.113.1/32", proto, "53", (STAR,)) for proto in ("tcp", "udp")}

    assert firewall["cloud_hub_firewall_guest_bridge"] == "brx"
    # The bridge's address is dnsmasq's, also where the site names the bridge's segment.
    copy_two.replace("services.yml", "segments: [star, roam]", "segments: [star, roam, gw-net]")
    named = bind_unbound_resolver(copy_two.load(), "gw")
    assert "198.51.100.225" not in named["unbound_resolver_listen"]

    # Before the roles that dial a private name, and after the resolver that answers it.
    order = [r.role.rsplit(".", 1)[1] for r in role_list(site, "gw")]
    assert order.index("unbound_resolver") < order.index("split_dns") \
        < order.index("ikev2_responder")
    assert "split_dns" in [r.role.rsplit(".", 1)[1] for r in role_list(site, "spk")]

"""Service types and bindings (R3.3), names and DHCP (R3.4)."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    dhcp_options,
    names,
    product_catalogue,
    resolvers,
    search_list,
    time_servers,
)
from fundament_model.entities import Forward, Ref


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_the_product_ships_the_types_the_areas_name():
    types = product_catalogue().service_types
    assert {"dns", "ntp", "smb", "qnetd", "reverse-proxy", "acme-issuer", "static-site",
            "alerting", "dashboards", "log-store", "log-source", "mesh-peer",
            "firewall-gui"} <= set(types)
    assert types["smb"].exports == "smb"
    assert [e.name for e in types["syslog"].endpoints] == ["plain", "tls"]
    transport = types["syslog"].params["transport"]
    assert (transport.required, transport.choices) == (True, ("plain-tcp", "pull"))
    assert {k: v.default for k, v in types["dhcp"].params.items()} == {
        "reservations": True, "owns_subnets": True}
    assert types["identity"].params["restored_copy"].default is False
    assert types["mesh-peer"].params["routes"].default == []
    assert types["mesh-peer"].params["exit_node"].default is False
    assert types["acme-issuer"].endpoints == ()


def test_bindings_take_params_and_forwards(site, second):
    assert site.services["resolver"].params == {"suffixes": ["intra.example"], "upstreams": []}
    assert site.services["dhcp"].params == {"reservations": True, "owns_subnets": True}
    assert site.services["logs"].forwards == (
        Forward("plain", "hv1", "admin", 16514, (Ref("segment", "office"),)),)
    assert second.services["logs"].params == {"transport": "plain-tcp"}
    assert second.services["mesh"].params == {"provider": "overlay", "routes": ["admin"],
                                              "exit_node": False}


@pytest.mark.parametrize("old, new, problem", [
    ("{endpoint: plain, via: hv1,", "{endpoint: syslog, via: hv1,",
     "forward 0: endpoint syslog is no one-port endpoint of the service"),
    ("via: hv1, segment: admin", "via: hv1, segment: guest",
     "service logs forward plain: hv1 holds no address on guest"),
    ("via: hv1, segment: admin", "via: store, segment: office",
     "store provides the service itself; a forward crosses hosts"),
])
def test_bad_forwards(copy, old, new, problem):
    copy.replace("services.yml", old, new)
    fails(copy, problem)


def test_a_syslog_transport_no_role_renders_is_refused_at_load(copy):
    copy.replace("services.yml", "{transport: plain-tcp}", "{transport: tls}")
    with pytest.raises(ModelError, match=r"transport.*tls") as refused:
        copy.load()
    assert "plain-tcp" in str(refused.value)


@pytest.mark.parametrize("segment, port, problem", [
    ("office", 443, "service signin forward https: fw provides https on no address on office"),
    ("guest", 9000, "port 9000/tcp on fw guest is signin's endpoint https there"),
])
def test_the_appliance_remaps_only_a_port_it_serves_to_another(copy, segment, port, problem):
    copy.append("services.yml", "signin:\n  type: http-app\n  provided_by: {host: fw}\n"
                "  segments: [guest]\n  endpoints:\n    https: {port: 9000, proto: tcp}\n"
                f"  forwards:\n    - {{endpoint: https, via: fw, segment: {segment}, "
                f"port: {port}, from: any}}\n")
    fails(copy, problem)


@pytest.mark.parametrize("via, segments, problem", [
    ("fw", "[guest, backend]", "service signin forward https: fw holds no address on backend"),
    ("fw", "[guest, guest]", "segment is a segment or a list of distinct segments"),
    ("fw", "[guest, uplink]", "port 443/tcp on fw uplink is taken by proxy forward https"),
    ("hv1", "[admin, backend]", "only an appliance takes a forward on several segments"),
])
def test_a_forward_on_several_segments(copy, via, segments, problem):
    copy.append("services.yml", "signin:\n  type: http-app\n  provided_by: {host: store}\n"
                "  segments: [office]\n  endpoints:\n    https: {port: 9000, proto: tcp}\n"
                f"  forwards:\n    - {{endpoint: https, via: {via}, segment: {segments}, "
                "port: 443, from: any}\n")
    fails(copy, problem)


def test_a_mesh_peer_names_a_mesh_provider(copy):
    copy.append("services.yml", "mesh:\n  type: mesh-peer\n  provided_by: {host: hv1}\n"
                "  params: {provider: dns-host}\n")
    fails(copy, "service mesh: provider dns-host is no provider of type mesh in site.yml")


def test_a_mesh_peer_routes_segments(copy_two):
    copy_two.replace("services.yml", "routes: [admin]", "routes: [nowhere]")
    fails(copy_two, "service mesh: routes nowhere is no segment")


def test_search_list(site, second):
    assert search_list(site, "office") == ("office.example.org", "admin.example.org",
                                           "example.org")
    assert search_list(site, "backend") == ("example.org",)
    assert search_list(second, "office") == ("office.example.net", "example.net")


def test_a_search_zone_is_a_segment_zone(copy):
    copy.replace("segments.yml", "search: [office, admin]", "search: [office, lab]")
    fails(copy, "segment office: search zone lab is no segment's zone")


def test_resolvers_and_time_servers(site, second):
    assert resolvers(site, "store") == ("192.0.2.65",)
    assert resolvers(site, "hv1") == ("192.0.2.1", "192.0.2.65")
    # Nothing on the VPN pool: an address of the provider the flows admit from there.
    assert resolvers(site, "spoke1") == ("192.0.2.1",)
    assert time_servers(site, "desk1") == ("192.0.2.65",)
    assert resolvers(second, "store") == ("198.51.100.10",)


def test_names_flag_retired_and_public_and_answer_under_the_suffixes(site, second):
    desk = {n.fqdn: n for n in names(site, "desk1")}
    assert desk["old-desk.example.org"].retired
    assert "old-desk.intra.example" not in desk
    # The FQDN's label under the suffix, not the zoned name.
    assert desk["desk1.intra.example"].suffix == "intra.example"
    assert "desk1.office.intra.example" not in desk
    fw = {n.fqdn: n for n in names(site, "fw")}
    assert fw["vpn.example.org"].public and fw["vpn.example.org"].address == "198.51.100.194"
    assert not any(n.suffix for n in names(second, "fw"))


def test_a_public_name_sits_at_a_public_segment(copy):
    copy.replace("hosts/fw.yml", "{name: vpn, at: uplink, public: true}",
                 "{name: vpn, at: admin, public: true}")
    fails(copy, "appliance fw name vpn: a public name sits at a segment with role public")


def test_a_retired_name_still_holds_its_name(copy):
    copy.replace("hosts/store.yml", "  - {name: files}", "  - {name: files}\n  - {name: old-desk}")
    fails(copy, "duplicate name old-desk.example.org")


def test_a_fallback_server_is_one_the_flows_admit(site):
    # guest has no time server of its own; fw's admin address is denied from guest by
    # visitors-not-admin, its office address admitted by visitors-time.
    assert dhcp_options(site, "guest").ntp == ("192.0.2.65",)
    # spoke1 sits on the VPN pool: the operators' flows admit the admin address first.
    assert resolvers(site, "spoke1") == ("192.0.2.1",)


def test_a_pool_whose_clients_reach_no_server_is_refused(copy):
    copy.replace("policy.yml", "  visitors-time: {from: visitors, to: {service: time}, "
                               "action: allow}\n", "")
    fails(copy, "segment guest: no ntp provider is admitted from it; add a flow or an endpoint "
                "there")



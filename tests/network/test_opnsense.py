"""The traps of the OPNsense converge, moved from the role's source, and the derivation."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest
from ansible.errors import AnsibleFilterError
from ansible_collections.fundament.network.plugins.filter import opnsense as f

from fundament_model import opnsense as model
from fundament_model.bindings import bind_opnsense_captive_portal, bind_ufw_base
from fundament_model.policy import flows_between_segments, flows_to
from fundament_model.query import addresses

ROOT = Path(__file__).resolve().parents[2]
UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")


def test_a_derived_uuid_is_one_the_upsert_accepts():
    assert UUID4.fullmatch(model.opnsense_uuid("any seed"))
    assert model.opnsense_uuid("a") == model.opnsense_uuid("a") != model.opnsense_uuid("b")


def test_a_select_map_flattens_to_what_is_selected():
    assert f.flatten({"a": {"selected": 1}, "b": {"selected": 0}, "c": {"selected": "1"}}) == "a,c"


def test_order_and_separator_of_a_multi_value_are_not_drift():
    current = {"interface": {"opt2": {"selected": 1}, "lan": {"selected": 1}},
               "content": "10.0.0.0/8,192.0.2.0/24"}
    assert f.opnsense_diff({"interface": "lan,opt2", "content": "10.0.0.0/8\n192.0.2.0/24"},
                           current) == {}
    assert f.opnsense_diff({"content": "10.0.0.0/8"}, current) != {}


def test_the_plan_creates_updates_and_never_deletes():
    items = [{"uuid": "new", "fields": {"a": "1"}}, {"uuid": "old", "fields": {"a": "1"}},
             {"uuid": "same", "fields": {"a": "1"}}]
    plan = f.opnsense_plan(items, {"old": {"a": "2"}, "same": {"a": "1"}, "gone": {"a": "1"}})
    assert ([e["uuid"] for e in plan["to_create"]], [e["uuid"] for e in plan["to_update"]],
            [e["uuid"] for e in plan["unchanged"]]) == (["new"], ["old"], ["same"])


def test_http_200_with_result_failed_is_a_failure_naming_fields_not_values():
    result = {"status": 200, "item": {"uuid": "u", "description": "d"}, "url": "https://x",
              "user": "KEY", "password": "SECRET",
              "json": {"result": "failed", "validations": {"rule.source_net": "bad 10.0.0.1"}}}
    report = f.opnsense_failures([result], [200], "saved")
    assert report[0]["rejected_fields"] == ["rule.source_net"]
    text = str(report)
    assert "SECRET" not in text and "KEY" not in text and "10.0.0.1" not in text


def test_a_patch_never_creates():
    with pytest.raises(ValueError, match="never creates"):
        f.opnsense_patch_plan([{"uuid": "u", "fields": {"a.b": "1"}}],
                              [{"status": 200, "json": {}}], "subnet4")


def test_a_patch_writes_only_its_fields_nested():
    plan = f.opnsense_patch_plan(
        [{"uuid": "u", "description": "d", "fields": {"a.b": "1", "c": "2"}}],
        [{"status": 200, "json": {"subnet4": {"a": {"b": "0"}, "c": "2", "other": "x"}}}],
        "subnet4")
    assert plan["to_patch"][0]["body"] == {"subnet4": {"a": {"b": "1"}, "c": "2"}}
    assert list(plan["to_patch"][0]["changes"]) == ["a.b"]


def test_the_takeover_deletes_what_stands_in_the_way_before_it_writes():
    row = {"uuid": "mine", "description": "d",
           "fields": {"hw_address": "aa", "ip_address": "1.1.1.1"}}
    items = {"reservation": [row]}
    found = f.opnsense_foreign(items, {"reservation": [
        {"uuid": "hand", "hw_address": "AA", "ip_address": "2.2.2.2", "hostname": "h"},
        {"uuid": "other", "hw_address": "bb", "ip_address": "3.3.3.3", "hostname": "o"},
        {"uuid": "mine", "hw_address": "aa", "ip_address": "1.1.1.1", "hostname": "m"}]})
    assert [e["uuid"] for e in found["takeover"]] == ["hand"]
    assert [e["uuid"] for e in found["foreign"]] == ["other"]
    assert [(s["op"], s["uuid"]) for s in f.opnsense_takeover_steps(items, found)] == [
        ("del", "hand"), ("set", "mine")]


def test_a_reservation_follows_the_hand_made_subnet_of_its_prefix():
    items = {"reservation": [{"uuid": "r", "fields": {"subnet": "derived"}}]}
    found = [{"uuid": "hand", "subnet": "192.0.2.0/26"}]
    out = f.opnsense_resolve_subnets(items, {"derived": "192.0.2.0/26"}, found)
    assert out["reservation"][0]["fields"]["subnet"] == "hand"
    with pytest.raises(AnsibleFilterError, match="192.0.2.0/26"):
        f.opnsense_resolve_subnets(items, {"derived": "192.0.2.0/26"}, [])


def test_a_template_zip_is_the_same_upload_each_time():
    assert f.zip_b64("<html>", "index.html") == f.zip_b64("<html>", "index.html")


def test_every_item_of_the_fixture_has_its_own_uuid_and_a_description(site):
    items = model.items(site, "fw", "[t]", "", ["alias", "rule", "host", "subnet4", "reservation"])
    for rows in items.values():
        assert rows
        assert not [u for u, n in Counter(r["uuid"] for r in rows).items() if n > 1]
        assert all(r["fields"]["description"] for r in rows)


def test_the_rules_keep_the_policy_order(site):
    rules, _ = model.rules_and_aliases(site, "fw", "[t]", "")
    assert [int(r["fields"]["sequence"]) for r in rules] == list(range(1, len(rules) + 1))
    assert len(rules) <= len(flows_between_segments(site, own="fw"))
    assert {r["fields"]["action"] for r in rules} <= {"pass", "block", "reject"}


def test_hand_made_subnets_take_patches_and_owned_ones_do_not(site):
    assert model.patches(site, "fw", ["subnet4", "reservation"]) == {}
    patched = model.patches(site, "fw", ["host", "reservation"])["subnet4"]
    assert {"next_server", "option_data.boot_file_name", "match-client-id"} == set(
        patched[0]["fields"])


def test_a_portal_is_bound_from_its_segment(site):
    portals = bind_opnsense_captive_portal(site, "fw")["opnsense_captive_portal_portals"]
    assert portals["welcome"]["client_id"] == "portal-guest"


# trust and ipsec: the CAs, the IKEv2 server's certificate, a connection per segment

def test_ipsec_names_its_certificates_by_derived_reference(second):
    items = model.items(second, "fw", "[t]", "", ["trust", "ipsec"])
    ca, cert = items["ca"][0]["fields"], items["cert"][0]["fields"]
    assert ca["crt_payload"] == second.site_ca_cert and "prv_payload" not in ca
    assert items["ipsec_local"][0]["fields"]["certs"] == cert["refid"]
    vpn = next(a["fields"] for a in items["ca"]
               if a["fields"]["refid"] == items["ipsec_remote"][0]["fields"]["cacerts"])
    assert vpn["crt_payload"] == second.site_ca_vpn
    assert re.fullmatch(r"[0-9a-f]{13}", ca["refid"])
    # The key is made on the box: the request carries no key and asks for one.
    assert cert["action"] == "external" and items["cert"][0]["names"] == ["vpn.example.net"]
    pool = items["ipsec_pool"][0]
    assert items["ipsec_connection"][0]["fields"]["pools"] == pool["uuid"]
    assert pool["fields"]["addrs"] == "192.0.2.128/27" and pool["fields"]["dns"]


def test_the_tunnel_carries_what_the_policy_lets_the_pool_reach(second):
    child = model.items(second, "fw", "[t]", "", ["trust", "ipsec"])["ipsec_child"][0]
    selectors = child["fields"]["local_ts"].split(",")
    store = next(a.address for a in addresses(second, "store") if a.segment == "office")
    assert f"{store}/32" in selectors
    # The box's own row on the pool is no destination of the tunnel.
    assert not [s for s in selectors if s.startswith("192.0.2.1")]


def test_no_ipsec_segment_derives_no_ipsec_and_no_server_certificate(site):
    items = model.items(site, "fw", "[t]", "", ["trust", "ipsec"])
    assert not {"cert", "ipsec_connection"} & set(items)


def test_ipsec_without_trust_is_refused(second):
    with pytest.raises(model.ModelError, match="needs the trust area"):
        model.items(second, "fw", "[t]", "", ["ipsec"])


def test_the_services_never_bind_the_ipsec_group(second):
    settings = model.settings(second, "fw", ["unbound_general"])
    assert "enc0" not in settings["unbound_general"]["active_interface"]


def test_only_the_request_and_the_certificate_leave_a_certificate_read():
    read = {"json": {"cert": {"csr_payload": "CSR", "crt_payload": "CRT", "prv_payload": "KEY"}}}
    assert f.opnsense_cert_held(read, "cert") == {"csr": "CSR", "crt": "CRT"}
    assert f.opnsense_cert_held({"status": 404}, "cert") == {"csr": "", "crt": ""}


def test_an_install_keeps_the_key_the_box_made():
    entry = {"fields": {"descr": "d", "refid": "0123456789abc", "action": "external",
                        "key_type": "prime256v1", "commonname": "vpn.example.org"}}
    body = f.opnsense_cert_install(entry, "cert", "PEM")["cert"]
    assert body == {"descr": "d", "refid": "0123456789abc", "action": "import_csr",
                    "crt_payload": "PEM"}


@pytest.mark.parametrize("value", ["$6$salt$made-up", "$2y$11$made-up", "made-up-\u00e4",
                                   "made-up\ttab", "made-up ", " made-up"])
def test_a_value_that_could_shut_root_out_is_refused_without_quoting_it(value):
    why = f.opnsense_password_refusal(value)
    assert why and "made-up" not in why


def test_a_printable_password_passes_spaces_inside_and_signs_included():
    assert f.opnsense_password_refusal("Made-up $1 {{ pass }} word") == ""


def test_a_password_write_must_date_the_change_and_keep_root_s_account():
    admins = {"1999": {"selected": 1}, "2000": {"selected": 0}}
    before = {"name": "root", "uid": "0", "group_memberships": admins, "pwd_changed_at": "1.0"}
    assert f.opnsense_root_problems(before, before | {"pwd_changed_at": "2.0"}) == []
    assert f.opnsense_root_problems(before, before) == ["it shows no new password change time"]
    lost = before | {"pwd_changed_at": "2.0", "group_memberships": {"1999": {"selected": 0}}}
    assert f.opnsense_root_problems(before, lost) == ["its group_memberships changed"]
    assert f.opnsense_root_problems(before, {}) == ["the account could not be read back"]


# opnsense-rules: the whole appliance policy from the model

def _rules(site, host="fw"):
    rules, aliases = model.rules_and_aliases(site, host, "[t]", "")
    return rules, {a["fields"]["name"]: a["fields"] for a in aliases}


def _of(rules, flow):
    return [r["fields"] for r in rules if r["description"].split()[1] == flow]


def test_a_multicast_group_renders_on_the_source_segment(site):
    rules, _ = _rules(site)
    (mdns,) = _of(rules, "mdns-office")
    assert (mdns["interface"], mdns["destination_net"], mdns["protocol"],
            mdns["destination_port"]) == ("opt2", "224.0.0.251/32", "UDP", "5353")


def test_a_host_name_is_a_host_alias_in_both_families(site):
    rules, aliases = _rules(site)
    blocks = _of(rules, "visitors-not-tracker")
    assert {r["ipprotocol"] for r in blocks} == {"inet"}  # the guests have no IPv6 prefix
    assert all(r["action"] == "block" for r in blocks)
    alias = aliases[blocks[0]["destination_net"]]
    assert (alias["type"], alias["content"]) == ("host", ["tracker.example.net"])
    passes = _of(rules, "office-mirror")
    assert {r["ipprotocol"] for r in passes} == {"inet46"}
    assert aliases[passes[0]["destination_net"]]["content"] == ["mirror.example.org"]


def test_a_late_block_precedes_the_derived_pass_it_overlaps(site):
    rules, _ = _rules(site)
    order = [r["description"].split()[1] for r in rules]
    assert order.index("visitors-not-tracker") < order.index("egress-guest")


def test_the_sequence_base_moves_the_derived_block():
    items = {"rule": [{"uuid": "a", "fields": {"sequence": "1"}},
                      {"uuid": "b", "fields": {"sequence": "2"}}], "host": [{"fields": {}}]}
    out = f.opnsense_sequence(items, 1000)
    assert [r["fields"]["sequence"] for r in out["rule"]] == ["1001", "1002"]
    assert out["host"] == items["host"]
    with pytest.raises(AnsibleFilterError, match="past 999999"):
        f.opnsense_sequence(items, 999998)


def test_a_listener_renders_where_the_appliance_listens(site, second):
    rules, _ = _rules(site)
    (wg,) = [r for r in _of(rules, "listener-wg-listen") if r["ipprotocol"] == "inet"]
    assert (wg["interface"], wg["source_net"], wg["destination_port"]) == (
        "wan", "0.0.0.0/0", "51820")
    rules, aliases = _rules(second)
    ike = {(r["protocol"], tuple(aliases[r["destination_port"]]["content"])
            if r["destination_port"] in aliases else r["destination_port"])
           for r in _of(rules, "listener-ike") if r["ipprotocol"] == "inet"}
    assert ike == {("UDP", ("500", "4500")), ("ESP", "")}


def test_a_portal_source_is_the_zone_table_and_the_segment_stays_whole(site):
    rules, _ = _rules(site)
    signed = _of(rules, "portal-wiki")
    assert {(r["interface"], r["source_net"]) for r in signed} == {
        ("opt3", "__captiveportal_zone_0")}
    plain = _of(rules, "visitors-to-bastion")
    assert {r["source_net"] for r in plain} == {"192.0.2.128/26"}
    # No host's firewall can tell a signed-in client.
    assert not [r for r in flows_to(site, "jump") if r.flow == "portal-wiki"]


def test_outbound_masquerades_leaving_segments_and_a_tunnelled_forward(site):
    out = model.items(site, "fw", "[t]", "", ["alias", "outbound"])["outbound"]
    public = {(r["fields"]["interface"], r["fields"]["source_net"]) for r in out
              if r["fields"]["interface"] == "wan"}
    assert public == {("wan", "192.0.2.0/26"), ("wan", "192.0.2.64/26"),
                      ("wan", "192.0.2.128/26")}
    (tunnel,) = [r["fields"] for r in out if r["fields"]["interface"] != "wan"]
    pages = next(a.address for a in addresses(site, "spoke1") if a.segment == "remote")
    assert (tunnel["interface"], tunnel["destination_net"], tunnel["source_net"],
            tunnel["target"]) == ("opt4", pages, "203.0.113.128/25", "")
    assert [r["fields"]["sequence"] for r in out] == [str(n) for n in range(1, len(out) + 1)]
    assert model.settings(site, "fw", ["outbound"]) == {"source_nat": {"snat_mode": "hybrid"}}


def test_a_forward_publishes_a_port_on_the_appliance(site):
    fwd = model.items(site, "fw", "[t]", "", ["forward"])["forward"]
    proxy = next(r for r in fwd if "proxy" in r["description"])
    jump = next(a.address for a in addresses(site, "jump") if a.segment == "office")
    assert {k: proxy["fields"][k] for k in ("interface", "destination.port", "target",
                                            "local-port", "source.network", "pass")} == {
        "interface": "wan", "destination.port": "443", "target": jump, "local-port": "443",
        "source.network": "any", "pass": "pass"}
    assert proxy["fields"]["descr"] and "description" not in proxy["fields"]
    body = f.opnsense_write_body({"uuid": "u", "fields": proxy["fields"]}, "rule")["body"]
    assert body["rule"]["destination"]["port"] == "443"


def test_the_appliance_remaps_its_own_listener_on_every_segment_the_forward_lists(second):
    rows = [r for r in model.items(second, "fw", "[t]", "", ["forward"])["forward"]
            if "portal-login" in r["description"]]
    own = next(a.address for a in addresses(second, "fw") if a.segment == "guest")
    # The listener's address on each segment's interface, the IPsec pool's on the IPsec group.
    assert {r["fields"]["interface"]: {k: r["fields"][k] for k in (
        "destination.network", "destination.port", "target", "local-port", "source.network",
        "pass")} for r in rows} == {key: {
            "destination.network": own, "destination.port": "443", "target": own,
            "local-port": "9000", "source.network": "any", "pass": "pass"}
        for key in ("opt3", "opt2", "enc0")}
    # Its reply leaves the box itself: no source NAT follows a remap.
    out = model.items(second, "fw", "[t]", "", ["alias", "outbound"])["outbound"]
    assert not [r for r in out if "portal-login" in r["description"]]


def test_a_pass_into_the_star_its_spoke_does_not_route_back_is_masqueraded(second):
    out = model.items(second, "fw", "[t]", "", ["alias", "outbound"])["outbound"]
    probe = next(a.address for a in addresses(second, "probe") if a.segment == "remote")
    tunnel = {(r["fields"]["source_net"], r["fields"]["destination_net"]) for r in out
              if r["fields"]["interface"] == "opt4"}
    # The spoke's peer entry allows admin back; the clients' segments it does not know, nor
    # the seat's own address its license relation names.
    seat = next(a.address for a in addresses(second, "jump") if a.segment == "office")
    assert tunnel == {("198.51.100.64/26", f"{probe}/32"), ("198.51.100.128/26", f"{probe}/32"),
                      (f"{seat}/32", f"{probe}/32")}


def test_the_spoke_s_own_firewall_admits_the_masquerade_s_tunnel_address(second):
    tunnel = next(a.address for a in addresses(second, "fw") if a.segment == "remote")
    rows = bind_ufw_base(second, "probe")["ufw_base_rules"]
    # The clients arrive as the appliance's tunnel address or, while that NAT is not the
    # product's, as themselves, on the flow's port alone; the management segment the spoke
    # routes back keeps its own prefix.
    assert sorted((r["from"], r["port"]) for r in rows) == [
        ([f"{tunnel}/32", "198.51.100.64/26", "198.51.100.128/26"], "9100"),
        (["198.51.100.0/26"], "9100")]


def test_the_check_plan_shows_both_nat_cases(second):
    items = model.items(second, "fw", "[t]", "", ["alias", "outbound", "forward"])
    lines = [line for area in ("outbound", "forward")
             for line in f.opnsense_plan_summary(f.opnsense_plan(items[area], {}))]
    assert any("portal-login tcp 443" in line for line in lines)
    assert any("clients-metrics" in line and "into opt4" in line for line in lines)


def test_a_hand_made_forward_is_taken_over():
    item = {"uuid": "mine", "description": "d",
            "fields": {"interface": "wan", "protocol": "tcp", "destination.port": "443"}}
    found = f.opnsense_foreign({"forward": [item]}, {"forward": [
        {"uuid": "hand", "interface": "wan", "protocol": "TCP", "destination.port": "443"},
        {"uuid": "auto", "is_automatic": True, "interface": "wan", "protocol": "tcp",
         "destination.port": "443"}]})
    assert [e["uuid"] for e in found["takeover"]] == ["hand"] and not found["foreign"]


def test_an_appliance_bond_pins_no_mac(second):
    assert second.hosts["fw"].interfaces[-1].mac is None


class FakeKea:
    """searchSubnet, getSubnet and setSubnet as OPNsense answers them: setBase upserts the
    caller's uuid, and `subnet` carries a UniqueConstraint ("Subnet must be unique")."""

    def __init__(self, subnets):
        self.subnets = {s["uuid"]: {k: v for k, v in s.items() if k != "uuid"} for s in subnets}

    def search(self):
        return [dict(node, uuid=uuid) for uuid, node in self.subnets.items()]

    def get(self, uuid):
        return {"status": 200, "json": {"subnet4": self.subnets.get(uuid, {})}}

    def set(self, uuid, body):
        node = body["subnet4"]
        if any(other["subnet"] == node["subnet"] for u, other in self.subnets.items()
               if u != uuid):
            return {"result": "failed", "validations": {"subnet4.subnet": "must be unique"}}
        self.subnets[uuid] = {**self.subnets.get(uuid, {}), **node}
        return {"result": "saved"}


def _converge_subnets(api, items):
    wanted = f.opnsense_adopt_subnets(f.opnsense_resolve_subnets(items, {}, api.search()),
                                      api.search())
    foreign = f.opnsense_foreign(wanted, {"subnet4": api.search()})
    rows = wanted["subnet4"]
    plan = f.opnsense_plan(rows, f.opnsense_current_map(rows, [api.get(i["uuid"]) for i in rows],
                                                        "subnet4"))
    results = [api.set(e["uuid"], f.opnsense_write_body(e, "subnet4")["body"])
               for e in plan["to_create"] + plan["to_update"]]
    return wanted, foreign, results


def test_a_hand_made_subnet_of_the_prefix_is_adopted(second):
    items = model.items(second, "fw", "[t]", "", ["subnet4", "reservation"])
    office = next(i for i in items["subnet4"] if i["fields"]["subnet"] == "198.51.100.64/26")
    api = FakeKea([{"uuid": "hand", "subnet": "198.51.100.64/26", "description": "by hand"}])
    # Today's alternative, the derived uuid beside it, fails validation.
    assert api.set(office["uuid"], {"subnet4": {"subnet": "198.51.100.64/26"}})["result"] == \
        "failed"
    wanted, foreign, results = _converge_subnets(api, items)
    assert [(e["uuid"], e.get("adopt")) for e in foreign["takeover"]] == [("hand", True)]
    assert not f.opnsense_takeover_steps(wanted, foreign)
    assert {r["result"] for r in results} == {"saved"}
    assert sorted(s["subnet"] for s in api.subnets.values()) == sorted(
        i["fields"]["subnet"] for i in items["subnet4"])
    assert api.subnets["hand"]["description"] == office["description"]
    on_office = [r for r in wanted["reservation"] if r["fields"]["subnet"] == "hand"]
    assert on_office and len(on_office) == len(
        [r for r in items["reservation"] if r["fields"]["subnet"] == office["uuid"]])
    # The next run finds its own subnet: nothing to take over, nothing to write.
    _, again, results = _converge_subnets(api, items)
    assert not again["takeover"] and not results


def test_a_nat_row_two_segments_or_flows_derive_alike_is_written_once(tmp_path):
    import shutil

    from fundament_model import load_site

    root = tmp_path / "example-two"
    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example-two", root)
    # A second IPsec pool on the IPsec group, taking the portal's forward like the first.
    with (root / "segments.yml").open("a") as out:
        out.write("roam2:\n  members: family\n  egress: deny\n  role: vpn\n"
                  "  prefix: 192.0.2.176/28\n  gateway: 1\n")
    (root / "attachments" / "roam2.yml").write_text(
        "1: {owner: fw, interface: ipsec0, static: true}\n")
    services = root / "services.yml"
    services.write_text(services.read_text().replace(
        "segment: [guest, office, roam]", "segment: [guest, office, roam, roam2]"))
    # A second flow from the same sources into the tunnel, to the same listener.
    policy = root / "policy.yml"
    policy.write_text(policy.read_text() + "  clients-metrics-too: {from: clients, to: "
                      "{service: spoke-metrics}, action: allow, log: true}\n")
    site = load_site(root)
    items = model.items(site, "fw", "[t]", "", ["alias", "outbound", "forward"])
    for area, identity in (("outbound", model._OUTBOUND_IDENTITY),
                           ("forward", model._FORWARD_IDENTITY)):
        keys = [tuple(r["fields"].get(k) for k in identity) for r in items[area]]
        assert len(keys) == len(set(keys)), area
    assert any(r["fields"]["interface"] == "enc0" for r in items["forward"])
    assert any(r["fields"]["interface"] == "opt4" for r in items["outbound"])


# fw-merge: one appliance rule per flow, not per port, family and interface

def _web(remote_as_admin=False, **over):
    from dataclasses import replace

    from fundament_model.entities import PortRange
    from fundament_model.policy import Rule

    base = Rule(flow="web", action="allow", order="normal", log=False, family=4, proto="tcp",
                ports=PortRange(80, 80), sources=(), destinations=("192.0.2.67/32",),
                service="web", interface="admin")
    nets = {"admin": ("192.0.2.0/26", "2001:db8:0:10::/64"),
            "office": ("192.0.2.64/26", "2001:db8:0:20::/64"),
            "remote": ("198.51.100.128/26", "2001:db8:0:40::/64")}
    if remote_as_admin:
        nets["remote"] = nets["admin"]
    return [replace(base, interface=seg, family=fam, proto=proto, ports=PortRange(port, port),
                    sources=(nets[seg][fam // 6],),
                    destinations=("192.0.2.67/32" if fam == 4 else "2001:db8:0:20::a/128",),
                    **over)
            for seg in nets for fam in (4, 6) for proto in ("tcp", "udp") for port in (80, 443)]


def test_ports_protocols_families_of_a_flow_are_one_rule_per_interface_sources(site,
                                                                              monkeypatch):
    monkeypatch.setattr(model, "flows_between_segments", lambda *a, **k: _web())
    rules, aliases = _rules(site)
    got = {r["fields"]["interface"]: r["fields"] for r in rules}
    assert set(got) == {"opt1", "opt2", "opt4"}
    for rule in got.values():
        assert (rule["ipprotocol"], rule["protocol"]) == ("inet46", "TCP/UDP")
        assert (aliases[rule["destination_port"]]["content"]
                == ["80", "443"])
        assert len(aliases[rule["destination_net"]]["content"]) == 2
    # Each interface admits its own segment's networks and no other's.
    assert {k: aliases[r["source_net"]]["content"] for k, r in got.items()} == {
        "opt1": ["192.0.2.0/26", "2001:db8:0:10::/64"],
        "opt2": ["192.0.2.64/26", "2001:db8:0:20::/64"],
        "opt4": ["198.51.100.128/26", "2001:db8:0:40::/64"]}
    assert len({r["source_net"] for r in got.values()}) == 3


def test_interfaces_with_identical_sources_share_one_rule(site, monkeypatch):
    monkeypatch.setattr(model, "flows_between_segments",
                        lambda *a, **k: _web(remote_as_admin=True))
    rules, aliases = _rules(site)
    got = {r["fields"]["interface"]: r["fields"] for r in rules}
    assert set(got) == {"opt1,opt4", "opt2"}
    assert aliases[got["opt1,opt4"]["source_net"]]["content"] == [
        "192.0.2.0/26", "2001:db8:0:10::/64"]


def test_a_rule_that_differs_in_action_or_log_stays_apart(site, monkeypatch):
    from dataclasses import replace

    rules = [replace(r, log=r.interface == "office") for r in _web(remote_as_admin=True)]
    rules += [replace(r, action="deny") for r in _web(remote_as_admin=True)]
    monkeypatch.setattr(model, "flows_between_segments", lambda *a, **k: rules)
    out, _ = _rules(site)
    assert [(r["fields"]["action"], r["fields"]["log"], r["fields"]["interface"]) for r in out] == [
        ("pass", "0", "opt1,opt4"), ("pass", "1", "opt2"), ("block", "0", "opt1,opt4"),
        ("block", "0", "opt2")]


def test_a_merged_rule_keeps_its_identity_across_renderings(site):
    first, _ = _rules(site)
    again, _ = _rules(site)
    assert [r["uuid"] for r in first] == [r["uuid"] for r in again]
    assert len({r["uuid"] for r in first}) == len(first)


def test_an_interface_is_named_once_in_a_rules_interface_field(site, monkeypatch):
    from dataclasses import replace

    served = model.served_segments(site, "fw")
    first, second_seg = list(served)[:2]
    monkeypatch.setattr(model, "served_segments",
                        lambda *a, **k: {**served, second_seg: served[first]})
    monkeypatch.setattr(model, "flows_between_segments",
                        lambda *a, **k: [replace(_web()[0], interface=None)])
    rules, _ = _rules(site)
    names = rules[0]["fields"]["interface"].split(",")
    assert len(names) == len(set(names))


class FakeWireguard:
    """The WireGuard API as OPNsense answers it (Server.xml, Client.xml, the two Api
    controllers of stable/26.1): setBase upserts the caller's uuid and answers 200 with
    result `failed` for a field that does not validate; an unknown uuid reads as the model's
    defaults, so only an empty name tells it from an item; a peer's pubkey is unique per
    endpoint; an instance lists peers that exist; a list and a relation read back as a map
    of the selected."""

    NAME = re.compile(r"[0-9a-zA-Z._-]{1,64}")

    def __init__(self, hand_made=()):
        self.server, self.client = {}, {}
        for uuid, node in hand_made:
            self.server[uuid] = node

    def get(self, area, uuid):
        node = (self.server if area == "server" else self.client).get(uuid)
        if node is None:
            return {"status": 200, "json": {area: {"enabled": "1", "name": "", "peers": {}}}}
        out = dict(node)
        out["tunneladdress"] = {a: {"value": a, "selected": 1}
                                for a in node["tunneladdress"].split(",")}
        if area == "server":
            out["peers"] = {u: {"value": c["name"], "selected": int(u in node["peers"].split(","))}
                            for u, c in self.client.items()}
        return {"status": 200, "json": {area: out}}

    def set(self, area, uuid, body):
        node = dict(body[area])
        table = self.server if area == "server" else self.client
        bad = {}
        if not self.NAME.fullmatch(node.get("name", "")):
            bad[f"{area}.name"] = "a name of letters, digits, dash and underscore"
        if "/" not in node.get("tunneladdress", "/") or not node.get("tunneladdress"):
            bad[f"{area}.tunneladdress"] = "an address with its mask"
        if area == "server":
            if not node.get("privkey"):
                bad["server.privkey"] = "A private key is required."
            for peer in filter(None, node.get("peers", "").split(",")):
                if peer not in self.client:
                    bad["server.peers"] = "Choose a peer."
        else:
            if not node.get("pubkey"):
                bad["client.pubkey"] = "required"
            if any(c["pubkey"] == node.get("pubkey")
                   and c.get("serveraddress") == node.get("serveraddress")
                   and c.get("serverport") == node.get("serverport")
                   for u, c in table.items() if u != uuid):
                bad["client.pubkey"] = "Public keys should be unique."
        if bad:
            return {"result": "failed", "validations": bad}
        table[uuid] = {**table.get(uuid, {}), **node}
        return {"result": "saved"}

    def search(self, area):
        table = self.server if area == "server" else self.client
        return [dict(node, uuid=uuid) for uuid, node in table.items()]


def _converge_wireguard(api, items):
    """One run of the two areas as the role runs them, peers first; what it wrote."""
    wrote, plans = [], {}
    for area, key in (("wg_client", "client"), ("wg_server", "server")):
        rows = items[area]
        plan = f.opnsense_plan(rows, f.opnsense_current_map(
            rows, [api.get(key, r["uuid"]) for r in rows], key))
        plans[area] = plan
        for entry in plan["to_create"] + plan["to_update"]:
            body = f.opnsense_write_body(entry, key)
            assert api.set(key, entry["uuid"], body["body"]) == {"result": "saved"}
            wrote.append(entry["description"])
    return wrote, plans


def test_the_appliances_wireguard_peers_are_the_models(second):
    refs = {"host/fw/wireguard-wg0": "private+key="}
    items = model.items(second, "fw", "[t]", "", ["wireguard"])
    assert f.opnsense_secret_refs(items) == list(refs)
    wanted = f.opnsense_with_secrets(items, refs)
    api = FakeWireguard()

    def reads():
        return ([api.get("server", i["uuid"]) for i in wanted["wg_server"]],
                [api.get("client", i["uuid"]) for i in wanted["wg_client"]])

    # Nothing stands: the peers and the instance are made, the key from its slot, and an
    # instance that is not yet there is no bounce.
    assert f.opnsense_wireguard_bounces(wanted, *reads()) == []
    wrote, _ = _converge_wireguard(api, wanted)
    assert wrote == ["probe", "wg0"]
    [instance] = api.server.values()
    [peer_uuid] = api.client
    assert (instance["privkey"], instance["peers"], instance["instance"]) == (
        "private+key=", peer_uuid, "0")
    assert api.client[peer_uuid]["pubkey"] == items["wg_client"][0]["fields"]["pubkey"]

    # The next run finds its own work: no write, no instance rewritten.
    wrote, plans = _converge_wireguard(api, wanted)
    assert wrote == [] and not f.opnsense_plan_summary(plans["wg_server"])
    assert f.opnsense_wireguard_bounces(wanted, *reads()) == []

    # A peer's route changes in the model: the instance that stands is named, and a changed
    # key is said as a change, never as a value.
    moved = {**wanted, "wg_client": [
        dict(c, fields=dict(c["fields"], tunneladdress="192.0.2.80/32"))
        for c in wanted["wg_client"]]}
    assert f.opnsense_wireguard_bounces(moved, *reads()) == ["wg0"]
    rekeyed = f.opnsense_with_secrets(items, {"host/fw/wireguard-wg0": "another+key="})
    summary = " ".join(f.opnsense_plan_summary(f.opnsense_plan(
        rekeyed["wg_server"], f.opnsense_current_map(
            rekeyed["wg_server"], reads()[0], "server"))))
    assert "privkey changes" in summary
    assert "private+key" not in summary and "another+key" not in summary

    # A hand-made instance of the same device or name is in the way and is taken over by
    # nobody; the model's own instance is not.
    hand = FakeWireguard(hand_made=[("hand", {"name": "legacy", "instance": "0",
                                              "tunneladdress": "192.0.2.1/24", "peers": ""})])
    found = {"wg_server": hand.search("server"), "wg_client": []}
    assert len(f.opnsense_wireguard_clashes(wanted, found)) == 1
    assert f.opnsense_wireguard_clashes(wanted, {"wg_server": api.search("server")}) == []

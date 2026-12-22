"""The IKEv2 responder on a managed Linux host (fundament.network.ikev2_responder): the same
identities, the same VPN CA and the same revocation as the appliance's. What strongSwan does with
the rendered files, and a Mac against it, is a check by hand (doc/network.md, "The first VPN of a
site"): no test here stands in for the daemon."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jinja2
import pytest
import yaml

from fundament_host import ikev2_crl
from fundament_model.bindings import bind_host_tls, bind_ikev2_responder, bind_wg_fallback_ssh
from fundament_model.errors import ModelError
from fundament_model.leaver import holders
from fundament_model.profile_table import role_list
from fundament_model.vpn import appliances, vpn_identity

ROLE = Path(__file__).resolve().parents[2] / (
    "collections/ansible_collections/fundament/network/roles/ikev2_responder")
PLAYBOOKS = ROLE.parents[2] / "identity" / "playbooks"


def _linux_responder(copy):
    """example-two with the roam pool terminated by a Linux host instead of the appliance: an
    `ipsec` interface of its own holds the gateway row, the host provides the `ike` service, and
    it holds an address on the office, which the pool's files flow reaches."""
    copy.write("hosts/gw.yml", {
        "kind": "machine", "os": "debian-12", "classes": ["managed", "cloud-hub"],
        "default_route": "uplink",
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0b:01"},
                       {"name": "ipsec0", "type": "ipsec"}],
        "names": [{"name": "remote-gw", "at": "uplink", "public": True}]})
    copy.write("attachments/roam.yml", {1: {"owner": "gw", "interface": "ipsec0",
                                            "static": True}})
    copy.write("attachments/uplink.yml", {
        1: {"owner": "fw", "interface": "wan0", "static": True},
        3: {"owner": "gw", "interface": "eth0", "static": True}})
    copy.write("attachments/office.yml", {
        **copy.data("attachments/office.yml"),
        40: {"owner": "gw", "interface": "eth0", "static": True}})
    # A segment no appliance gateways states no egress: what a pool reaches is its flows'.
    copy.replace("segments.yml", "  members: family\n  egress: deny\n  role: vpn\n"
                 "  prefix: 192.0.2.128/27", "  members: family\n  role: vpn\n"
                 "  prefix: 192.0.2.128/27")
    copy.replace("segments.yml", "uplink:\n  role: public", "uplink:\n  egress: deny\n"
                 "  role: public")
    copy.replace("services.yml", "ike:\n  type: ikev2\n  provided_by: {host: fw}",
                 "ike:\n  type: ikev2\n  provided_by: {host: gw}")
    copy.replace("services.yml", "segment: [guest, office, roam]", "segment: [guest, office]")
    copy.replace("hosts/fw.yml", "  - {name: ipsec0, type: ipsec, key: enc0}\n", "")


def _second_pool(copy):
    """A second pool of another group on the same host, which may also reach the internet."""
    copy.append("segments.yml", "ops:\n  members: team\n  role: vpn\n"
                                "  prefix: 198.51.100.192/27\n  gateway: 1\n")
    copy.write("attachments/ops.yml", {1: {"owner": "gw", "interface": "ipsec0",
                                           "static": True}})
    copy.append("policy.yml", "")
    policy = copy.data("policy.yml")
    policy["groups"]["operators"] = {"segments": ["ops"]}
    policy["flows"]["ops-internet"] = {"from": "operators", "to": "internet", "action": "allow"}
    copy.write("policy.yml", policy)


def _render(template: str, **inputs) -> str:
    environment = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    return environment.from_string((ROLE / "templates" / template).read_text()).render(**inputs)


def _parse(text: str) -> dict:
    """swanctl.conf's grammar: `name { key = value ... }` nested, `#` comments."""
    stack: list[dict] = [{}]
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if line.endswith("{"):
            stack.append({})
            stack[-2][line[:-1].strip()] = stack[-1]
        elif line == "}":
            stack.pop()
        elif "=" in line:
            key, _, value = line.partition("=")
            stack[-1][key.strip()] = value.strip()
    assert len(stack) == 1
    return stack[0]


def _inputs(site, host="gw", **stated) -> dict:
    """What the template sees: the defaults, the bound inputs and the role's own variables, the
    proposals among them, written as expressions over the inputs."""
    bound = bind_ikev2_responder(site, host)
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    inputs = {**defaults, **bound, **stated}
    environment = jinja2.Environment(undefined=jinja2.StrictUndefined)
    for name, value in yaml.safe_load((ROLE / "vars/main.yml").read_text()).items():
        inputs[name] = (environment.from_string(value).render(**inputs)
                        if isinstance(value, str) else value)
    return inputs


def _conf(site, host="gw") -> dict:
    return _parse(_render("swanctl.conf.j2", **_inputs(site, host)))


def test_ikev2_on_a_linux_host_admits_only_the_vpn_ca(copy_two):
    """A client is admitted by the VPN CA and the online signer under it; the site CA, which
    signed the server's certificate, is no authority a connection names or the host holds, so
    a certificate the site CA signed for a host opens no pool."""
    _linux_responder(copy_two)
    site = copy_two.load()
    bound = bind_ikev2_responder(site, "gw")
    pems = {a["name"]: a["pem"] for a in bound["ikev2_responder_authorities"]}
    assert pems == {"fundament-vpn-ca": site.site_ca_vpn,
                    "fundament-vpn-signer": site.site_ca_intermediate}
    assert site.site_ca_cert not in pems.values() and site.site_ca_vpn != site.site_ca_cert
    conf = _conf(site)
    [connection] = conf["connections"].values()
    assert connection["remote"]["auth"] == "pubkey"
    assert connection["remote"]["cacerts"] == "fundament-vpn-ca.pem,fundament-vpn-signer.pem"
    # The server's own certificate is the host's, a file apart from the authorities.
    assert connection["local"]["certs"] == "fundament-server.pem"
    assert connection["local"]["certs"] not in connection["remote"]["cacerts"]
    # macOS sends no certificate request: without `always` the server sends no certificate.
    assert connection["send_cert"] == "always"
    # The server's certificate names what a client dials: host_tls carries the host's names.
    assert connection["local"]["id"] == "remote-gw.example.net"
    assert "remote-gw.example.net" in bind_host_tls(site, "gw")["host_tls_names"]
    # Nothing the model leaves out is admitted: a lost VPN CA refuses the run.
    (copy_two.root / "public/site/ca/vpn.pub").unlink()
    refused = bind_ikev2_responder(copy_two.load(), "gw")["ikev2_responder_authorities"]
    assert "public/site/ca/vpn.pub is missing" in refused.why


def test_the_responder_never_offers_the_default_set(copy_two):
    """strongSwan's `default` still admits 3DES and SHA-1 on 6.0.x: no proposal of a connection
    or of its child names it, whatever the site's word and the host's key exchange."""
    _linux_responder(copy_two)
    site = copy_two.load()
    for word, hybrid in (("preferred", False), ("preferred", True), ("required", True)):
        inputs = _inputs(site, ikev2_responder_key_exchange=word, ikev2_responder_hybrid=hybrid)
        [connection] = _parse(_render("swanctl.conf.j2", **inputs))["connections"].values()
        [child] = connection["children"].values()
        for proposals in (connection["proposals"], child["esp_proposals"]):
            assert proposals and "default" not in proposals.split(",")


def test_ikev2_connection_on_a_linux_host_is_selected_by_the_segment_identity(copy_two):
    """One connection per pool, each taking the identity of its own segment alone and offering
    its own pool: a certificate opens the pools of the segments it names and no other."""
    _linux_responder(copy_two)
    _second_pool(copy_two)
    site = copy_two.load()
    conf = _conf(site)
    opens = {}
    for name, connection in conf["connections"].items():
        assert connection["version"] == "2" and connection["unique"] == "replace"
        pool = conf["pools"][connection["pools"]]["addrs"]
        # The host holds the gateway address itself: no client is handed it.
        opens[name] = (connection["remote"]["id"], pool, connection["children"][
            connection["pools"]].get("local_ts", ""))
    assert {name: pool for name, (_, pool, _) in opens.items()} == {
        "ikev2-roam": "192.0.2.130-192.0.2.158", "ikev2-ops": "198.51.100.194-198.51.100.222"}
    assert opens["ikev2-roam"][0] == "*@roam.vpn.example.net"
    assert opens["ikev2-ops"][0] == "*@ops.vpn.example.net"
    # What a tunnel carries is what the policy lets its pool reach: the internet only for ops.
    assert "0.0.0.0/0" in opens["ikev2-ops"][2] and "0.0.0.0/0" not in opens["ikev2-roam"][2]

    def admitted(names):
        suffix = {name: ident[1:] for name, (ident, _, _) in opens.items()}
        return {name.removeprefix("ikev2-") for name, tail in suffix.items()
                if any(n.endswith(tail) for n in names)}

    for login in ("carol", "dave"):
        who = vpn_identity(site, login)
        assert admitted(who.names) == set(who.segments)
        # The person's mail, the one name every certificate has, opens nothing.
        assert admitted([who.mail]) == set()
    assert vpn_identity(site, "carol").segments != vpn_identity(site, "dave").segments
    # Outside the pools nothing crosses the host: the rows end in a drop the template adds, and
    # what is forwarded is what a flow from a pool states.
    nft = _render("forward.nft.j2", ikev2_responder_table="fundament_ikev2",
                  **{k: v for k, v in bind_ikev2_responder(site, "gw").items()})
    assert re.search(r"ip saddr \{ 192\.0\.2\.128/27, 198\.51\.100\.192/27 \} drop", nft)
    assert re.search(r"ip saddr \{ 198\.51\.100\.192/27 \} ip daddr != \{ .* \} accept "
                     r'comment "ops-internet"', nft)
    assert "masquerade" in nft and "198.51.100.192/27" in nft.split("postrouting", 1)[1]


def test_revoked_vpn_certificate_reaches_the_linux_responder(copy_two):
    """The signer's list is delivered to the host at each converge and in the run of `ca revoke`
    (the same task file), and the person's sessions on it end: the model names the host a
    managed responder of the engine strongswan, the binding fetches the signer's list under the
    VPN CA, the offboarding holder carries the engine, and the sessions of the person's
    identities are read from what swanctl lists."""
    _linux_responder(copy_two)
    site = copy_two.load()
    assert {a["host"]: (a["engine"], a["managed"]) for a in appliances(site)} == {
        "gw": ("strongswan", True)}
    crl = bind_ikev2_responder(site, "gw")["ikev2_responder_crl"]
    assert crl == {"url": "https://hv2.admin.example.net/1.0/crl?pem", "root": site.site_ca_vpn,
                   "signer": site.site_ca_intermediate}
    [held] = [h for h in holders(site, "carol") if h.ask == "vpn"]
    assert held.host == "gw" and held.inputs["engine"] == "strongswan"
    assert held.inputs["identities"] == ["carol@roam.vpn.example.net", "carol@example.net"]

    # The converge and the revocation play place the list with one task file.
    main = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    assert any(t.get("ansible.builtin.include_tasks") == "converge_crl.yml" for t in main)
    leaver = yaml.safe_load((PLAYBOOKS / "tasks/leaver/vpn.yml").read_text())
    placed = [t for t in leaver if "when" in t and "block" in t and any(
        b.get("ansible.builtin.include_role", {}).get("name") == "fundament.network."
        "ikev2_responder" and b["ansible.builtin.include_role"]["tasks_from"] == "converge_crl"
        for b in t["block"])]
    assert len(placed) == 1 and "strongswan" in placed[0]["when"]
    ended = [t for t in leaver if t.get("ansible.builtin.command", {}).get("argv", [])[:2]
             == ["swanctl", "--terminate"]]
    assert len(ended) == 1 and "swanctl_sessions" in ended[0]["loop"]
    # The sessions to end are picked by the peer's identity, never by the pool.
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.network.plugins.filter.strongswan import (
        swanctl_sessions,
    )

    listing = (
        "ikev2-roam: #3, ESTABLISHED, IKEv2, 1c2d_i 7a1b_r*\n"
        "  local  'remote-gw.example.net' @ 192.0.2.1[4500]\n"
        "  remote 'carol@roam.vpn.example.net' @ 198.51.100.7[4500] [192.0.2.130]\n"
        "  AES_CBC-256/HMAC_SHA2_256_128/PRF_HMAC_SHA2_256/MODP_2048\n"
        "    roam: #5, reqid 1, INSTALLED, TUNNEL, ESP:AES_CBC-256/HMAC_SHA2_256_128\n"
        "ikev2-ops: #4, ESTABLISHED, IKEv2, 9e8f_i 3d4c_r*\n"
        "  local  'remote-gw.example.net' @ 192.0.2.1[4500]\n"
        "  remote 'Dave@ops.vpn.example.net' @ 198.51.100.8[4500] [198.51.100.194]\n")
    assert swanctl_sessions(listing, ["carol@roam.vpn.example.net", "carol@example.net"]) == [
        {"id": "3", "peer": "carol@roam.vpn.example.net", "connection": "ikev2-roam"}]
    assert [s["id"] for s in swanctl_sessions(listing, ["dave@ops.vpn.example.net"])] == ["4"]
    assert swanctl_sessions("", ["carol@example.net"]) == []
    for unreadable in ("no sessions here\n", "ikev2-roam: #3, ESTABLISHED, IKEv2\n"):
        with pytest.raises(Exception, match="swanctl --list-sas"):
            swanctl_sessions(unreadable, ["carol@example.net"])


def _crl(issuer_name, issuer_key, *, aki_of=None, lapsed=False):
    """A signed revocation list of one revoked serial; `aki_of` is the key whose identifier it
    names as its authority (None: no such extension)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization

    now = datetime.now(UTC)
    builder = (x509.CertificateRevocationListBuilder()
               .issuer_name(issuer_name)
               .last_update(now - timedelta(days=2))
               .next_update(now - timedelta(days=1) if lapsed else now + timedelta(hours=24))
               .add_revoked_certificate(x509.RevokedCertificateBuilder()
                                        .serial_number(7).revocation_date(now).build()))
    if aki_of is not None:
        builder = builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(aki_of.public_key()), False)
    return builder.sign(issuer_key, hashes.SHA256()).public_bytes(
        serialization.Encoding.PEM).decode()


def test_a_crl_the_responder_would_ignore_is_refused_at_the_converge(tmp_path):
    """strongSwan matches a list to its authority by the authority key identifier, verifies it
    with that authority's key and counts a lapsed one as nothing: a list it ignores lets a
    revoked certificate in. The appliance's converge (the filter) and the Linux responder's host
    program (openssl) refuse such a list, with the reason, before it is placed. What the daemon
    does with each list is read in doc/network.md, not run here."""
    from collection_loader import init_collections
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    init_collections()
    from ansible_collections.fundament.network.plugins.filter.strongswan import (
        vpn_crl_refusal,
    )

    def authority(name):
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
        now = datetime.now(UTC)
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                .public_key(key.public_key()).serial_number(1)
                .not_valid_before(now).not_valid_after(now + timedelta(days=30))
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
                .sign(key, hashes.SHA256()))
        return key, cert, cert.public_bytes(serialization.Encoding.PEM).decode()

    key, cert, pem = authority("signer")
    other_key, _, _ = authority("other")
    name = cert.subject

    assert vpn_crl_refusal(_crl(name, key, aki_of=key), pem) == ""
    refused = {
        "no PEM CRL": "<html>502</html>",
        "no authority key identifier": _crl(name, key),
        "another authority key identifier": _crl(name, key, aki_of=other_key),
        "not signed by the online signer's key": _crl(name, other_key, aki_of=key),
        "lapsed on": _crl(name, key, aki_of=key, lapsed=True),
    }
    for reason, content in refused.items():
        assert reason in vpn_crl_refusal(content, pem), reason
    # Without the signer's certificate a list cannot be checked, so it is not placed either.
    assert "cannot be checked" in vpn_crl_refusal(_crl(name, key, aki_of=key), "")

    # The Linux responder's program gives the same answers with openssl.
    (tmp_path / "signer.pem").write_text(pem)
    host = ikev2_crl.Responder({"openssl": "openssl", "timeout": 30,
                                "signer": str(tmp_path / "signer.pem")})
    listed = tmp_path / "list.pem"
    for reason, content in {"": _crl(name, key, aki_of=key), **refused}.items():
        listed.write_text(content)
        answer = host.refusal(str(listed))
        assert reason in answer and bool(reason) == bool(answer), reason

    # The appliance refuses before it places: the assert comes ahead of the task that writes.
    tasks = yaml.safe_load(
        (ROLE.parent / "opnsense_converge/tasks/converge_crl.yml").read_text())
    names = [t["name"] for t in tasks]
    [refusal] = [t for t in tasks if t["name"] == "Refuse a CRL the daemon would ignore"]
    assert "vpn_crl_refusal" in refusal["vars"]["_refusal"]
    placing = names.index("Import the CRL onto the signer's authority")
    assert names.index(refusal["name"]) < placing


def _cloud_responder(copy):
    """The Linux responder as a cloud VM, the case the record was written for: the provider's
    address is no attachment of the site, the host holds the gateway row of the pool on its
    `ipsec` interface only, and its public name is a dynamic record of the site's zone."""
    _linux_responder(copy)
    copy.write("hosts/gw.yml", {
        "kind": "cloud_vm", "os": "debian-12", "classes": ["managed", "cloud-hub"],
        "interfaces": [{"name": "eth0", "type": "ethernet"},
                       {"name": "ipsec0", "type": "ipsec"}],
        "names": [{"name": "vpn", "public": True}],
        "placement": {"provider": "nimbus", "account": "lookup", "instance_type": "small-2",
                      "location": "eu-1", "image": {"template": "debian"},
                      "os_volume": {"size": 20}}})
    copy.write("cloud.yml", {"templates": [{"provider": "nimbus", "families": ["debian"],
                                            "name": "_nb_ debian 12", "version": "12",
                                            "region": "eu-1"}]})
    copy.write("attachments/uplink.yml", {1: {"owner": "fw", "interface": "wan0",
                                              "static": True}})
    # The provider's address is no segment of the site: the service names none.
    copy.replace("services.yml", "provided_by: {host: gw}\n  segments: [uplink]",
                 "provided_by: {host: gw}\n  segments: []")
    copy.replace("site.yml", "providers:\n", "providers:\n  dns-host: {type: public-dns, "
                 "zone: example.net, driver: rfc2136}\n")


def test_a_cloud_vm_can_be_the_ikev2_responder_under_its_public_name(copy_two):
    """Every reader of the server's name agrees for a cloud VM, whose name the resolver never
    holds: the IKE identity, the server certificate's names, the bundle's server and the record
    the DNS play writes; and a name no record answers is refused at the load."""
    from fundament_model import public_dns_inputs
    from fundament_model.vpn import bundle_member

    _cloud_responder(copy_two)
    site = copy_two.load()
    name = "vpn.example.net"
    assert bind_ikev2_responder(site, "gw")["ikev2_responder_server_id"] == name
    assert _conf(site)["connections"]["ikev2-roam"]["local"]["id"] == name
    assert name in bind_host_tls(site, "gw")["host_tls_names"]
    assert bundle_member(site)["server"] == name
    assert public_dns_inputs(site, "gw")["names"] == [name]
    # The door of the way in is the product's for the gateway host, with no class of the site's.
    assert "fundament.network.wg_fallback_ssh" in [r.role for r in role_list(site, "gw")]
    assert bind_wg_fallback_ssh(site, "gw")["wg_fallback_ssh_unit"] == "strongswan"

    copy_two.replace("site.yml", "zone: example.net", "zone: example.org")
    with pytest.raises(ModelError, match="no record public DNS answers"):
        copy_two.load()


def _converge_tasks(site, host):
    """The host's tasks as a converge runs them: the product's roles in order, each role's main
    task file."""
    out = []
    for entry in role_list(site, host):
        namespace, collection, role = entry.role.split(".")
        if namespace != "fundament":
            continue
        tasks = ROLE.parents[2] / collection / "roles" / role / "tasks" / "main.yml"
        out += [(entry, task) for task in yaml.safe_load(tasks.read_text())]
    return out


def _first(tasks, wanted):
    return next(i for i, (_, task) in enumerate(tasks) if wanted(task))


def _door_tick(task):
    unit = task.get("ansible.builtin.systemd", {})
    return unit.get("name") == "wg-fallback-ssh.service" and unit.get("state") == "started"


def _default_drop(task):
    """The commit that sets the hub's policies with its chains, the accept for ssh among them."""
    return task.get("ansible.builtin.command", {}).get("argv") == [
        "iptables-restore", "-w", "--noflush"]


def _ufw_enable(task):
    return task.get("ansible.builtin.command", {}).get("argv") == ["ufw", "--force", "enable"]


def test_a_gateway_converge_that_fails_can_be_run_again_from_the_controller(copy_two):
    """The fallback door's first tick is taken, and waited for, before the task that shuts public
    SSH: the hub firewall's default-drop on a gateway, ufw's enable on a host behind one. A
    converge that fails anywhere after it finds the door."""
    _cloud_responder(copy_two)
    copy_two.replace("hosts/desk1.yml", "classes: [family-desk]",
                     "classes: [family-desk, wireguard-fallback]")
    site = copy_two.load()
    for host, shuts in (("gw", _default_drop), ("desk1", _ufw_enable)):
        tasks = _converge_tasks(site, host)
        assert _first(tasks, _door_tick) < _first(tasks, shuts), host
    gateway = {entry.role: entry.phase for entry in role_list(site, "gw")}
    assert gateway["fundament.network.wg_fallback_ssh"] == "access"
    assert gateway["fundament.cloud.cloud_hub_firewall"] == "access"


def _flow_of_both_pools(copy, **flows):
    """A group of the two pools, and the given flows of it (name: target)."""
    _linux_responder(copy)
    _second_pool(copy)
    policy = copy.data("policy.yml")
    policy["groups"]["both-pools"] = {"segments": ["roam", "ops"]}
    for name, to in flows.items():
        policy["flows"][name] = {"from": "both-pools", "to": to, "action": "allow"}
    copy.write("policy.yml", policy)
    return copy.load()


def test_a_flow_from_a_group_of_pools_reaches_each_pool_with_its_own_part(copy_two):
    """A flow whose sources are several pools counts for each of them: both tunnels carry its
    destinations, the forward table admits both prefixes to them, and a pool that is not among
    the flow's sources gains nothing."""
    site = _flow_of_both_pools(copy_two, **{"both-nfs": {"service": "nfsfiles"}})
    selectors = {c["name"]: c["local_ts"]
                 for c in bind_ikev2_responder(site, "gw")["ikev2_responder_connections"]}
    [row] = [r for r in bind_ikev2_responder(site, "gw")["ikev2_responder_forward"]
             if r["flow"] == "both-nfs"]
    assert row["destinations"]
    assert set(row["sources"]) == {"192.0.2.128/27", "198.51.100.192/27"}
    for pool in ("roam", "ops"):
        assert set(row["destinations"]) <= set(selectors[pool])


def test_a_flow_toward_a_name_never_opens_every_destination_on_the_responder(copy_two):
    """A host name is the appliance's to resolve: on the responder host a flow toward one is no
    forward row and no selector, never an accept or a selector of every address."""
    site = _flow_of_both_pools(copy_two, **{"both-name": {"fqdn": "updates.example.org"}})
    bound = bind_ikev2_responder(site, "gw")
    assert not [r for r in bound["ikev2_responder_forward"] if r["flow"] == "both-name"]
    # The pools' other flows are untouched: ops reaches the internet by its own flow alone.
    selectors = {c["name"]: c["local_ts"] for c in bound["ikev2_responder_connections"]}
    assert "0.0.0.0/0" in selectors["ops"] and "0.0.0.0/0" not in selectors["roam"]
    nft = _render("forward.nft.j2", ikev2_responder_table="fundament_ikev2", **bound)
    assert "both-name" not in nft


def test_a_pool_member_is_handed_the_sites_private_domains_beside_its_resolver(copy_two):
    """A pool whose clients are handed a resolver gets the domains that resolver answers, as
    pool attribute 25 (INTERNAL_DNS_DOMAIN, RFC 8598) beside `dns`; a pool with no resolver gets
    neither, and no domain is empty or the base domain itself."""
    _linux_responder(copy_two)
    _second_pool(copy_two)
    site = copy_two.load()
    connections = {c["name"]: c for c in bind_ikev2_responder(
        site, "gw")["ikev2_responder_connections"]}
    domains = ["admin.example.net", "devices.example.net", "files.example.net",
               "guest.example.net", "gw.example.net", "jump.example.net", "nodes.example.net",
               "office.example.net", "remote-gw.example.net", "store.example.net",
               "vpn.example.net"]
    assert connections["roam"]["domains"] == domains
    assert connections["ops"]["dns"] == [] and connections["ops"]["domains"] == []
    pools = _conf(site)["pools"]
    assert pools["roam"]["25"] == ", ".join(domains)
    assert "25" not in pools["ops"] and "dns" not in pools["ops"]

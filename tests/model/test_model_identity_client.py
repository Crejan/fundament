"""The identity client in the model: the predicates,
the join slot, the realm CA's file, the queries and the four bindings, against both
fixtures; the second proves a directory is optional for every class."""

from __future__ import annotations

import base64
from dataclasses import replace
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.serialization import Encoding

from fundament_model import (
    ModelError,
    host_slots,
    inventory,
    params_for,
    pubkey_only,
    realm,
    realm_member,
    role_list,
    run_slots,
)
from fundament_model import bindings as bindings_module
from fundament_model.bindings import Refusal
from fundament_model.loader import layout_reads
from fundament_model.profile_table import PREDICATES, input_refusals, realm_ca_consumer
from fundament_model.query import fqdn, shares_for_class
from fundament_model.query import names as query_names
from fundament_model.secret_slots import derive

IDENTITY_ROLES = ("fundament.linux.identity_client", "fundament.linux.login_gate",
                  "fundament.linux.ticket_sync")
CA = "public/realm-ca.pem"
ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/linux/roles/identity_client")


def roles(site, host):
    return [e.role for e in role_list(site, host)]


def bound(site, host, role):
    return {k.rpartition(".")[2]: p.value for k, p in params_for(site, host).items()
            if k.startswith(f"fundament.linux.{role}.")}


# -- predicates and rows ---------------------------------------------------------------

def test_realm_members_run_the_three_rows_in_order(site):
    members = [h for h in sorted(site.hosts) if realm_member(site, h)]
    assert members == ["desk1", "jump", "store"]
    order = roles(site, "jump")
    assert order.index("fundament.linux.admin_keys") < order.index(IDENTITY_ROLES[0]) \
        < order.index(IDENTITY_ROLES[1]) < order.index(IDENTITY_ROLES[2])
    assert order.index("fundament.linux.host_kit") < order.index(IDENTITY_ROLES[1])
    assert not set(IDENTITY_ROLES) & set(roles(site, "hv1"))
    assert "realm_ca_consumer" in PREDICATES and PREDICATES["realm_member"].holds is realm_member


def test_a_local_site_converges_no_identity_row_on_any_class(second):
    """The second site's bastion, file server and desk imply directory-client and load."""
    have = {c for h in second.hosts for c in second.hosts[h].classes}
    assert {"bastion", "file-server"} <= have
    for host in second.hosts:
        assert not realm_member(second, host)
        assert not realm_ca_consumer(second, host)
        assert not set(IDENTITY_ROLES) & set(roles(second, host)), host
        assert "fundament.linux.ca_trust" not in roles(second, host)
        assert not any(".identity_client." in k or ".login_gate." in k or ".ticket_sync." in k
                       or ".ca_trust." in k for k in params_for(second, host))


def test_a_realm_ca_consumer_is_a_provider_outside_the_realm(copy):
    copy.replace("services.yml", "login:\n  type: idp\n  provided_by: {host: store}",
                 "login:\n  type: idp\n  provided_by: {host: hv1}")
    site = copy.load()
    assert realm_ca_consumer(site, "hv1") and not realm_ca_consumer(site, "store")
    assert "fundament.linux.ca_trust" in roles(site, "hv1")
    got = bound(site, "hv1", "ca_trust")
    assert got["ca_trust_restart_units"] == ["fundament-idp.service"]
    assert got["ca_trust_certificates"] == list(site.realm_ca)


# -- the join slot ---------------------------------------------------------------------

def test_the_join_slot_derives_for_realm_members_only(site, second):
    refs = {d.ref for d in derive(site)[0]}
    joins = sorted(r for r in refs if r.endswith("/join-password"))
    assert joins == [f"host/{h}/join-password" for h in ("desk1", "jump", "store")]
    assert not any(r.endswith("/join-password") for r in (d.ref for d in derive(second)[0]))
    assert not any(r.endswith("/join-password") for r in run_slots(second, list(second.hosts)))


def test_the_join_slot_is_the_ref_of_the_hosts_own_slot(site):
    slot = bound(site, "desk1", "identity_client")["identity_client_join_slot"]
    assert slot == "host/desk1/join-password" and slot in host_slots(site, "desk1")


# -- bindings --------------------------------------------------------------------------

def test_the_client_binding_on_both_kinds_of_member(site):
    desk = bound(site, "desk1", "identity_client")
    assert desk["identity_client_realm"] == "EXAMPLE.ORG"
    assert desk["identity_client_domain"] == "realm.example.org"
    assert desk["identity_client_fqdn"] == "desk1.office.example.org"
    assert desk["identity_client_servers"] == ["dir1.office.example.org"]
    assert desk["identity_client_canonical_domains"][-1] == "example.org"
    assert desk["identity_client_mkhomedir"] is False  # /home is the homes share
    assert desk["identity_client_ifp_uids"] == ["root"]
    jump = bound(site, "jump", "identity_client")
    assert jump["identity_client_mkhomedir"] is True
    assert jump["identity_client_ifp_uids"] == ["root", "wiki"]  # the site type's reader


def test_the_role_takes_what_is_bound_for_a_realm_off_the_base_domain(site):
    """The role's own input guard, over the values of every member of a site whose realm
    domain is not its base domain."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    loader = DataLoader()
    role = ROLE / "tasks" / "main.yml"
    guard = loader.load_from_file(str(role), trusted_as_template=True)[0]
    assert site.info.base_domain != realm(site).domain
    for host in (h for h in sorted(site.hosts) if realm_member(site, h)):
        variables = {}
        for name in ("defaults", "vars"):
            variables |= loader.load_from_file(str(ROLE / name / "main.yml"),
                                               trusted_as_template=True)
        variables |= bound(site, host, "identity_client")
        templar = Templar(loader=loader, variables=variables)
        for condition in guard["ansible.builtin.assert"]["that"]:
            assert templar.evaluate_conditional(condition), (host, condition)


def test_the_exemption_is_root_then_command_accounts_then_unattended_accounts(site):
    assert pubkey_only(site, "jump") == ("root", "diag-agent", "inventory-pull", "wiki-mirror",
                                         "svc-desktops")
    assert pubkey_only(site, "desk1") == ("root", "diag-agent", "inventory-pull", "svc-desktops")
    assert bound(site, "jump", "login_gate")["login_gate_pubkey_only"] == \
        list(pubkey_only(site, "jump"))


def test_the_sync_binding(site):
    desk = bound(site, "desk1", "ticket_sync")
    assert desk["ticket_sync_min_uid"] == 1000  # id_range.first
    assert desk["ticket_sync_share"] is True  # /home is a krb5p share
    assert bound(site, "jump", "ticket_sync")["ticket_sync_share"] is False
    assert desk["ticket_sync_kit_prefix"] == desk["ticket_sync_kit_prefix"].rstrip("/")


# -- refusals and the pre-flight -------------------------------------------------------

def _preflight(site, hosts):
    from fundament_cli.converge import preflight

    run = {"site_dir": "s", "checkout": "s", "targets": hosts, "hub_only": [],
           "tiers": {"client": hosts}, "slots": list(run_slots(site, hosts))}
    return preflight.check(site, inventory(site), hosts, run, site_dirs={"s"},
                           host_tiers=dict.fromkeys(hosts, "client"), snapshot=None,
                           checkouts=[]).refusals


def test_a_missing_ca_file_loads_and_refuses_every_member(copy):
    (copy.root / CA).unlink()
    site = copy.load()
    assert site.realm_ca is None
    for host in ("desk1", "jump", "store"):
        found = input_refusals(site, host)
        assert "public/realm-ca.pem is missing" in found[
            "fundament.linux.identity_client.identity_client_ca"]
    assert any("public/realm-ca.pem is missing" in f for f in site.findings)
    assert any("desk1" in r and "public/realm-ca.pem is missing" in r
               for r in _preflight(site, ["desk1"]))


def test_a_member_without_an_fqdn_is_refused(site, monkeypatch):
    real = bindings_module.realm_name
    monkeypatch.setattr(bindings_module, "realm_name",
                        lambda s, h: None if h == "jump" else real(s, h))
    site = replace(site)  # a fresh cache: the patched binding, not the memoised values
    found = input_refusals(site, "jump")
    assert "has no realm name" in found[
        "fundament.linux.identity_client.identity_client_fqdn"]
    assert isinstance(bindings_module.bind_identity_client(site, "jump")[
        "identity_client_canonical_domains"], Refusal)
    assert any("jump" in r and "realm name" in r for r in _preflight(site, ["jump"]))


def test_a_member_without_a_zoned_attachment_has_the_realm_domain_as_its_one_canonical_domain(
        site, monkeypatch):
    """A backend-only member is joined by its realm name; its canonical domains are
    a list of one, the realm's domain, never the name itself (the role takes a list)."""
    import fundament_model.query as query_module

    real = bindings_module.fqdn_attachment
    monkeypatch.setattr(bindings_module, "fqdn_attachment",
                        lambda s, h: None if h == "jump" else real(s, h))
    reach = query_module.realm_attachment
    monkeypatch.setattr(query_module, "realm_attachment",
                        lambda s, h, a=None: None if h == "jump" else reach(s, h, a))
    found = bindings_module.bind_identity_client(site, "jump")
    assert found["identity_client_fqdn"] == "jump.realm.example.org"
    assert found["identity_client_canonical_domains"] == ["realm.example.org"]
    assert found["identity_client_canonical_domains"][-1] == found["identity_client_domain"]


# -- the realm CA's file ---------------------------------------------------------------

def _pem(der: bytes) -> str:
    body = base64.b64encode(der).decode()
    lines = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN CERTIFICATE-----\n{lines}\n-----END CERTIFICATE-----\n"


def test_the_ca_file_loads_as_one_base64_string_per_certificate(site, sites_dir):
    from cryptography import x509

    [cert] = x509.load_pem_x509_certificates((sites_dir / "example" / CA).read_bytes())
    assert site.realm_ca == (base64.b64encode(cert.public_bytes(Encoding.DER)).decode(),)
    assert all("\n" not in c for c in site.realm_ca)
    assert layout_reads(CA) and not layout_reads("public/other.pem")


@pytest.mark.parametrize("mutate, problem", [
    (lambda t: "comment\n" + t, "not certificate blocks alone"),
    (lambda t: t + "trailing text\n", "not certificate blocks alone"),
    (lambda t: t.replace("MIIB", "MII*", 1), "not certificate blocks alone"),
    (lambda t: t.replace("MIIB", "MI=B", 1), "a block is no certificate"),
    (lambda t: t + t, "block 2 repeats block 1"),
    (lambda t: _pem(b"\x30\x03\x02\x01\x00"), "a block is no certificate"),
])
def test_a_ca_file_that_is_not_certificates_alone_is_refused(copy, mutate, problem):
    path = copy.root / CA
    path.write_text(mutate(path.read_text()))
    with pytest.raises(ModelError, match=problem):
        copy.load()




# A member's name in the realm ------------------------------------------

def test_a_members_realm_name_is_its_name_where_the_realm_reaches_it(site):
    """A plain row's base-domain name, else the zone's; base and the client read the one."""
    client = bindings_module.bind_identity_client(site, "jump")
    assert client["identity_client_fqdn"] == "jump.example.org"  # plain on office
    assert client["identity_client_domain"] == "realm.example.org"
    assert client["identity_client_servers"] == ["dir1.office.example.org"]
    assert bindings_module.bind_base(site, "jump")["base_fqdn"] == "jump.example.org"
    assert bindings_module.bind_base(site, "jump")["base_realm"] == "EXAMPLE.ORG"
    assert bindings_module.bind_base(site, "desk1")["base_fqdn"] == "desk1.office.example.org"
    names = {n.fqdn for n in query_names(site, "jump")}
    assert {"jump.example.org", fqdn(site, "jump")} <= names


def test_a_host_states_its_realm_name_and_its_reenrolment(copy):
    copy.replace("hosts/desk1.yml", "kind: machine\n",
                 "kind: machine\nrealm: {name: desk1.realm.example.org, reenrol: true}\n")
    site = copy.load()
    client = bindings_module.bind_identity_client(site, "desk1")
    assert client["identity_client_fqdn"] == "desk1.realm.example.org"
    assert client["identity_client_reenrol"] is True
    assert bindings_module.bind_base(site, "desk1")["base_reenrol"] is True
    assert "desk1.realm.example.org" in {n.fqdn for n in query_names(site, "desk1")}


@pytest.mark.parametrize("host, line, problem", [
    ("hv1", "realm: {reenrol: true}", "host hv1: realm is a realm member's"),
    ("desk1", "realm: {name: jump.example.org}", "realm name jump.example.org is "),
    ("desk1", "realm: {name: desk1}", "is the host's whole name in the realm"),
])
def test_a_realm_name_off_a_member_or_twice_is_refused(copy, host, line, problem):
    copy.replace(f"hosts/{host}.yml", "kind: ", f"{line}\nkind: ")
    with pytest.raises(ModelError, match=problem):
        copy.load()


def test_a_kerberos_share_mounts_the_servers_realm_name(site):
    homes = next(m for m in shares_for_class(site, "workstation") if m.share == "homes")
    provider = site.services[site.storage.shares["homes"].service].provider_host
    assert homes.server == f"{provider}.example.org"
    assert bindings_module.bind_nfs_server(site, provider)[
        "nfs_server_fqdn"] == homes.server


def test_a_realm_domain_without_a_directory_is_refused(second_copy):
    second_copy.append("identity.yml", "realm:\n  ticket: {max_life: 18h, max_renew: 7d}\n"
                       "  domain: realm.example.net\n")
    with pytest.raises(ModelError, match="domain names the directory's members"):
        second_copy.load()


# -- the directory's host entries ------------------------------------------------------

def test_the_directory_holds_exactly_each_members_slot_key(copy):
    from fundament_model.bindings import bind_freeipa_server, bind_ssh_host_key

    def half(host, line):
        path = copy.root / "public" / "host" / host / "ssh-host-key.pub"
        path.parent.mkdir(parents=True)
        path.write_text(line + "\n")

    half("dir1", "ssh-ed25519 AAAAdirectory root@dir1")
    half("desk1", "ssh-ed25519 AAAAdesk")
    half("jump", "ssh-rsa AAAAjump")  # ssh_host_key installs no RSA key
    half("hv1", "ssh-ed25519 AAAAnode")  # no realm member
    site = copy.load()
    got = bind_freeipa_server(site, "dir1")
    # Members and the server itself, each the key `ssh_host_key` installs there, no comment.
    assert got["freeipa_server_host_keys"] == {
        got["freeipa_server_hostname"]: "ssh-ed25519 AAAAdirectory",
        fqdn(site, "desk1"): bind_ssh_host_key(site, "desk1")["ssh_host_key_public"]}

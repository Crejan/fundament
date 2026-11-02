"""The identity client in the model (design note identity-client 1 and 2): the predicates,
the join slot, the realm CA's file, the queries and the four bindings, against both
fixtures; the second proves a directory is optional for every class."""

from __future__ import annotations

import base64
import datetime
import os
from dataclasses import replace

import pytest
from cryptography.hazmat.primitives.serialization import Encoding

from fundament_model import (
    ModelError,
    home_mounts,
    host_slots,
    infopipe_readers,
    inventory,
    params_for,
    pubkey_only,
    realm,
    realm_member,
    role_list,
    run_slots,
)
from fundament_model import bindings as bindings_module
from fundament_model.bindings import Refusal, _seconds
from fundament_model.loader import layout_reads
from fundament_model.profile_table import PREDICATES, binding_refusals, realm_ca_consumer
from fundament_model.secret_slots import derive

IDENTITY_ROLES = ("fundament.linux.identity_client", "fundament.linux.login_gate",
                  "fundament.linux.ticket_sync")
DIRECTORY_CLASSES = ("workstation", "bastion", "file-server")
CA = "public/realm-ca.pem"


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
    assert "realm_ca_consumer" in PREDICATES and PREDICATES["realm_member"] is realm_member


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


def test_the_second_sites_base_and_admin_keys_rows_are_unchanged(second):
    for host in second.hosts:
        if second.hosts[host].parked or "fundament.linux.base" not in roles(second, host):
            continue
        product = [r for r in roles(second, host) if r.startswith("fundament.linux.")]
        assert product[:3] == ["fundament.linux.base", "fundament.linux.host_kit",
                               "fundament.linux.admin_keys"]


def test_a_realm_ca_consumer_is_a_provider_outside_the_realm(copy):
    copy.replace("services.yml", "login:\n  type: idp\n  provided_by: {host: store}",
                 "login:\n  type: idp\n  provided_by: {host: hv1}")
    site = copy.load()
    assert realm_ca_consumer(site, "hv1") and not realm_ca_consumer(site, "store")
    assert "fundament.linux.ca_trust" in roles(site, "hv1")
    got = bound(site, "hv1", "ca_trust")
    assert got["ca_trust_restart_units"] == ["fundament-idp.service"]
    assert got["ca_trust_certificates"] == list(site.realm_ca)


def test_a_realm_member_providing_the_idp_takes_the_trust_from_the_installer(site):
    assert realm_member(site, "store") and not realm_ca_consumer(site, "store")


# -- the join slot ---------------------------------------------------------------------

def test_the_join_slot_derives_for_realm_members_only(site, second):
    refs = {d.ref for d in derive(site)[0]}
    joins = sorted(r for r in refs if r.endswith("/join-password"))
    assert joins == [f"host/{h}/join-password" for h in ("desk1", "jump", "store")]
    assert not any(r.endswith("/join-password") for r in (d.ref for d in derive(second)[0]))
    assert not any(r.endswith("/join-password") for r in run_slots(second, list(second.hosts)))


def test_host_slots_admit_the_join_slot_for_its_host_alone(site):
    assert "host/desk1/join-password" in host_slots(site, "desk1")
    for other in ("jump", "hv1", "store"):
        assert "host/desk1/join-password" not in host_slots(site, other)
    assert "host/desk1/join-password" in run_slots(site, ["desk1"])
    assert "host/desk1/join-password" not in run_slots(site, ["jump"])


def test_the_join_slot_is_the_ref_of_the_hosts_own_slot(site):
    slot = bound(site, "desk1", "identity_client")["identity_client_join_slot"]
    assert slot == "host/desk1/join-password" and slot in host_slots(site, "desk1")


def test_no_client_reads_the_directory_admin_slot(site):
    for host in ("desk1", "jump", "store"):
        assert "service/directory/admin-password" not in host_slots(site, host)


# -- bindings --------------------------------------------------------------------------

def test_the_client_binding_on_both_kinds_of_member(site):
    desk = bound(site, "desk1", "identity_client")
    assert desk["identity_client_realm"] == "EXAMPLE.ORG"
    assert desk["identity_client_domain"] == "example.org"
    assert desk["identity_client_fqdn"] == "desk1.office.example.org"
    assert desk["identity_client_servers"] == ["dir1.office.example.org"]
    assert desk["identity_client_canonical_domains"][-1] == "example.org"
    assert desk["identity_client_mkhomedir"] is False  # /home is the homes share
    assert desk["identity_client_ifp_uids"] == ["root"]
    jump = bound(site, "jump", "identity_client")
    assert jump["identity_client_mkhomedir"] is True
    assert jump["identity_client_ifp_uids"] == ["root", "wiki"]  # the site type's reader


def test_the_renew_window_is_one_number_in_three_places(site):
    max_renew = _seconds(realm(site).max_renew, "x")
    assert max_renew == 7 * 86400
    for host in ("desk1", "jump"):
        assert bound(site, host, "identity_client")["identity_client_renew_lifetime"] == max_renew
        assert bound(site, host, "login_gate")["login_gate_renewable_lifetime"] == max_renew


def test_the_gates_age_is_reauth_after_or_the_ticket_life(site, copy):
    assert bound(site, "desk1", "login_gate")["login_gate_max_authtime_age"] == 18 * 3600
    copy.replace("identity.yml", "  ticket: {max_life: 18h, max_renew: 7d}",
                 "  ticket: {max_life: 18h, max_renew: 7d}\n  reauth_after: 12h")
    assert bound(copy.load(), "desk1", "login_gate")["login_gate_max_authtime_age"] == 12 * 3600


def test_the_exemption_is_root_then_command_accounts_then_unattended_accounts(site):
    assert pubkey_only(site, "jump") == ("root", "diag-agent", "wiki-mirror", "svc-desktops")
    assert pubkey_only(site, "desk1") == ("root", "diag-agent", "svc-desktops")
    assert bound(site, "jump", "login_gate")["login_gate_pubkey_only"] == \
        list(pubkey_only(site, "jump"))


def test_the_sync_binding(site):
    desk = bound(site, "desk1", "ticket_sync")
    assert desk["ticket_sync_min_uid"] == 1000  # id_range.first
    assert desk["ticket_sync_share"] is True  # /home is a krb5p share
    assert bound(site, "jump", "ticket_sync")["ticket_sync_share"] is False
    assert desk["ticket_sync_kit_prefix"] == desk["ticket_sync_kit_prefix"].rstrip("/")


def test_home_mounts_is_the_one_test_both_bindings_share(site):
    assert [m.path for m in home_mounts(site, "desk1")] == ["/home"]
    assert home_mounts(site, "jump") == []
    assert bound(site, "desk1", "admin_keys")["admin_keys_home_fallback"] is False
    assert bound(site, "jump", "admin_keys")["admin_keys_home_fallback"] is True


def test_infopipe_readers_come_from_the_types_a_host_provides(site):
    assert infopipe_readers(site, "jump") == ("wiki",)
    assert infopipe_readers(site, "desk1") == ()


@pytest.mark.parametrize("value, seconds", [("30s", 30), ("18h", 64800), ("7d", 604800),
                                            ("2w", 1209600)])
def test_seconds(value, seconds):
    assert _seconds(value, "x") == seconds


@pytest.mark.parametrize("value", ["0d", "7", "7 d", "", None, "7D"])
def test_seconds_refuses_what_is_no_positive_duration(value):
    with pytest.raises(ModelError):
        _seconds(value, "x")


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
        found = binding_refusals(site, host)
        assert "public/realm-ca.pem is missing" in found[
            "fundament.linux.identity_client.identity_client_ca"]
    assert any("public/realm-ca.pem is missing" in f for f in site.findings)
    assert any("desk1" in r and "public/realm-ca.pem is missing" in r
               for r in _preflight(site, ["desk1"]))


def test_a_member_without_an_fqdn_is_refused(site, monkeypatch):
    real = bindings_module.fqdn
    monkeypatch.setattr(bindings_module, "fqdn",
                        lambda s, h: None if h == "jump" else real(s, h))
    found = binding_refusals(site, "jump")
    assert "no attachment on a zoned segment" in found[
        "fundament.linux.identity_client.identity_client_fqdn"]
    assert isinstance(bindings_module.bind_identity_client(site, "jump")[
        "identity_client_canonical_domains"], Refusal)
    assert any("jump" in r and "FQDN" in r for r in _preflight(site, ["jump"]))


def test_a_server_without_an_fqdn_is_refused(site, monkeypatch):
    real = bindings_module.fqdn
    monkeypatch.setattr(bindings_module, "fqdn",
                        lambda s, h: None if h == "dir1" else real(s, h))
    found = binding_refusals(site, "desk1")
    assert "directory server dir1" in found[
        "fundament.linux.identity_client.identity_client_servers"]
    assert any("desk1" in r and "dir1" in r for r in _preflight(site, ["desk1"]))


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


def _self_signed() -> bytes:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.oid.NameOID.COMMON_NAME, "second")])
    now = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1).not_valid_before(now)
            .not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    return cert.public_bytes(Encoding.DER)


def test_two_certificates_load_in_file_order(copy):
    first = (copy.root / CA).read_text()
    second = _self_signed()
    (copy.root / CA).write_text(first + "\n" + _pem(second))
    realm_ca = copy.load().realm_ca
    assert len(realm_ca) == 2 and realm_ca[1] == base64.b64encode(second).decode()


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


def test_a_linked_ca_file_is_refused(copy, tmp_path):
    target = tmp_path / "elsewhere.pem"
    (copy.root / CA).rename(target)
    os.symlink(target, copy.root / CA)
    with pytest.raises(ModelError, match="link"):
        copy.load()


def test_a_missing_ca_file_on_a_local_site_is_nothing(second):
    assert second.realm_ca is None
    assert not any("realm-ca" in f for f in second.findings)


def test_the_realm_values_have_one_home(site):
    info = realm(site)
    assert (info.name, info.domain, info.id_range[0]) == ("EXAMPLE.ORG", "example.org", 1000)
    stripped = replace(site, realm_ca=None)
    assert isinstance(bindings_module.bind_ca_trust(stripped, "store")["ca_trust_certificates"],
                      Refusal)


def test_the_probe_addresses_are_the_hosts_own(site):
    """Review finding 7: the sources sshd's effective configuration is checked from."""
    from fundament_model.resolve import host_addresses, site_addresses

    own = host_addresses(site_addresses(site), "desk1")
    expected = list(dict.fromkeys(a for rec in own for a in (rec.address, rec.address6) if a))
    for role in ("identity_client", "login_gate"):
        assert bound(site, "desk1", role)[f"{role}_addresses"] == expected
    assert expected and all(":" in a or a.count(".") == 3 for a in expected)

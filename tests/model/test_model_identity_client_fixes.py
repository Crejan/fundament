"""Decision 58 in the model: sharing binds only over krb5i or krb5p (ruling 2), the client
takes its join slot as a ref, never a lookup (ruling 9),
a type's realm_ca restart is one of its units (ruling 11), a parked host is no realm member
and derives no join slot (ruling 13)."""

from __future__ import annotations

import pytest

from fundament_model import (
    ModelError,
    host_slots,
    inventory,
    params_for,
    pubkey_only,
    realm_member,
)
from fundament_model.bindings import Lookup
from fundament_model.secret_slots import derive


def _bound(site, host, role):
    return {k.rpartition(".")[2]: p.value for k, p in params_for(site, host).items()
            if k.startswith(f"fundament.linux.{role}.")}


@pytest.mark.parametrize("sec, share", [("krb5p", True), ("krb5i", True), ("krb5", False)])
def test_the_shared_copy_binds_only_over_an_integrity_protected_home(copy, sec, share):
    copy.replace("storage.yml", "    sec: krb5p\n", f"    sec: {sec}\n")
    assert _bound(copy.load(), "desk1", "ticket_sync")["ticket_sync_share"] is share


def test_the_client_takes_no_key_only_list_root_alone_is_fixed(site):
    """The review of the fixes, finding 3: unattended directory accounts keep SSSD's
    keys, so the client binds no list of them; login_gate's exemption is unchanged."""
    for host in ("desk1", "jump", "store"):
        assert "identity_client_pubkey_only" not in _bound(site, host, "identity_client")
        assert _bound(site, host, "login_gate")["login_gate_pubkey_only"] == \
            list(pubkey_only(site, host))


def test_no_identity_option_is_a_lookup_so_argument_validation_reads_no_secret(site):
    """Argument validation templates every option at role entry: a lookup bound there is
    resolved on every converge of a joined host (the review's argspec_eval.py)."""
    for host in ("desk1", "jump", "store"):
        for role in ("identity_client", "login_gate", "ticket_sync"):
            assert not any(isinstance(v, Lookup) for v in _bound(site, host, role).values())
        hv = inventory(site).hosts[host]
        assert "identity_client_join_password" not in hv
        assert hv["identity_client_join_slot"] == f"host/{host}/join-password"
        assert "lookup(" not in hv["identity_client_join_slot"]


def test_a_realm_ca_restart_outside_the_types_units_is_refused(copy):
    copy.append("catalogue/service-types.yml", """
mirror:
  description: A site type that would restart a unit it does not run.
  endpoints:
    https: {port: 9443, proto: tcp}
  units: [mirror.service]
  realm_ca: {restart: [mirror.service, systemd-poweroff.service]}
""")
    with pytest.raises(ModelError, match=r"restart systemd-poweroff.service is not among the "
                                         r"type's units \(mirror.service\)"):
        copy.load()


def test_a_realm_ca_restart_among_the_types_units_loads(copy):
    copy.append("catalogue/service-types.yml", """
mirror:
  description: A site type that restarts its own unit.
  endpoints:
    https: {port: 9443, proto: tcp}
  units: [mirror.service, mirror-sync.timer]
  realm_ca: {restart: [mirror.service]}
""")
    assert copy.load().catalogue.service_types["mirror"].realm_ca == ("mirror.service",)


def test_a_parked_host_is_no_realm_member_and_derives_no_join_slot(site):
    assert site.hosts["old1"].parked
    assert not realm_member(site, "old1")
    assert "host/old1/join-password" not in {d.ref for d in derive(site)[0]}
    assert not any(str(r).endswith("/join-password") for r in host_slots(site, "old1"))

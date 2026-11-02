"""How the product reads a certificate's revocation state from `ipa cert-show --raw`."""
import pytest
from collection_loader import init_collections

init_collections()

from ansible_collections.fundament.identity.plugins.filter import (  # noqa: E402
    ipa_revocation as rev,
)

# A raw answer: what the CA returned, two-space indent. IPA adds `revoked` only
# to cooked output, so a live certificate says nothing about revocation here.
RAW_LIVE = """\
  certificate: MIIFdzCCA9+gAwIBAgIBJjANBgkqhkiG9w0BAQsFADA3
  serial_number: 38
  serial_number_hex: 0x26
"""
RAW_REVOKED = RAW_LIVE + "  revocation_reason: 4\n"
# The shape the old pattern expected; read too, should a release print it.
FLAG_LIVE = RAW_LIVE + "  revoked: False\n"
FLAG_REVOKED = RAW_LIVE + "  revoked: TRUE\n  revocation_reason: 0\n"


@pytest.mark.parametrize("stdout, serial, state", [
    (RAW_LIVE, 38, rev.NOT_REVOKED),
    (RAW_LIVE, "38", rev.NOT_REVOKED),
    (RAW_REVOKED, 38, rev.REVOKED),
    (FLAG_LIVE, 38, rev.NOT_REVOKED),
    (FLAG_REVOKED, 38, rev.REVOKED),
    (RAW_LIVE.replace("serial_number: 38", "serial_number: 0x26"), 38, rev.NOT_REVOKED),
    (RAW_LIVE, 39, rev.UNKNOWN),
    ("", 38, rev.UNKNOWN),
    ("ipa: ERROR: did not receive Kerberos credentials\n", 38, rev.UNKNOWN),
    ("  certificate: MIIF\n", 38, rev.UNKNOWN),
    (RAW_LIVE, "not-a-serial", rev.UNKNOWN),
])
def test_the_state_of_one_answer(stdout, serial, state):
    assert rev.ipa_cert_revocation(stdout, serial) == state


def test_a_failed_lookup_is_unknown_whatever_it_printed():
    assert rev.ipa_cert_show_state({"rc": 1, "stdout": RAW_LIVE, "item": "38"}) == rev.UNKNOWN
    assert rev.ipa_cert_show_state({"rc": 0, "stdout": RAW_LIVE, "item": "38"}) == rev.NOT_REVOKED


def test_the_live_serials_of_a_loop():
    results = [
        {"rc": 0, "item": "38", "stdout": RAW_LIVE},
        {"rc": 0, "item": "12", "stdout": RAW_REVOKED.replace("38", "12").replace("0x26", "0xc")},
        {"rc": 2, "item": "40", "stdout": ""},
    ]
    assert rev.ipa_live_serials(results) == [38]

"""The host certificates a site has revoked: the file, and the servers' CRL input."""

from __future__ import annotations

import datetime
import re

import pytest
from cryptography import x509

from fundament_model import ModelError
from fundament_model.profile_table import bound_values
from fundament_model.revocations import REVOKED_FILE, parse
from fundament_secrets import decode
from fundament_secrets.generators import generator

NFS_TLS = "fundament.storage.nfs_tls"
# The second site's ends of its mtls shares: the server, and a host of the mounting class.
ENDS = ("store", "desk1")
SERIAL = "340282366920938463463374607431768211"


def revoke(copy, text: str):
    path = copy.root / REVOKED_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return copy.load()


def test_a_revoked_host_certificate_is_on_the_servers_list(copy_two):
    """What the site revoked is, for every host of NFS over TLS, the input its CRL is signed
    from: the serial of the file, in the CRL the site CA signs from it."""
    site = revoke(copy_two, f"# comment\n{SERIAL} 2026-12-06T10:00:00Z\n")
    ca = decode("record", generator("x509-ca").generate()[0])
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.action import site_ca_sign

    for host in ENDS:
        values, problems = bound_values(site, host)
        assert problems == []
        rows = values[f"{NFS_TLS}.nfs_tls_revoked"].value
        assert rows == [{"serial": SERIAL, "at": "2026-12-06T10:00:00Z"}]
        pem, _ = site_ca_sign._crl(ca, {"revoked": rows, "current": "", "days": 90,
                                        "renew_days": 30}, datetime.datetime.now(datetime.UTC))
        assert [r.serial_number for r in x509.load_pem_x509_crl(pem.encode())] == [int(SERIAL)]


def test_a_site_that_revoked_nothing_binds_an_empty_list(copy_two):
    values, problems = bound_values(copy_two.load(), ENDS[0])
    assert problems == []
    assert values[f"{NFS_TLS}.nfs_tls_revoked"].value == []


@pytest.mark.parametrize(("text", "why"), [
    ("12 yesterday\n", "line 1: expected"),
    ("0 2026-12-06T10:00:00Z\n", "line 1: 0 is no certificate serial"),
    ("007 2026-12-06T10:00:00Z\n", "line 1: 007 is no certificate serial"),
    ("12 2026-13-06T10:00:00Z\n", "line 1: 2026-13-06T10:00:00Z is no time"),
    ("12 2026-12-06T10:00:00Z\n12 2026-12-07T10:00:00Z\n", "line 2: serial 12 is named twice"),
    (f"{1 << 160} 2026-12-06T10:00:00Z\n", "is no certificate serial"),
])
def test_a_list_that_fundament_would_not_have_written_is_refused(copy_two, text, why):
    with pytest.raises(ModelError, match=re.escape(why)):
        revoke(copy_two, text)
    with pytest.raises(ValueError, match=re.escape(why)):
        parse(text)

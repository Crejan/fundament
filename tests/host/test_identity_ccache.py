"""The FILE ccache reader against a FILE ccache v4 built by hand, byte for byte, from MIT's
own marshalling code, never from the parser's docstring. Nothing here trusts `klist`: the
parser exists because `klist` cannot print authtime. Ported from the reference's tests."""

from __future__ import annotations

import pytest
from identity_ccache_bytes import (
    REALM,
    build_ccache,
    credential,
    tgt_principal,
    user_principal,
)

from fundament_host.identity import ccache


def write_ccache(tmp_path, data, name="krb5cc_test"):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


# --- happy path -------------------------------------------------------


def test_reads_principal_and_a_single_tgt_credential(tmp_path):
    cred = credential(
        user_principal("alice"),
        tgt_principal(),
        authtime=1000,
        starttime=1000,
        endtime=1000 + 64800,
        renew_till=1000 + 604800,
        ticket_flags=0x40A10000,
    )
    data = build_ccache(user_principal("alice"), [cred])
    path = write_ccache(tmp_path, data)

    primary, creds = ccache.read_ccache(path)
    assert primary == "alice@" + REALM
    assert len(creds) == 1
    c = creds[0]
    assert c.client == "alice@" + REALM
    assert c.server == f"krbtgt/{REALM}@{REALM}"
    assert (c.authtime, c.starttime, c.endtime, c.renew_till) == (1000, 1000, 65800, 605800)
    assert c.ticket_flags == 0x40A10000


# --- tgt_of -------------------------------------------------------------


def test_tgt_of_picks_the_newest_authtime_among_several():
    older = ccache._read_credential(
        ccache._Reader(
            credential(
                user_principal("a"), tgt_principal(), authtime=100, endtime=200, renew_till=300
            )
        )
    )
    newer = ccache._read_credential(
        ccache._Reader(
            credential(
                user_principal("a"), tgt_principal(), authtime=500, endtime=600, renew_till=700
            )
        )
    )
    tgt = ccache.tgt_of([older, newer], REALM)
    assert tgt is newer


# --- renewable ------------------------------------------------------------


@pytest.mark.parametrize(
    "endtime,renew_till,expected",
    [
        (100, 200, True),
        (100, 100, False),  # equal is not "past" endtime
        (100, 50, False),
    ],
)
def test_renewable_compares_renew_till_to_endtime(endtime, renew_till, expected):
    cred = ccache._read_credential(
        ccache._Reader(
            credential(
                user_principal("a"),
                tgt_principal(),
                authtime=1,
                endtime=endtime,
                renew_till=renew_till,
            )
        )
    )
    assert ccache.renewable(cred) is expected


# --- errors -----------------------------------------------------------


def test_truncated_ccache_raises(tmp_path):
    data = build_ccache(user_principal("alice"), [])[:-2]
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(write_ccache(tmp_path, data))


@pytest.mark.parametrize("version", [0x0501, 0x0502, 0x0503, 0x0505])
def test_any_version_but_4_is_rejected_explicitly(tmp_path, version):
    data = build_ccache(user_principal("alice"), [], version=version)
    with pytest.raises(ccache.CcacheError, match="version"):
        ccache.read_ccache(write_ccache(tmp_path, data))


# --- read_owned_bytes: one open, no symlink, ownership and size checked on the fd


def test_read_owned_bytes_never_follows_a_symlink(tmp_path):
    import os

    target = tmp_path / "target"
    target.write_bytes(build_ccache(user_principal("alice"), []))
    link = tmp_path / "krb5cc_10007_ABCDEFGHIJ"
    os.symlink(target, link)
    with pytest.raises(ccache.CcacheError):
        ccache.read_owned_bytes(str(link), os.geteuid())
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(str(link))



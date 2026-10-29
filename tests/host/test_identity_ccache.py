"""The FILE ccache reader against a FILE ccache v4 built by hand, byte for byte, from MIT's
own marshalling code, never from the parser's docstring. Nothing here trusts `klist`: the
parser exists because `klist` cannot print authtime. Ported from the reference's tests."""

from __future__ import annotations

import struct

import pytest
from identity_ccache_bytes import (
    DELTATIME_HEADER,
    REALM,
    address,
    authdata,
    build_ccache,
    credential,
    keyblock_v3,
    principal,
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


def test_a_delegated_ccache_with_addresses_and_authdata_parses(tmp_path):
    """sshd-delegated tickets carry both lists non-empty; a parser that only
    ever saw zero counts would misalign on the first real one."""
    cred = credential(
        user_principal("alice"),
        tgt_principal(),
        authtime=1000,
        starttime=1000,
        endtime=65800,
        renew_till=605800,
        addresses=[address(), address(addrtype=24, data=b"\x20\x01" + b"\x00" * 14)],
        authdatas=[authdata(), authdata(adtype=128, data=b"\x00" * 40)],
        second_ticket=b"\x62" * 20,
    )
    svc = credential(
        user_principal("alice"),
        principal(["host", "desk1.example.org"], REALM),
        authtime=1000,
        starttime=1000,
        endtime=65800,
        renew_till=605800,
        authdatas=[authdata()],
    )
    _, creds = ccache.read_ccache(
        write_ccache(tmp_path, build_ccache(user_principal("alice"), [cred, svc]))
    )
    assert [c.server for c in creds] == [
        f"krbtgt/{REALM}@{REALM}",
        f"host/desk1.example.org@{REALM}",
    ]
    assert creds[0].authtime == 1000
    assert creds[1].endtime == 65800


def test_a_v3_keyblock_inside_a_v4_file_is_a_parse_error_not_a_ticket(tmp_path):
    """The layout this parser once assumed: two uint16 before the key. Under
    the real v4 layout that reads the second one as the key length's high
    half, so the read runs off the end - it must never yield a credential."""
    cred = credential(
        user_principal("alice"),
        tgt_principal(),
        authtime=1000,
        starttime=1000,
        endtime=65800,
        renew_till=605800,
        keyblock_bytes=keyblock_v3(),
    )
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(write_ccache(tmp_path, build_ccache(user_principal("alice"), [cred])))


def test_reads_several_credentials_in_order(tmp_path):
    tgt = credential(
        user_principal("bob"), tgt_principal(), authtime=100, endtime=200, renew_till=300
    )
    svc = credential(
        user_principal("bob"),
        principal(["nfs", "nas"], REALM),
        authtime=100,
        endtime=200,
        renew_till=300,
    )
    data = build_ccache(user_principal("bob"), [tgt, svc])
    _, creds = ccache.read_ccache(write_ccache(tmp_path, data))
    assert [c.server for c in creds] == [f"krbtgt/{REALM}@{REALM}", f"nfs/nas@{REALM}"]


def test_empty_ccache_has_no_credentials(tmp_path):
    data = build_ccache(user_principal("carol"), [])
    _, creds = ccache.read_ccache(write_ccache(tmp_path, data))
    assert creds == []


@pytest.mark.parametrize(
    "header", [b"", DELTATIME_HEADER, DELTATIME_HEADER + struct.pack(">HH", 7, 3) + b"xyz"]
)
def test_the_tagged_header_is_skipped_whatever_it_holds(tmp_path, header):
    cred = credential(user_principal("dee"), tgt_principal(), authtime=5, endtime=6, renew_till=7)
    data = build_ccache(user_principal("dee"), [cred], header=header)
    primary, creds = ccache.read_ccache(write_ccache(tmp_path, data))
    assert primary == "dee@" + REALM
    assert len(creds) == 1


def test_a_multi_component_principal_joins_with_slash(tmp_path):
    cred = credential(
        principal(["host", "desk1.example.org"], REALM),
        tgt_principal(),
        authtime=1,
        endtime=2,
        renew_till=3,
    )
    _, creds = ccache.read_ccache(write_ccache(tmp_path, build_ccache(user_principal("x"), [cred])))
    assert creds[0].client == f"host/desk1.example.org@{REALM}"


# --- tgt_of -------------------------------------------------------------


def test_tgt_of_finds_the_matching_realm_krbtgt(tmp_path):
    cred = credential(user_principal("alice"), tgt_principal(), authtime=1, endtime=2, renew_till=3)
    _, creds = ccache.read_ccache(
        write_ccache(tmp_path, build_ccache(user_principal("alice"), [cred]))
    )
    tgt = ccache.tgt_of(creds, REALM)
    assert tgt is not None
    assert tgt.server == f"krbtgt/{REALM}@{REALM}"


def test_tgt_of_ignores_a_foreign_realm_tgt():
    cred = credential(
        user_principal("alice", "OTHER.ORG"),
        tgt_principal("OTHER.ORG"),
        authtime=1,
        endtime=2,
        renew_till=3,
    )
    creds = [ccache._read_credential(ccache._Reader(cred))]
    assert ccache.tgt_of(creds, REALM) is None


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


def test_tgt_of_tie_on_authtime_picks_the_renewed_entry():
    """One login renewed in place: same authtime, the later endtime is the live one."""
    old = ccache._read_credential(
        ccache._Reader(
            credential(
                user_principal("a"), tgt_principal(), authtime=100, endtime=200, renew_till=1000
            )
        )
    )
    renewed = ccache._read_credential(
        ccache._Reader(
            credential(
                user_principal("a"),
                tgt_principal(),
                authtime=100,
                starttime=150,
                endtime=900,
                renew_till=1000,
            )
        )
    )
    assert ccache.tgt_of([old, renewed], REALM) is renewed
    assert ccache.tgt_of([renewed, old], REALM) is renewed


def test_tgt_of_on_no_credentials_at_all():
    assert ccache.tgt_of([], REALM) is None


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


def test_a_credential_cut_off_mid_record_raises(tmp_path):
    cred = credential(user_principal("alice"), tgt_principal(), authtime=1, endtime=2, renew_till=3)
    data = build_ccache(user_principal("alice"), [cred])[:-5]
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(write_ccache(tmp_path, data))


@pytest.mark.parametrize("version", [0x0501, 0x0502, 0x0503, 0x0505])
def test_any_version_but_4_is_rejected_explicitly(tmp_path, version):
    data = build_ccache(user_principal("alice"), [], version=version)
    with pytest.raises(ccache.CcacheError, match="version"):
        ccache.read_ccache(write_ccache(tmp_path, data))


def test_a_file_larger_than_the_cap_is_refused_unread(tmp_path):
    path = tmp_path / "huge"
    with open(path, "wb") as handle:
        handle.truncate(ccache.MAX_SIZE + 1)  # sparse: no real I/O
    with pytest.raises(ccache.CcacheError, match="larger"):
        ccache.read_ccache(str(path))


def test_a_directory_is_not_a_ccache(tmp_path):
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(str(tmp_path))


def test_a_missing_file_raises(tmp_path):
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(str(tmp_path / "does-not-exist"))


def test_an_unreadable_file_raises(tmp_path):
    import os

    if os.geteuid() == 0:
        pytest.skip("root bypasses the permission bit this test relies on")
    path = tmp_path / "no-perms"
    path.write_bytes(build_ccache(user_principal("a"), []))
    path.chmod(0)
    try:
        with pytest.raises(ccache.CcacheError):
            ccache.read_ccache(str(path))
    finally:
        path.chmod(0o644)  # tmp_path cleanup needs it back


def test_empty_file_raises(tmp_path):
    path = tmp_path / "empty"
    path.write_bytes(b"")
    with pytest.raises(ccache.CcacheError):
        ccache.read_ccache(str(path))


# --- read_owned_bytes: one open, no symlink, ownership and size checked on the fd


def test_read_owned_bytes_returns_the_whole_file_for_its_owner(tmp_path):
    import os

    data = build_ccache(user_principal("alice"), [])
    path = write_ccache(tmp_path, data)
    assert ccache.read_owned_bytes(path, os.geteuid()) == data
    assert ccache.read_owned_bytes(path) == data  # uid unchecked when not given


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


def test_read_owned_bytes_refuses_a_foreign_owner(tmp_path):
    import os

    path = write_ccache(tmp_path, build_ccache(user_principal("alice"), []))
    with pytest.raises(ccache.CcacheError, match="owned by uid"):
        ccache.read_owned_bytes(path, os.geteuid() + 1)


def test_read_owned_bytes_refuses_a_directory_and_a_missing_path(tmp_path):
    with pytest.raises(ccache.CcacheError):
        ccache.read_owned_bytes(str(tmp_path))
    with pytest.raises(ccache.CcacheError):
        ccache.read_owned_bytes(str(tmp_path / "missing"))


def test_read_owned_bytes_refuses_a_fifo_without_waiting_for_a_writer(tmp_path):
    import os

    fifo = tmp_path / "krb5cc_10007"
    os.mkfifo(fifo)
    with pytest.raises(ccache.CcacheError, match="not a regular file"):
        ccache.read_owned_bytes(str(fifo))


def test_read_owned_bytes_caps_the_size_on_the_fd(tmp_path):
    path = tmp_path / "huge"
    with open(path, "wb") as handle:
        handle.truncate(ccache.MAX_SIZE + 1)
    with pytest.raises(ccache.CcacheError, match="larger"):
        ccache.read_owned_bytes(str(path))


def test_parse_is_the_bytes_level_entry_point_read_ccache_builds_on(tmp_path):
    cred = credential(user_principal("alice"), tgt_principal(), authtime=7, endtime=8, renew_till=9)
    data = build_ccache(user_principal("alice"), [cred])
    assert ccache.parse(data) == ccache.read_ccache(write_ccache(tmp_path, data))

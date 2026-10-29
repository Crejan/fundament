"""FILE ccache v4 bytes built by hand, byte for byte, from MIT's own marshalling code
(src/lib/krb5/ccache/ccmarshal.c), never from the parser's docstring, which is what let a
wrong keyblock layout pass its own tests once. Shared by the ccache, sync and keytab tests
(a uniquely named helper module: `from conftest import` resolves to whichever loaded
first)."""

from __future__ import annotations

import struct


def counted(s: bytes) -> bytes:
    return struct.pack(">I", len(s)) + s


def principal(components, realm, name_type=1) -> bytes:
    out = struct.pack(">I", name_type) + struct.pack(">I", len(components))
    out += counted(realm.encode())
    for c in components:
        out += counted(c.encode())
    return out


def keyblock(enctype=18, key=b"\x11" * 32) -> bytes:
    # ccmarshal.c get_keyblock, v4: enctype = get16(); key = get_data(); v3 alone stores
    # the enctype twice.
    return struct.pack(">H", enctype) + counted(key)


def keyblock_v3(enctype=18, key=b"\x11" * 32) -> bytes:
    return struct.pack(">HH", enctype, enctype) + counted(key)


def address(addrtype=2, data=b"\x0a\x9d\xe6\x81") -> bytes:
    return struct.pack(">H", addrtype) + counted(data)


def authdata(adtype=1, data=b"\x30\x03\x02\x01\x00") -> bytes:
    return struct.pack(">H", adtype) + counted(data)


def credential(client, server, *, authtime=0, starttime=0, endtime=0, renew_till=0, is_skey=0,
               ticket_flags=0x40A10000, addresses=(), authdatas=(), ticket=b"\x61" * 300,
               second_ticket=b"", keyblock_bytes=None) -> bytes:
    out = client + server + (keyblock() if keyblock_bytes is None else keyblock_bytes)
    out += struct.pack(">IIII", authtime, starttime, endtime, renew_till)
    out += struct.pack(">B", is_skey)
    out += struct.pack(">I", ticket_flags)
    out += struct.pack(">I", len(addresses)) + b"".join(addresses)
    out += struct.pack(">I", len(authdatas)) + b"".join(authdatas)
    out += counted(ticket)
    out += counted(second_ticket)
    return out


# One deltatime tag (tag 1, 8 bytes of time_offset/usec_offset): what a real file carries.
DELTATIME_HEADER = struct.pack(">HH", 1, 8) + struct.pack(">II", 0, 0)


def build_ccache(primary, credentials, *, version=0x0504, header=DELTATIME_HEADER) -> bytes:
    out = struct.pack(">H", version)
    out += struct.pack(">H", len(header)) + header
    out += primary
    for c in credentials:
        out += c
    return out


REALM = "EXAMPLE.ORG"


def tgt_principal(realm=REALM):
    return principal(["krbtgt", realm], realm)


def user_principal(name, realm=REALM):
    return principal([name], realm)

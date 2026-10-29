"""FILE ccache version 4 parser: stdlib only, never `klist`.

The ticket sync's reader. `klist -f` prints "Valid starting" (the starttime, which a
renewal moves) and "renew until" (renew_till). It never prints authtime, the field that
does not move on renewal - and authtime is what decides which of two tickets of one user
is the fresher login. Nothing else exposes it, so this file reads the ccache directly.

The MIT krb5 FILE ccache binary format (src/lib/krb5/ccache/ccmarshal.c),
network byte order throughout. Version 4 (0x0504) is what MIT krb5 1.20
writes by default; every integer field below is 32 bits except where noted:

  uint16  file_format_version        0x0504
  uint16  header_length
  header_length bytes                tagged fields (uint16 tag, uint16 len,
                                     data), ignored
  principal                          the ccache's primary principal
  credential*                        until EOF

  principal   := uint32 name_type, uint32 component_count,
                 counted_string realm, counted_string component*
  counted_string := uint32 length, length bytes (UTF-8)
  credential  := principal client, principal server, keyblock,
                 uint32 authtime, uint32 starttime, uint32 endtime,
                 uint32 renew_till, uint8 is_skey, uint32 ticket_flags,
                 uint32 addr_count, address*,
                 uint32 authdata_count, authdata*,
                 counted_string ticket, counted_string second_ticket
  keyblock    := uint16 enctype, counted_string key
  address     := uint16 addrtype, counted_string data
  authdata    := uint16 authtype, counted_string data

Version 3 stores the enctype twice (two uint16 before the key); it is
rejected rather than guessed at.
"""

from __future__ import annotations

import errno
import os
import stat
import struct
from dataclasses import dataclass

SUPPORTED_VERSION = 0x0504
MAX_SIZE = 1 << 20   # a real ccache is a few KiB; anything larger is not one


class CcacheError(ValueError):
    """Unreadable, truncated, or a version this parser does not support.

    Every caller treats this the same way: no ticket found.
    """


@dataclass(frozen=True)
class Cred:
    client: str
    server: str
    authtime: int
    starttime: int
    endtime: int
    renew_till: int
    ticket_flags: int


class _Reader:
    """A cursor over ccache bytes. Any short read is a truncated file."""

    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0

    def bytes(self, n: int) -> bytes:
        if n < 0 or self._pos + n > len(self._data):
            raise CcacheError("truncated ccache")
        chunk = self._data[self._pos:self._pos + n]
        self._pos += n
        return chunk

    def u8(self) -> int:
        return self.bytes(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.bytes(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.bytes(4))[0]

    def counted(self) -> bytes:
        return self.bytes(self.u32())

    def at_eof(self) -> bool:
        return self._pos >= len(self._data)


def _read_principal(r: _Reader) -> str:
    r.u32()  # name_type, unused by every caller here
    count = r.u32()
    realm = r.counted().decode("utf-8", "replace")
    components = [r.counted().decode("utf-8", "replace") for _ in range(count)]
    return "/".join(components) + "@" + realm


def _read_keyblock(r: _Reader) -> None:
    r.u16()  # enctype
    r.counted()  # key material - a renewal decision never needs it


def _read_addr_or_authdata(r: _Reader) -> None:
    r.u16()
    r.counted()


def _read_credential(r: _Reader) -> Cred:
    client = _read_principal(r)
    server = _read_principal(r)
    _read_keyblock(r)
    authtime = r.u32()
    starttime = r.u32()
    endtime = r.u32()
    renew_till = r.u32()
    r.u8()  # is_skey
    ticket_flags = r.u32()
    for _ in range(r.u32()):
        _read_addr_or_authdata(r)
    for _ in range(r.u32()):
        _read_addr_or_authdata(r)
    r.counted()  # ticket
    r.counted()  # second_ticket
    return Cred(client, server, authtime, starttime, endtime, renew_till, ticket_flags)


def parse(data: bytes):
    """Parse FILE ccache v4 bytes. Returns (primary_principal, [Cred, ...]).

    Raises CcacheError for a truncated buffer or a version other than 4.
    """
    r = _Reader(data)
    version = r.u16()
    if version != SUPPORTED_VERSION:
        raise CcacheError(f"unsupported ccache version 0x{version:04x}")
    r.bytes(r.u16())  # tagged header fields - none are of interest here
    primary_principal = _read_principal(r)

    creds = []
    while not r.at_eof():
        creds.append(_read_credential(r))
    return primary_principal, creds


def read_owned_bytes(path: str, uid=None) -> bytes:
    """The bytes of `path`, from one open that never follows a symlink,
    refused unless the fd is a regular file no larger than MAX_SIZE and -
    when `uid` is given - owned by that uid and writable by nobody else.
    The caller parses and copies these same bytes, so nothing between a check and a use can swap the
    path underneath it. O_NONBLOCK: a FIFO another user planted at a
    predictable /tmp name must be refused, never park the reader.

    Raises CcacheError for a refusal, a missing path or a symlink; any
    other OSError (EIO, ESTALE, EACCES) propagates so the caller can tell
    "not a ccache" from "the filesystem failed".
    """
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno in (errno.ENOENT, errno.ELOOP, errno.ENOTDIR):
            raise CcacheError(str(exc)) from exc
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise CcacheError(f"{path}: not a regular file")
        if uid is not None and st.st_uid != uid:
            raise CcacheError(f"{path}: owned by uid {st.st_uid}, not {uid}")
        if uid is not None and st.st_mode & 0o022:
            raise CcacheError(f"{path}: mode {stat.S_IMODE(st.st_mode):04o} lets another "
                              "user write it")
        if st.st_size > MAX_SIZE:
            raise CcacheError(f"{path}: {st.st_size} bytes, larger than a ccache can be")
        chunks = []
        while len(b"".join(chunks)) <= MAX_SIZE:
            chunk = os.read(fd, MAX_SIZE + 1)
            if not chunk:
                break
            chunks.append(chunk)
        data = b"".join(chunks)
    finally:
        os.close(fd)
    if len(data) > MAX_SIZE:
        raise CcacheError(f"{path}: grew past {MAX_SIZE} bytes while being read")
    return data


def read_ccache(path: str, uid=None):
    """Parse the FILE ccache v4 at `path` (one open, no symlinks, no size
    cap surprises, owner `uid` when given - see read_owned_bytes). Raises
    CcacheError for anything that is not a readable ccache."""
    try:
        data = read_owned_bytes(path, uid)
    except OSError as exc:
        raise CcacheError(str(exc)) from exc
    return parse(data)


def tgt_of(creds, realm: str):
    """The krbtgt for `realm`, or None. Several TGTs: the newest authtime,
    and among equals (one login, renewed) the one that lives longest."""
    target = f"krbtgt/{realm}@{realm}"
    candidates = [c for c in creds if c.server == target]
    if not candidates:
        return None
    return max(candidates, key=lambda c: (c.authtime, c.endtime))


def renewable(cred: Cred) -> bool:
    """True renewability, not the RENEWABLE flag bit.

    A renew_till past endtime is what a renewal can actually use; the flag
    bit's position in the on-disk format is a needless risk this code does
    not take since nothing here reasons about it otherwise.
    """
    return cred.renew_till > cred.endtime

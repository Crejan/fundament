from __future__ import annotations

DOCUMENTATION = r"""
module: krb5_keytab
author: fundament
short_description: Read the principals of a Kerberos keytab, read-only
description:
  - Parses the MIT keytab file format itself (version 0x0502), never C(klist -k) output, so
    no subprocess, no locale and no shell pipeline decide what the role reads.
  - Returns the principals the file holds and the C(host/) ones among them; never a key,
    never a key version.
  - The file is opened without following a link and must be a regular file of at most
    1 MiB; a malformed file fails the module with the byte offset.
  - Read-only; safe in check mode.
options:
  path:
    description: The keytab.
    type: path
    default: /etc/krb5.keytab
"""

EXAMPLES = r"""
- name: Read the host principal
  fundament.core.krb5_keytab:
  register: keytab
"""

RETURN = r"""
exists:
  description: Whether the keytab exists.
  type: bool
  returned: always
principals:
  description: Every principal of the file, unique, in file order, as C(a/b@REALM).
  type: list
  returned: always
host_principals:
  description: The principals whose first component is C(host).
  type: list
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import errno  # noqa: E402
import os  # noqa: E402
import stat  # noqa: E402
import struct  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

VERSION = b"\x05\x02"
# A host keytab is a few KiB; anything larger is no keytab this role reads.
MAX_SIZE = 1 << 20


class KeytabError(ValueError):
    pass


def _take(data, pos, n, end):
    if n < 0 or pos + n > end:
        raise KeytabError(f"truncated at byte {pos}")
    return data[pos:pos + n], pos + n


def _u16(data, pos, end):
    raw, pos = _take(data, pos, 2, end)
    return struct.unpack(">H", raw)[0], pos


def _counted(data, pos, end):
    length, pos = _u16(data, pos, end)
    raw, pos = _take(data, pos, length, end)
    try:
        return raw.decode("utf-8"), pos
    except UnicodeDecodeError:
        raise KeytabError(f"a name at byte {pos - length} is not UTF-8") from None


def principals(data):
    """Every principal of keytab bytes, unique, in file order. KeytabError on anything
    that is not a version 0x0502 keytab."""
    if data[:2] != VERSION:
        raise KeytabError("not a version 0x0502 keytab at byte 0")
    out, pos = [], 2
    while pos < len(data):
        raw, pos = _take(data, pos, 4, len(data))
        size = struct.unpack(">i", raw)[0]
        if size == 0:
            break
        if size < 0:  # a hole a deleted entry left
            _, pos = _take(data, pos, -size, len(data))
            continue
        start, end = pos, pos + size
        if end > len(data):
            raise KeytabError(f"truncated at byte {start}: entry of {size} bytes")
        count, pos = _u16(data, pos, end)
        realm, pos = _counted(data, pos, end)
        parts = []
        for _ in range(count):
            part, pos = _counted(data, pos, end)
            parts.append(part)
        # name type, timestamp, kvno8, key type: then the key, which nobody reads
        _, pos = _take(data, pos, 4 + 4 + 1 + 2, end)
        _, pos = _counted_raw(data, pos, end)
        if not parts or not realm:
            raise KeytabError(f"an entry without a name at byte {start}")
        name = "/".join(parts) + "@" + realm
        if name not in out:
            out.append(name)
        pos = end
    return out


def _counted_raw(data, pos, end):
    length, pos = _u16(data, pos, end)
    return _take(data, pos, length, end)


def read(path):
    """The bytes of `path`, or None when it does not exist; KeytabError for a link, a
    non-regular file or one over MAX_SIZE."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise KeytabError(f"{path} is a link") from None
        raise
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise KeytabError(f"{path} is not a regular file")
        data = os.read(fd, MAX_SIZE + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_SIZE:
        raise KeytabError(f"{path} is larger than {MAX_SIZE} bytes")
    return data


def inspect(path):
    data = read(path)
    if data is None:
        return {"exists": False, "principals": [], "host_principals": []}
    found = principals(data)
    return {"exists": True, "principals": found,
            "host_principals": [p for p in found if p.startswith("host/")]}


def main():
    module = AnsibleModule(argument_spec={
        "path": {"type": "path", "default": "/etc/krb5.keytab"},
    }, supports_check_mode=True)
    try:
        result = inspect(module.params["path"])
    except (KeytabError, OSError) as exc:
        module.fail_json(msg=f"krb5_keytab: {module.params['path']}: {exc}")
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()

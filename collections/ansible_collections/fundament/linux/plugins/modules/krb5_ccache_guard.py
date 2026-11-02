from __future__ import annotations

DOCUMENTATION = r"""
module: krb5_ccache_guard
author: fundament
short_description: Refuse a second setter of the default ccache path, read-only
description:
  - MIT krb5 splices included files into its configuration and keeps the first value of a
    duplicated key, so which of two files setting C(default_ccache_name) wins is decided by
    their names. The guard refuses any setter but C(ours) rather than answer that.
  - Reads C(config), every file an C(include) line names and, in every directory an
    C(includedir) line names, the names krb5 includes (letters, digits, C(_) and C(-), or
    ending in C(.conf) without a leading dot), so a C(.dpkg-dist) beside them is no rival.
  - C(state=clean) when C(ours) is the only setter; C(rival) (fails, naming the setters)
    when another file sets the key; C(missing) (fails) when C(ours) sets nothing;
    C(unchecked) (a warning, not a failure) when a file or directory cannot be read or a
    name krb5 would include is a link.
  - Follows no link; read-only; safe in check mode.
options:
  config:
    description: The main krb5 configuration.
    type: path
    default: /etc/krb5.conf
  ours:
    description: The one file that may set the key.
    type: path
    required: true
"""

EXAMPLES = r"""
- name: Check that nothing else sets the default ccache path
  fundament.linux.krb5_ccache_guard:
    ours: /etc/krb5.conf.d/10-ccache-path
"""

RETURN = r"""
state:
  description: clean, rival, missing or unchecked.
  type: str
  returned: always
setters:
  description: Every file that assigns the key, C(ours) included.
  type: list
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import os  # noqa: E402
import re  # noqa: E402
import stat  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

# krb5 includes a file of an includedir if its name is alphanumerics, dashes and
# underscores, or (since 1.15) ends in .conf without a leading dot.
INCLUDABLE = re.compile(r"(?:[A-Za-z0-9_-]+|[^.].*\.conf)")
SECTION = re.compile(r"\s*\[([^]]+)\]")
CCACHE = re.compile(r"\s*default_ccache_name\s*\*?=")
INCLUDE = re.compile(r"\s*(includedir|include)\s+(\S.*?)\s*")
# A configuration nests includes rarely; a loop of them must still end.
MAX_FILES = 256


class Unchecked(Exception):
    pass


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError as exc:
        raise Unchecked(f"{path}: {exc.strerror or exc}") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Unchecked(f"{path}: not a regular file")
        with os.fdopen(fd, encoding="utf-8", errors="replace", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(fd)


def sets_ccache(text):
    """Whether [libdefaults] of this text assigns default_ccache_name."""
    section = None
    for line in text.splitlines():
        header = SECTION.match(line)
        if header:
            section = header.group(1).strip()
        elif section == "libdefaults" and CCACHE.match(line):
            return True
    return False


def _included(text):
    """(kind, path) of every include and includedir line."""
    out = []
    for line in text.splitlines():
        found = INCLUDE.fullmatch(line)
        if found:
            out.append((found.group(1), found.group(2)))
    return out


def _directory(path):
    try:
        if stat.S_ISLNK(os.lstat(path).st_mode):
            raise Unchecked(f"{path}: a link")
        names = sorted(os.listdir(path))
    except OSError as exc:
        raise Unchecked(f"{path}: {exc.strerror or exc}") from None
    out = []
    for name in names:
        if not INCLUDABLE.fullmatch(name):
            continue
        full = os.path.join(path, name)
        try:
            mode = os.lstat(full).st_mode
        except OSError as exc:
            raise Unchecked(f"{full}: {exc.strerror or exc}") from None
        if stat.S_ISLNK(mode):
            raise Unchecked(f"{full}: a link among the names krb5 includes")
        if stat.S_ISREG(mode):
            out.append(full)
    return out


def setters(config):
    """Every file krb5 reads from `config` on that assigns the key, in reading order;
    Unchecked when one of them cannot be read."""
    queue, seen, found = [config], set(), []
    while queue:
        path = queue.pop(0)
        if path in seen:
            continue
        seen.add(path)
        if len(seen) > MAX_FILES:
            raise Unchecked(f"more than {MAX_FILES} included files")
        text = _read(path)
        if sets_ccache(text):
            found.append(path)
        for kind, target in _included(text):
            queue.extend(_directory(target) if kind == "includedir" else [target])
    return found


def guard(config, ours):
    """{state, setters, msg}."""
    try:
        found = setters(config)
    except Unchecked as exc:
        return {"state": "unchecked", "setters": [],
                "msg": f"the default ccache path was not checked: {exc}"}
    others = [p for p in found if p != ours]
    if others:
        return {"state": "rival", "setters": found,
                "msg": f"default_ccache_name is also set in: {', '.join(others)}"}
    if not found:
        return {"state": "missing", "setters": found,
                "msg": f"{ours} sets no default_ccache_name, or krb5 does not read it"}
    return {"state": "clean", "setters": found, "msg": f"{ours} is the only setter"}


def main():
    module = AnsibleModule(argument_spec={
        "config": {"type": "path", "default": "/etc/krb5.conf"},
        "ours": {"type": "path", "required": True},
    }, supports_check_mode=True)
    result = guard(module.params["config"], module.params["ours"])
    if result["state"] in ("rival", "missing"):
        module.fail_json(changed=False, **result)
    if result["state"] == "unchecked":
        module.warn(result["msg"])
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()

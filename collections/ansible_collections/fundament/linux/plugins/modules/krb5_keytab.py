from __future__ import annotations

DOCUMENTATION = r"""
module: krb5_keytab
author: fundament
short_description: Read the principals of a Kerberos keytab, read-only
description:
  - Opens the file itself, without following a link, and requires a regular file of at
    most 1 MiB; then C(klist -k) (krb5-user) reads that open descriptor, under C(LC_ALL=C),
    so the file checked is the file read.
  - Returns the principals the file holds and the C(host/) ones among them; never a key,
    never a key version.
  - A missing C(klist) fails naming krb5-user; a file klist cannot read fails with its
    message.
  - Read-only; safe in check mode.
options:
  path:
    description: The keytab.
    type: path
    default: /etc/krb5.keytab
"""

EXAMPLES = r"""
- name: Read the host principal
  fundament.linux.krb5_keytab:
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
import shutil  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

# A host keytab is a few KiB; anything larger is no keytab this role reads.
MAX_SIZE = 1 << 20
KLIST = "klist"
TIMEOUT_SEC = 30


class KeytabError(ValueError):
    pass


def open_owned(path):
    """A read descriptor of `path`, or None when it does not exist; KeytabError for a link,
    a non-regular file or one over MAX_SIZE."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise KeytabError(f"{path} is a link") from None
        raise
    st = os.fstat(fd)
    problem = (f"{path} is not a regular file" if not stat.S_ISREG(st.st_mode)
               else f"{path} is larger than {MAX_SIZE} bytes" if st.st_size > MAX_SIZE
               else None)
    if problem:
        os.close(fd)
        raise KeytabError(problem)
    return fd


def principals(fd, klist=KLIST):
    """Every principal `klist -k` lists of the open keytab `fd`, unique, in file order."""
    found = shutil.which(klist)
    if found is None:
        raise KeytabError("klist is not installed; install krb5-user")
    done = subprocess.run([found, "-k", f"FILE:/dev/fd/{fd}"], pass_fds=(fd,),
                          capture_output=True, text=True, timeout=TIMEOUT_SEC,
                          env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"}, check=False)
    if done.returncode != 0:
        raise KeytabError(f"klist -k: {done.stderr.strip() or done.returncode}")
    lines = done.stdout.splitlines()
    rule = next((i for i, line in enumerate(lines) if line.startswith("----")), None)
    if rule is None:
        raise KeytabError(f"klist -k printed no table: {done.stdout.strip()!r}")
    out = []
    for line in lines[rule + 1:]:
        fields = line.split()
        if not fields:
            continue
        if len(fields) != 2 or not fields[0].isdigit():
            raise KeytabError(f"klist -k printed {line!r}")
        if fields[1] not in out:
            out.append(fields[1])
    return out


def inspect(path, klist=KLIST):
    fd = open_owned(path)
    if fd is None:
        return {"exists": False, "principals": [], "host_principals": []}
    try:
        found = principals(fd, klist)
    finally:
        os.close(fd)
    return {"exists": True, "principals": found,
            "host_principals": [p for p in found if p.startswith("host/")]}


def main():
    module = AnsibleModule(argument_spec={
        "path": {"type": "path", "default": "/etc/krb5.keytab"},
    }, supports_check_mode=True)
    try:
        result = inspect(module.params["path"])
    except (KeytabError, OSError, subprocess.SubprocessError) as exc:
        module.fail_json(msg=f"krb5_keytab: {module.params['path']}: {exc}")
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()

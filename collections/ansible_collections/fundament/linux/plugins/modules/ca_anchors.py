from __future__ import annotations

DOCUMENTATION = r"""
module: ca_anchors
author: fundament
short_description: Write CA certificates as trust anchors, one certificate per file
description:
  - Writes C(<directory>/<name>-<n>.crt), mode 0644 root, one certificate per file (a bundle
    in one anchor file is skipped by C(c_rehash)), PEM rebuilt at 64 columns from each
    certificate's DER as one base64 string, and removes C(<name>-*.crt) beyond the count.
  - Each certificate is checked as base64; one string per certificate, so no bound value
    carries a line break.
  - Writes are atomic (a temporary file, then a rename); a link in place of an anchor or of
    the directory is refused.
  - With C(pending), a change first creates that marker file, which the caller removes
    once the store is rebuilt and the consumers restarted. A run interrupted between the
    anchors and the rebuild leaves the marker, and the next run rebuilds.
options:
  directory:
    description: The anchor directory.
    type: path
    required: true
  name:
    description: The anchors' file name stem.
    type: str
    required: true
  certificates:
    description: Each certificate's DER as one base64 string.
    type: list
    elements: str
    required: true
  pending:
    description: A marker file created before any change (see above).
    type: path
"""

EXAMPLES = r"""
- name: Write the realm CA as anchors
  fundament.linux.ca_anchors:
    directory: /usr/local/share/ca-certificates
    name: fundament-realm-ca
    certificates: "{{ ca_trust_certificates }}"
"""

RETURN = r"""
files:
  description: The anchor files the module keeps.
  type: list
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import os  # noqa: E402
import re  # noqa: E402
import stat  # noqa: E402
import tempfile  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

BASE64 = re.compile(r"[A-Za-z0-9+/]+={0,2}")
NAME = re.compile(r"[a-z0-9-]+")
FILE = re.compile(r"(?P<stem>.+)-(?P<n>[0-9]+)\.crt")


def check(name, certificates):
    out = []
    if not NAME.fullmatch(name):
        out.append(f"name {name!r} is not [a-z0-9-]+")
    if not certificates:
        out.append("certificates: at least one")
    for n, cert in enumerate(certificates):
        if not isinstance(cert, str) or not BASE64.fullmatch(cert):
            out.append(f"certificate {n + 1}: not one base64 string")
    return out


def pem(body):
    lines = "".join(f"{body[i:i + 64]}\n" for i in range(0, len(body), 64))
    return f"-----BEGIN CERTIFICATE-----\n{lines}-----END CERTIFICATE-----\n"


def _current(path):
    """The file's text, None when absent or not mode 0644 root; ValueError for a link or a
    non-regular file."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"{path} is a link or not a regular file")
    if stat.S_IMODE(st.st_mode) != 0o644 or st.st_uid != os.geteuid():
        return None
    with open(path, encoding="ascii", errors="replace") as handle:
        return handle.read()


def _write(directory, path, text):
    fd, temp = tempfile.mkstemp(dir=directory, prefix=".fundament-")
    try:
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(text)
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def mark(path):
    """Create the pending marker, a regular root file; a link there is refused."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    os.close(fd)


def plan(directory, name, certificates):
    """(writes {path: text}, removals [path], kept [path]); ValueError on a link."""
    try:
        mode = os.lstat(directory).st_mode
    except FileNotFoundError:
        raise ValueError(f"{directory} does not exist") from None
    if not stat.S_ISDIR(mode):
        raise ValueError(f"{directory} is a link or not a directory")
    wanted = {os.path.join(directory, f"{name}-{n + 1}.crt"): pem(cert)
              for n, cert in enumerate(certificates)}
    writes = {}
    for path, text in wanted.items():
        if _current(path) != text:
            writes[path] = text
    removals = []
    for entry in sorted(os.listdir(directory)):
        found = FILE.fullmatch(entry)
        path = os.path.join(directory, entry)
        if found and found.group("stem") == name and path not in wanted:
            if not stat.S_ISREG(os.lstat(path).st_mode):
                raise ValueError(f"{path} is a link or not a regular file")
            removals.append(path)
    return writes, removals, sorted(wanted)


def main():
    module = AnsibleModule(argument_spec={
        "directory": {"type": "path", "required": True},
        "name": {"type": "str", "required": True},
        "certificates": {"type": "list", "elements": "str", "required": True},
        "pending": {"type": "path"},
    }, supports_check_mode=True)
    p = module.params
    problems = check(p["name"], p["certificates"])
    if problems:
        module.fail_json(msg="ca_anchors: " + "; ".join(problems))
    try:
        writes, removals, kept = plan(p["directory"], p["name"], p["certificates"])
    except (ValueError, OSError) as exc:
        module.fail_json(msg=f"ca_anchors: {exc}")
    changed = bool(writes or removals)
    if changed and not module.check_mode:
        if p["pending"]:
            mark(p["pending"])
        for path, text in writes.items():
            _write(p["directory"], path, text)
        for path in removals:
            os.unlink(path)
    module.exit_json(changed=changed, files=kept, written=sorted(writes), removed=removals)


if __name__ == "__main__":
    main()

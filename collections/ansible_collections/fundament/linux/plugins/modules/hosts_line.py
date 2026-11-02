from __future__ import annotations

DOCUMENTATION = r"""
module: hosts_line
author: fundament
short_description: Map a host's names to one address in a hosts file, and only there
description:
  - Takes the names off every line of the file whose address is not C(address) (a
    cloud-init or installer C(127.0.0.1) line, C(::1), C(127.0.1.1), an installer's or a
    stale address line); a line left with an address and no name goes.
  - The first line of C(address) becomes C(address) followed by C(names), then the other
    names it carried (an alias such as a hypervisor's C(pvelocalhost) stays); later lines
    of the same address keep only their other names. Without one the line is appended.
  - Comments, blank lines and every name that is not the host's stay as they were.
  - C(address) is refused unless it is an IP address; C(loopback=false) refuses a loopback
    or unspecified one (decision 53).
  - A path that is a link is refused.
options:
  path:
    description: The hosts file.
    type: path
    default: /etc/hosts
  address:
    description: The address the names map to.
    type: str
    required: true
  names:
    description: The host's names, the FQDN first.
    type: list
    elements: str
    required: true
  loopback:
    description: Whether C(address) is the loopback line's (127.0.1.1).
    type: bool
    default: false
extends_documentation_fragment: [files]
"""

EXAMPLES = r"""
- name: Map the names to the host's address
  fundament.linux.hosts_line:
    address: 192.0.2.10
    names: [node1.example.org, node1]
"""

RETURN = r"""
removed:
  description: Each line the host's names were taken off, {line (as it was), names (the
    names taken off)}; the first line of C(address) only when it named one of them out of
    the model's order.
  type: list
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
import ipaddress  # noqa: E402
import os  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def check_address(address, loopback):
    """The address, or ValueError: an IP address; outside the loopback line never a
    loopback or unspecified one (an IPv4-mapped one included)."""
    parsed = ipaddress.ip_address(address)
    inner = getattr(parsed, "ipv4_mapped", None) or parsed
    if not loopback and (inner.is_loopback or inner.is_unspecified):
        raise ValueError(f"{address} is a loopback or unspecified address")
    return parsed


def _same(word, parsed):
    try:
        return ipaddress.ip_address(word) == parsed
    except ValueError:
        return False


def rewrite(text, address, names, loopback=False):
    """(new text, [{line, names}] for every line the host's names were taken off)."""
    parsed = check_address(address, loopback)
    wanted = {n.lower() for n in names}
    out, removed, own = [], [], False
    for line in text.splitlines(keepends=True):
        body, hash_, comment = line.rstrip("\r\n").partition("#")
        words = body.split()
        if not words:
            out.append(line)
            continue
        tail = " #" + comment if hash_ else ""
        taken = [w for w in words[1:] if w.lower() in wanted]
        kept = [w for w in words[1:] if w.lower() not in wanted]
        if _same(words[0], parsed) and not own:
            own = True
            new = " ".join([address, *names, *kept]) + tail + "\n"
            if new.rstrip("\n") != line.rstrip("\r\n") and taken:
                removed.append({"line": line.rstrip("\r\n"), "names": taken})
            out.append(new)
            continue
        if not taken:
            out.append(line)
            continue
        removed.append({"line": line.rstrip("\r\n"), "names": taken})
        if kept:
            out.append(" ".join([words[0], *kept]) + tail + "\n")
    if not own:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(" ".join([address, *names]) + "\n")
    return "".join(out), removed


def main():
    module = AnsibleModule(argument_spec={
        "path": {"type": "path", "default": "/etc/hosts"},
        "address": {"type": "str", "required": True},
        "names": {"type": "list", "elements": "str", "required": True},
        "loopback": {"type": "bool", "default": False},
    }, add_file_common_args=True, supports_check_mode=True)
    p = module.params
    path = p["path"]
    if os.path.islink(path):
        module.fail_json(msg=f"hosts_line: {path} is a link")
    if not p["names"] or any(not n or any(c.isspace() or c == "#" for c in n)
                             for n in p["names"]):
        module.fail_json(msg=f"hosts_line: names must be single words: {p['names']!r}")
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        text = ""
    try:
        new, removed = rewrite(text, p["address"], p["names"], p["loopback"])
    except ValueError as exc:
        module.fail_json(msg=f"hosts_line: {exc}")
    changed = new != text
    if changed and not module.check_mode:
        temp = path + ".fundament-new"
        with open(temp, "w", encoding="utf-8") as handle:
            handle.write(new)
        module.atomic_move(temp, path)
    file_args = module.load_file_common_arguments(p)
    changed = module.set_fs_attributes_if_different(file_args, changed)
    module.exit_json(changed=changed, removed=removed,
                     diff={"before": text, "after": new} if module._diff else {})


if __name__ == "__main__":
    main()

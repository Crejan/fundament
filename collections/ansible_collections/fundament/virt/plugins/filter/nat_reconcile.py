"""Which NAT rules the proxmox role owns, and which it must retire.

`ansible.builtin.iptables` matches on the whole rule spec, a `--comment` included, so a changed
comment appends a second rule and never removes the first. Ownership is narrow: a rule is the
role's if it carries one of the role's comment prefixes, or if it is uncommented and masquerades
a network the role manages now. Anything else on a node is whoever's put it there.
"""

import re
import shlex

OWNED_COMMENT_PREFIXES = ("fundament egress",)
FORWARD_COMMENT = "fundament forward"


def _parse(saved):
    """POSTROUTING MASQUERADE rules out of `iptables-save -t nat` output. The rule's own argument
    string is kept verbatim: `iptables -t nat -D POSTROUTING <args>` takes it back."""
    rules = []
    for line in (saved or "").splitlines():
        line = line.strip()
        if not line.startswith("-A POSTROUTING ") or "-j MASQUERADE" not in line:
            continue
        args = line[len("-A POSTROUTING "):]
        comment = re.search(r'--comment "([^"]*)"', args)
        source = re.search(r"(?:^|\s)-s (\S+)", args)
        out = re.search(r"(?:^|\s)(!\s+)?-o (\S+)", args)
        rules.append({
            "args": args,
            "comment": comment.group(1) if comment else None,
            "source": source.group(1) if source else None,
            "out_interface": ("!" if out and out.group(1) else "") + out.group(2) if out else None,
        })
    return rules


def _normalise(network):
    """A bare address is how iptables prints a /32; compare like with like."""
    return network if network is None or "/" in network else network + "/32"


def _owned(rule, managed_networks):
    if rule["comment"] is not None:
        return rule["comment"].startswith(OWNED_COMMENT_PREFIXES)
    return _normalise(rule["source"]) in {_normalise(n) for n in managed_networks}


def nat_reconcile(saved, desired, managed_networks):
    """{add, delete} so the owned rules become exactly `desired`, entries {source, out_interface,
    comment}. The caller adds first: masquerade is idempotent in effect."""
    desired = list(desired or [])
    existing = [r for r in _parse(saved) if not (r["comment"] or "").startswith(FORWARD_COMMENT)]
    owned = [r for r in existing if _owned(r, managed_networks)]

    def matches(rule, want):
        return (_normalise(rule["source"]) == _normalise(want["source"])
                and rule["out_interface"] == want["out_interface"]
                and rule["comment"] == want["comment"])

    add = [want for want in desired if not any(matches(rule, want) for rule in owned)]
    delete = [rule["args"] for rule in owned if not any(matches(rule, want) for want in desired)]
    return {"add": add, "delete": delete, "owned": len(owned), "changed": bool(add or delete)}


def forward_reconcile(saved, desired):
    """{add, delete} of the forwards, owned by their comment alone: `add` the entries with no
    DNAT rule to their target, `delete` the `<chain> <args>` of every rule of a forward no entry
    names."""
    desired = list(desired or [])
    lines = [line.strip()[len("-A "):] for line in (saved or "").splitlines()
             if line.strip().startswith("-A ") and f'--comment "{FORWARD_COMMENT}' in line]

    def wanted(line):
        return any(f'--comment "{w["comment"]}"' in line
                   and (f'--to-destination {w["to_address"]}:{w["to_port"]}' in line
                        or f'-d {w["to_address"]}/32' in line) for w in desired)

    add = [w for w in desired
           if not any(f'--to-destination {w["to_address"]}:{w["to_port"]}' in line
                      and f'-d {w["address"]}/32' in line and f'--dport {w["port"]}' in line
                      for line in lines)]
    return {"add": add, "delete": [line for line in lines if not wanted(line)]}


def iptables_argv(rule):
    """A saved rule's `<chain> <args>` as the words `iptables -D` takes: a comment is quoted."""
    return shlex.split(rule)


class FilterModule:
    def filters(self):
        return {"nat_reconcile": nat_reconcile, "forward_reconcile": forward_reconcile,
                "iptables_argv": iptables_argv}

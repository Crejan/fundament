"""Which POSTROUTING masquerade rules a role owns, and which it must retire.

`ansible.builtin.iptables` matches on the whole rule spec, and a `--comment` is part of it. So
the day a comment's text changed, the module could not recognise the rule it had written before,
appended a second one, and `state: present` never removed what it superseded.

The comment is worth keeping: `iptables -t nat -L` is where an operator looks. So the fix is not
to freeze the text but to reconcile against it.

Ownership is deliberately narrow. A rule is the role's if it carries one of the comment texts the
role has ever written, or if it is uncommented and masquerades a network the role currently
manages. Anything else on a hypervisor belongs to whoever put it there and is never touched.
"""

import re

# The comment texts the role writes, by prefix; a variable half may follow. A rule carrying
# one of these is the role's whatever its source says, which retires a rule for a range it no
# longer manages.
OWNED_COMMENT_PREFIXES = ("wan-uplink egress", "backend-bridge egress",
                          "wifi-uplink egress")


def _parse(saved):
    """POSTROUTING MASQUERADE rules out of `iptables-save -t nat` output.

    The rule's own argument string is kept verbatim, because that is what
    `iptables -t nat -D POSTROUTING <args>` takes back. Rebuilding it from
    parsed parts would have to re-derive `! -o vmbr10` and the quoting, and a
    delete that does not match exactly silently removes nothing.
    """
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
    # Uncommented: ours only if it masquerades a network we manage right now.
    # This is what retires the rule written before the comments existed, and
    # it is the narrowest claim that still catches it - a hand-written rule for
    # one of these ranges would be doing this role's job by hand.
    return _normalise(rule["source"]) in {_normalise(n) for n in managed_networks}


def nat_reconcile(saved, desired, managed_networks):
    """{add, delete} so the owned rules become exactly `desired`.

    `desired` entries are {source, out_interface, comment}. Adds come first
    when the caller applies them: MASQUERADE is idempotent in effect, so
    adding before deleting leaves no window in which the traffic this host is
    carrying has no rule at all.
    """
    desired = list(desired or [])
    existing = _parse(saved)
    owned = [r for r in existing if _owned(r, managed_networks)]

    def matches(rule, want):
        return (_normalise(rule["source"]) == _normalise(want["source"])
                and rule["out_interface"] == want["out_interface"]
                and rule["comment"] == want["comment"])

    add = [want for want in desired
           if not any(matches(rule, want) for rule in owned)]
    delete = [rule["args"] for rule in owned
              if not any(matches(rule, want) for want in desired)]
    return {"add": add, "delete": delete,
            "owned": len(owned), "changed": bool(add or delete)}


class FilterModule:
    def filters(self):
        return {"nat_reconcile": nat_reconcile}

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


def _holds(line, *words):
    return all(re.search(re.escape(word) + r"(\s|$)", line) for word in words)


def _is_dnat(line, want):
    """The entry's DNAT rule, every field: a changed source or port is another rule."""
    source = re.search(r"(?:^|\s)-s (\S+)", line)
    return _normalise(source.group(1) if source else None) == _normalise(
        want.get("source") or None) and _holds(
        line, f'--comment "{want["comment"]}"', f'-d {want["address"]}/32',
        f'--dport {want["port"]}', f'--to-destination {want["to_address"]}:{want["to_port"]}')


def _is_return(line, want):
    """The masquerade that makes the target answer through this host."""
    return _holds(line, f'--comment "{want["comment"]}"', f'-d {want["to_address"]}/32',
                  f'--dport {want["to_port"]}')


def forward_reconcile(saved, desired):
    """{add, delete} of the forwards, owned by their comment alone: `add` the entries, one per
    source, with no such DNAT rule, `delete` the `<chain> <args>` of every rule no entry names,
    so a forward that left the model, changed its source or port or is no longer translated
    (`translate`: its masquerade of the reply) leaves the node."""
    desired = list(desired or [])
    lines = [line.strip()[len("-A "):] for line in (saved or "").splitlines()
             if line.strip().startswith("-A ") and f'--comment "{FORWARD_COMMENT}' in line]
    add = [w for w in desired if not any(_is_dnat(line, w) for line in lines)]
    return {"add": add, "delete": [line for line in lines if not any(
        _is_dnat(line, w) or (w.get("translate") and _is_return(line, w))
        for w in desired)]}


def nat_persisted(live, rules_file):
    """Whether the rule file holds the nat table's rules exactly as `iptables-save -t nat` (`live`)
    prints them: the boot restore then brings back what runs now. Counters and comments of the
    tool's header are no rule."""
    def rules(text, table):
        found, inside = [], False
        for line in (text or "").splitlines():
            line = line.strip()
            if line.startswith("*"):
                inside = line == f"*{table}"
            elif inside and line.startswith("-A "):
                found.append(line)
        return found
    return rules(live, "nat") == rules(rules_file, "nat")


def iptables_argv(rule):
    """A saved rule's `<chain> <args>` as the words `iptables -D` takes: a comment is quoted."""
    return shlex.split(rule)


class FilterModule:
    def filters(self):
        return {"nat_reconcile": nat_reconcile, "forward_reconcile": forward_reconcile,
                "iptables_argv": iptables_argv, "nat_persisted": nat_persisted}

"""A reconciled forward from a host's address to a guest's sshd.

A port on the host's address is DNATed to the guest's sshd, for a named list of sources and for
nobody else, and the connection is SNATed to the address the host itself holds on the guest's
segment. The guest then sees a neighbour its firewall already admits and answers on the link, so
the reply never meets a router between them.

It is an exception that exists only while the host stands where it is declared. The rules are
therefore reconciled, not appended: an empty `desired` retires every one of them.

Ownership is the comment text alone. Nothing uncommented is ever claimed.
"""

import ipaddress
import shlex

OWNED_COMMENT = "fundament guest forward"
# (table, chain) pairs this module ever writes into; nothing else is read.
CHAINS = (("nat", "PREROUTING"), ("nat", "POSTROUTING"), ("filter", "INPUT"))


def _net(value):
    """A network or address as iptables-save prints it: always with a length."""
    return str(ipaddress.ip_network(str(value).strip(), strict=False))


def _host(value):
    """The address of `a.b.c.d` or `a.b.c.d/len`, without the length."""
    return str(ipaddress.ip_interface(str(value).strip()).ip)


def gate_forward_rules(spec):
    """The rules of one forward, each {table, chain, args}, args as tokens in
    iptables-save's own order so a converged host compares equal.

    `spec`: listen_address, listen_interface, listen_port, sources,
    target_address, target_port, target_interface, snat_address. An empty
    spec, or one without sources, is no forward at all.
    """
    if not spec or not spec.get("sources"):
        return []
    listen = _host(spec["listen_address"]) + "/32"
    target = _host(spec["target_address"])
    port, target_port = str(spec["listen_port"]), str(spec["target_port"])
    tag = ["-m", "comment", "--comment", OWNED_COMMENT]
    rules = [
        # One per admitted source: a packet from anywhere else is not rewritten
        # and reaches INPUT, where the rule below refuses it.
        {"table": "nat", "chain": "PREROUTING",
         "args": ["-s", _net(source), "-d", listen, "-i", spec["listen_interface"],
                  "-p", "tcp", "-m", "tcp", "--dport", port] + tag
                 + ["-j", "DNAT", "--to-destination", f"{target}:{target_port}"]}
        for source in spec["sources"]
    ]
    # ctstate DNAT: only what the rules above rewrote. The host's own sessions
    # to the twin, and the segment's, keep their addresses.
    rules.append(
        {"table": "nat", "chain": "POSTROUTING",
         "args": ["-d", target + "/32", "-o", spec["target_interface"],
                  "-p", "tcp", "-m", "tcp", "--dport", target_port,
                  "-m", "conntrack", "--ctstate", "DNAT"] + tag
                 + ["-j", "SNAT", "--to-source", _host(spec["snat_address"])]})
    # On every interface: nothing on this host listens there, and a listener
    # that appeared later must not become the bastion's port for the others.
    rules.append(
        {"table": "filter", "chain": "INPUT",
         "args": ["-p", "tcp", "-m", "tcp", "--dport", port] + tag
                 + ["-j", "REJECT", "--reject-with", "tcp-reset"]})
    return rules


def _parse(saved):
    """Every rule in the chains above, out of a whole `iptables-save`."""
    rules, table = [], None
    for line in (saved or "").splitlines():
        line = line.strip()
        if line.startswith("*"):
            table = line[1:]
            continue
        if not line.startswith("-A "):
            continue
        tokens = shlex.split(line)
        if (table, tokens[1]) in CHAINS:
            rules.append({"table": table, "chain": tokens[1], "args": tokens[2:]})
    return rules


def _owned(rule):
    args = rule["args"]
    return any(args[i] == "--comment" and args[i + 1] == OWNED_COMMENT
               for i in range(len(args) - 1))


def gate_forward_reconcile(saved, desired):
    """{add, delete} so the owned rules become exactly `desired`.

    The caller adds before it deletes: a changed source list or port then
    never leaves a connection in progress without its SNAT.
    """
    desired = list(desired or [])
    owned = [rule for rule in _parse(saved) if _owned(rule)]
    add = [want for want in desired if want not in owned]
    delete = [rule for rule in owned if rule not in desired]
    return {"add": add, "delete": delete,
            "owned": len(owned), "changed": bool(add or delete)}


class FilterModule:
    def filters(self):
        return {"gate_forward_rules": gate_forward_rules,
                "gate_forward_reconcile": gate_forward_reconcile}

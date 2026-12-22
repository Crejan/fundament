"""The cloud hub's filter tables: what the model states, and what a converge does to reach it.

The role owns one chain per hook and family (`fundament-hub-in`, `fundament-hub-fwd`; the two
families are two tables, so one name serves both). Each is emptied and refilled from the bound
inputs in one `iptables-restore --noflush` commit, with the policies of the built-in chains and one
jump to each chain; the commit holds the ssh accept over the tunnel with the policy that drops, so
no moment exists in which the host is shut and the way in is not open. What stood in the
built-in chains before this form (rules added one by one, never deleted) is retired after the
commit, one `-D` per rule with the spec `iptables-save` prints, except what a keep list names: the
jump to the role's own chains, the fallback door's tagged rule, a jump to a chain of another writer,
a rule on a container runtime's interface. A built-in chain is never flushed.

Rules are rendered as `iptables-save` prints them and compared as tokens, so a run that finds the
table as it renders it changes nothing.
"""

from __future__ import annotations

import ipaddress
import re
import shlex

from ansible.errors import AnsibleFilterError

IN, FWD = "fundament-hub-in", "fundament-hub-fwd"
OWN = {"INPUT": IN, "FORWARD": FWD}

# What `ip6tables-save` prints for the ICMPv6 types a host needs to keep its address and route.
ICMP6 = {"destination-unreachable": 1, "packet-too-big": 2, "time-exceeded": 3,
         "parameter-problem": 4, "router-advertisement": 134, "neighbour-solicitation": 135,
         "neighbour-advertisement": 136}

# The interfaces a container runtime keeps its own rules on: Docker's default bridge and the
# user-defined ones it names br-<12 hex>. Incus keeps its rules in its own nftables table.
RUNTIME_INTERFACE = re.compile(r"^(docker0|br-[0-9a-f]{12})$")

_CHAIN = re.compile(r"^:(\S+) (\S+)")


def _net(prefix, flag):
    """`-s`/`-d` the way `iptables-save` prints them: a bare address is a /32, host bits are masked,
    and a prefix of length 0 is no match."""
    net = ipaddress.ip_network(str(prefix), strict=False)
    return [] if net.prefixlen == 0 else [flag, str(net)]


def _quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _rule(chain, target, *, src=None, dst=None, iif=None, oif=None, not_oif=None, proto=None,
          sport=None, dport=None, ctstate=False, icmp6=None, policy=False, comment=None):
    """One `-A` line in the order `iptables-save` prints it: addresses, interfaces, protocol and its
    match, then the other matches, then the target."""
    parts = ["-A", chain]
    parts += _net(src, "-s") if src else []
    parts += _net(dst, "-d") if dst else []
    parts += ["-i", iif] if iif else []
    parts += ["-o", oif] if oif else []
    parts += ["!", "-o", not_oif] if not_oif else []
    parts += ["-p", proto] if proto else []
    if icmp6 is not None:
        parts += ["-m", "icmp6", "--icmpv6-type", str(icmp6)]
    if sport is not None or dport is not None:
        parts += ["-m", proto]
        parts += ["--sport", str(sport)] if sport is not None else []
        parts += ["--dport", str(dport)] if dport is not None else []
    if ctstate:
        parts += ["-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED"]
    if policy:
        parts += ["-m", "policy", "--dir", "in", "--pol", "ipsec", "--mode", "tunnel"]
    if comment is not None:
        parts += ["-m", "comment", "--comment", _quote(comment)]
    return " ".join(parts + ["-j", target])


def _tokens(line):
    return tuple(shlex.split(line))


def hub_firewall_rules(hub):
    """{v4, v6}: per family the tool, the policies of the built-in chains and the rules of the
    role's chains, from the role's inputs (`hub`, a dict of them without the prefix). The input
    chain is refused where it holds no accept for ssh over the tunnel, before anything is
    committed."""
    i4, f4 = [], []
    ssh_if, ssh_port = hub["ssh_interface"], hub["ssh_port"]
    input_rules = i4.append

    input_rules(_rule(IN, "ACCEPT", iif="lo"))
    input_rules(_rule(IN, "ACCEPT", ctstate=True))
    # A rule with no interface would admit ssh on every interface: the tunnel's is the only one.
    if ssh_if:
        input_rules(_rule(IN, "ACCEPT", iif=ssh_if, proto="tcp", dport=ssh_port))
    for row in hub["management"]:
        for source in row["from"]:
            input_rules(_rule(IN, "ACCEPT", src=source, iif=ssh_if, proto=row["proto"],
                              dport=row["port"]))
    for port in hub["wg_ports"]:
        input_rules(_rule(IN, "ACCEPT", proto="udp", dport=port))
    for row in hub["listeners"]:
        for source in row["from"]:
            input_rules(_rule(IN, "ACCEPT", src=source, proto=row["proto"], dport=row.get("port")))
    # What a pool's flows allow on the host: the policy match, "came out of an ESP tunnel", is what
    # tells a pool's decrypted traffic from the same address forged from outside. Ahead of the
    # metrics port's drop, where a pool's scrape has to pass.
    for row in hub["pool_flows"]:
        for source in row["from"]:
            for dest in row["to"]:
                input_rules(_rule(IN, "ACCEPT", src=source, dst=dest, proto=row.get("proto"),
                                  dport=row.get("port"), policy=True, comment=row["flow"]))
    for source in hub["metrics_sources"]:
        input_rules(_rule(IN, "ACCEPT", src=source, proto="tcp", dport=hub["metrics_port"]))
    input_rules(_rule(IN, "DROP", proto="tcp", dport=hub["metrics_port"]))
    for row in hub["resolver"]:
        for source in row["from"]:
            input_rules(_rule(IN, "ACCEPT", src=source, dst=row["to"], iif=row["interface"],
                              proto=row["proto"], dport=row["port"]))
    if hub["guest_bridge"]:
        for proto, port in (("udp", 67), ("udp", 53), ("tcp", 53)):
            input_rules(_rule(IN, "ACCEPT", iif=hub["guest_bridge"], proto=proto, dport=port))
    input_rules(_rule(IN, "ACCEPT", proto="icmp"))

    f4.append(_rule(FWD, "ACCEPT", ctstate=True))
    for row in hub["forward_allow"]:
        for source in row["from"]:
            f4.append(_rule(FWD, "ACCEPT", src=source, dst=row["dest"]))
    for source in hub["admin_sources"]:
        f4.append(_rule(FWD, "ACCEPT", src=source, dst=hub["spoke_subnet"]))
    f4.append(_rule(FWD, "DROP", src=hub["spoke_subnet"]))
    # Behind the established and the declared paths: what the host's NAT does not translate.
    for row in hub["guest_egress"]:
        f4.append(_rule(FWD, "DROP", src=row["source"], not_oif=row["out_interface"]))

    # IPv6 is dropped, not served: what a host needs to keep its address and route, nothing else.
    i6 = [_rule(IN, "ACCEPT", iif="lo"), _rule(IN, "ACCEPT", ctstate=True)]
    i6 += [_rule(IN, "ACCEPT", proto="ipv6-icmp", icmp6=number) for number in ICMP6.values()]
    # A provider that hands the address out by DHCPv6 answers from a link-local address to the
    # client's port; conntrack does not match a reply to a multicast request.
    i6.append(_rule(IN, "ACCEPT", src="fe80::/10", dst="fe80::/10", proto="udp", sport=547,
                    dport=546))

    ssh = _rule(IN, "ACCEPT", iif=ssh_if, proto="tcp", dport=ssh_port) if ssh_if else None
    if ssh is None or ssh not in i4:
        raise AnsibleFilterError(
            "the rendered input chain holds no accept for ssh over the tunnel interface: "
            f"cloud_hub_firewall_ssh_interface is {ssh_if!r}. Nothing is committed; the default "
            "drop of a host with no console would shut the way in")
    return {"v4": {"tool": "iptables", "policy": {"INPUT": "DROP", "FORWARD": "ACCEPT"},
                   "chains": {"INPUT": i4, "FORWARD": f4}},
            "v6": {"tool": "ip6tables", "policy": {"INPUT": "DROP", "FORWARD": "DROP"},
                   "chains": {"INPUT": i6, "FORWARD": []}}}


def _parse(saved):
    """The filter table of `iptables-save`: policies, the chains it declares and the `-A` lines of
    each chain, comments and counters aside."""
    policy, declared, rules = {}, set(), {}
    inside = False
    for line in (saved or "").splitlines():
        line = line.strip()
        if line.startswith("*"):
            inside = line == "*filter"
        elif inside and (chain := _CHAIN.match(line)):
            declared.add(chain.group(1))
            policy[chain.group(1)] = chain.group(2)
        elif inside and line.startswith("-A "):
            rules.setdefault(line.split()[1], []).append(line)
    return policy, declared, rules


def _kept(line, declared, door):
    """Whether a rule of a built-in chain stays: the jump to the role's own chains, the fallback
    door's tagged rule, a jump to a chain of another writer, a rule on a container runtime's
    interface."""
    words = shlex.split(line)
    target = words[words.index("-j") + 1] if "-j" in words else None
    if target in OWN.values():
        return True
    if door and "--comment" in words and words[words.index("--comment") + 1] == door:
        return True
    if target in declared:
        return True
    return any(word in ("-i", "-o") and RUNTIME_INTERFACE.match(words[n + 1])
               for n, word in enumerate(words[:-1]))


def hub_firewall_plan(saved, family, door=""):
    """What a converge does to one family's filter table, read as `saved`: {changed, restore,
    commit, add, remove, retire}. `family` is one of `hub_firewall_rules`' and `door` the comment
    the fallback door's rule carries.

    `restore` is the input of `iptables-restore --noflush`, empty where the chains, the jumps and
    the policies are already as rendered. `retire` lists the rules of the built-in chains outside
    the keep list, each {chain, args, line}, for the `-D` after the commit. `commit` is what the
    restore does, in words, one line per step, for a dry run."""
    policy, declared, rules = _parse(saved)
    tool = family["tool"]
    add, remove, report = [], [], []
    differs = False
    head = ["*filter"] + [f":{chain} {family['policy'][chain]} [0:0]" for chain in OWN]
    body, tail = [], []
    for chain, own in OWN.items():
        want = family["chains"][chain]
        have = rules.get(own, [])
        want_t, have_t = [_tokens(x) for x in want], [_tokens(x) for x in have]
        add += [x for x, t in zip(want, want_t, strict=True) if t not in have_t]
        remove += [x for x, t in zip(have, have_t, strict=True) if t not in want_t]
        differs = differs or want_t != have_t or own not in declared
        body += [f":{own} - [0:0]", f"-F {own}", *want]
        jumps = [x for x in rules.get(chain, []) if _tokens(x) == ("-A", chain, "-j", own)]
        if not jumps:
            tail.append(f"-I {chain} 1 -j {own}")
            report.append(f"jump {chain} -> {own}, first")
        elif len(jumps) > 1:
            tail += [f"-D {chain} -j {own}"] * (len(jumps) - 1)
            report.append(f"{len(jumps) - 1} surplus jump(s) {chain} -> {own} removed")
        differs = differs or len(jumps) != 1
        if policy.get(chain) != family["policy"][chain]:
            differs = True
            report.append(f"policy {chain}: {policy.get(chain, 'none')} -> "
                          f"{family['policy'][chain]}")
    retire = []
    for chain in OWN:
        for line in rules.get(chain, []):
            if not _kept(line, declared, door):
                retire.append({"chain": chain, "args": shlex.split(line)[2:], "line": line})
    commit = [f"{tool}-restore: {step}" for step in (
        [f"add {x}" for x in add] + [f"drop {x}" for x in remove] + report)]
    restore = "\n".join([*head, *body, *tail, "COMMIT", ""]) if differs else ""
    return {"changed": bool(differs or retire), "restore": restore, "commit": commit,
            "add": add, "remove": remove, "retire": retire}


class FilterModule:
    def filters(self):
        return {"hub_firewall_rules": hub_firewall_rules, "hub_firewall_plan": hub_firewall_plan}

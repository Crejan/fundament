"""The source limit of a forward an Incus proxy device takes (nat=true).

Incus writes the device as a DNAT in its own nftables table, at the prerouting hook with
priority -100 (its xtables driver: the nat table's PREROUTING), and takes no source match. The
mangle table's PREROUTING, priority -150, sees the packet first with its original destination,
so a DROP there holds whatever Incus writes. The chain is the role's alone and rebuilt whole:
a forward or source that left the model leaves the host.
"""

CHAIN = "fundament-forward"
JUMP = f"-A PREROUTING -j {CHAIN}"


def forward_limit_rules(limits):
    """The chain's rules as `iptables-save -t mangle` prints them: per forward one RETURN per
    source, then the DROP of everyone else."""
    lines = []
    for row in limits or []:
        match = (f"-d {row['address']}/32 -p {row['proto']} -m {row['proto']} "
                 f"--dport {row['port']}")
        lines += [f"-A {CHAIN} -s {source} {match} -j RETURN" for source in row["sources"]]
        lines.append(f"-A {CHAIN} {match} -j DROP")
    return lines


def forward_limit_plan(saved, rules):
    """{current, jumps, changed}: the chain as it stands, how often PREROUTING jumps to it, and
    whether the chain differs from `rules`, a jump is surplus or, with rules, none is there."""
    lines = [line.strip() for line in (saved or "").splitlines()]
    current = [line for line in lines if line.startswith(f"-A {CHAIN} ")]
    jumps = lines.count(JUMP)
    return {"current": current, "jumps": jumps,
            "changed": current != list(rules or []) or jumps > 1 or bool(rules and not jumps)}


def forward_limit_restore(rules, jumps):
    """The input of `iptables-restore --noflush`: the chain emptied and refilled in one commit,
    and one jump to it: inserted first where PREROUTING has none, the surplus deleted."""
    head = ["*mangle", f":{CHAIN} - [0:0]", f"-F {CHAIN}"]
    entry = ([f"-D PREROUTING -j {CHAIN}"] * (jumps - 1) if jumps
             else [f"-I PREROUTING 1 -j {CHAIN}"])
    return "\n".join([*head, *entry, *(rules or []), "COMMIT", ""])


class FilterModule:
    def filters(self):
        return {"forward_limit_rules": forward_limit_rules,
                "forward_limit_plan": forward_limit_plan,
                "forward_limit_restore": forward_limit_restore}

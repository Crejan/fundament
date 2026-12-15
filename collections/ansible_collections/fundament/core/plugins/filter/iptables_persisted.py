"""Whether the rule file the boot restores holds what runs now.

Two roles save the one rule file of a cloud hub (`netfilter-persistent save` writes the whole
ruleset): the hub's firewall when its filter table is not what the file holds, the Proxmox role when
its nat table is not. Each asks this one question of its own table, so whichever runs last, and
whichever of them changed something, the file ends up holding the live ruleset, the default drop
with it.
"""

from __future__ import annotations

import re

# `:INPUT DROP [0:0]`: the counters change with every packet and are no part of the rules.
_CHAIN = re.compile(r"^:(\S+) (\S+)")


def _table(text, table):
    """The chains' policies and the rules of one table of `iptables-save` output, in file order.
    Comments (the tool's header and footer) and counters are no rule."""
    found, inside = [], False
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("*"):
            inside = line == f"*{table}"
        elif inside and (chain := _CHAIN.match(line)):
            found.append(f"{chain.group(1)} {chain.group(2)}")
        elif inside and line.startswith("-A "):
            found.append(line)
    return found


def iptables_persisted(live, rules_file, table="filter"):
    """Whether `rules_file` holds `table` exactly as `live` (the output of `iptables-save` or
    `ip6tables-save`) prints it, policies included: the boot restore then brings back what runs
    now. An empty or missing file holds nothing, and a table with no rule at all in either is
    the same as none."""
    return _table(live, table) == _table(rules_file, table)


class FilterModule:
    def filters(self):
        return {"iptables_persisted": iptables_persisted}

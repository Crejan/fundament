"""The property strings of a guest's `pct` and `incus` arguments, from the model's rows."""

import re


def pct_net(nic):
    """`pct --netN`: name, bridge, MAC, address, and the gateway where it carries the default;
    `firewall=1` where the node writes the guest's outbound fence."""
    parts = [f"name={nic['interface']}", f"bridge={nic['bridge']}", f"hwaddr={nic['mac']}",
             f"ip={nic['cidr']}"]
    if nic.get("firewall"):
        parts.append("firewall=1")
    if nic.get("gateway"):
        parts.append(f"gw={nic['gateway']}")
    if nic.get("cidr6"):
        parts.append(f"ip6={nic['cidr6']}")
        if nic.get("gateway6"):
            parts.append(f"gw6={nic['gateway6']}")
    return ",".join(parts)


# The first line of a guest firewall file the node writes (proxmox_firewall's guest.fw.j2).
PRODUCT_FILE = "# fundament.virt.proxmox_firewall "


def fw_file_owner(text):
    """Whose a guest firewall file is, by its first line: `none` for a file that is not there
    (`text` None), `product` for the node role's, `foreign` for any other."""
    if text is None:
        return "none"
    return "product" if text.startswith(PRODUCT_FILE) else "foreign"


def fw_nic(nic, live_markers, owner):
    """The NIC row with the firewall flag the guest role sets: the model's where the node role's
    file is or is to be written, off where that file is there and the model no longer fences,
    and as the node holds it (`live_markers`, the markers of the live net line) everywhere
    else: a guest the site does not fence keeps a flag set by hand, and a flag stays unset
    while a file the product did not write stands, which it would bring to life."""
    live = "firewall=1" in live_markers
    if nic.get("firewall"):
        flag = live if owner == "foreign" else True
    else:
        flag = False if owner == "product" else live
    return {**nic, "firewall": flag}


def lxc_idmap(row):
    return f"lxc.idmap: {row['type'][0]} {row['inside']} {row['outside']} {row['count']}"


# The block every unprivileged guest of a node has from /etc/subuid and /etc/subgid without a
# line of the product's (root's, from pve-container's install), the map pve-container gives a
# guest whose config holds no `lxc.idmap` line at all, and the ids a template's files are owned
# under at `pct create`.
NODE_BLOCK = (100000, 65536)
PVE_BASE = (("u", 0, *NODE_BLOCK), ("g", 0, *NODE_BLOCK))
_IDMAP_LINE = re.compile(r"lxc\.idmap:\s*([ug])\s+(\d+)\s+(\d+)\s+(\d+)\s*")


def _live_idmap(config):
    """The `lxc.idmap` lines of a guest's config as `pct config` prints it (the current one, no
    snapshot's), each with its row, or None for a line that does not parse."""
    out = []
    for line in config.splitlines():
        if line.startswith("lxc.idmap"):
            found = _IDMAP_LINE.fullmatch(line)
            out.append((line, (found[1], *map(int, found.groups()[1:])) if found else None))
    return out


def lxc_idmap_stale(config, rows):
    """The `lxc.idmap` lines of a guest's config that no row of the model states: they stay in
    the config otherwise, and a changed row would overlap its old line."""
    wanted = {(r["type"][0], r["inside"], r["outside"], r["count"]) for r in rows}
    return [line for line, row in _live_idmap(config) if row not in wanted]


def lxc_idmap_base(rows):
    """The base of the model's map: its rows that start inside 0-65535, as the config writes
    them; pve-container's where the model states no row."""
    stated = [(r["type"][0], r["inside"], r["outside"], r["count"]) for r in rows]
    base = [r for r in stated if r[1] < 65536] if stated else list(PVE_BASE)
    return sorted(" ".join(map(str, r)) for r in base)


def lxc_idmap_live_base(config):
    """The same of a guest's config: its `lxc.idmap` lines that start inside 0-65535, or
    pve-container's where it holds none (an empty text is a guest not created yet)."""
    stated = [row for _, row in _live_idmap(config) if row]
    base = [r for r in stated if r[1] < 65536] if stated else list(PVE_BASE)
    return sorted(" ".join(map(str, r)) for r in base)


def lxc_subid_lines(guests, kind):
    """Root's delegation lines (`root:<first>:<count>`) for the outside ranges of the guests'
    `kind` ("uid" or "gid") id map rows that the node's default block does not hold."""
    first, size = NODE_BLOCK
    held = {(r["outside"], r["count"]) for g in guests.values() for r in g.get("idmap") or []
            if r["type"] == kind}
    return [f"root:{start}:{count}" for start, count in sorted(held)
            if not (first <= start and start + count <= first + size)]


def ufw_rule(row):
    """One `ufw` command of a guest's rule set; a rule without a port or a protocol leaves the
    word out, because `ufw` refuses an empty one."""
    out = f"ufw {row['rule']} from {row['from']}"
    if row.get("port"):
        out += f" to any port {row['port']}"
    if row.get("proto"):
        out += f" proto {row['proto']}"
    return out


def qm_net(nic):
    return (f"virtio,bridge={nic['bridge']},macaddr={nic['mac']}"
            + (",firewall=1" if nic.get("firewall") else ""))


def seed_interface(nic):
    """A netplan entry of the seed: address and prefix, the gateway where it carries the default."""
    address, _, prefix = nic["cidr"].partition("/")
    out = {"ipaddr": address, "subnet": prefix}
    if nic.get("gateway"):
        out["gateway4"] = nic["gateway"]
    return out


class FilterModule:
    def filters(self):
        return {"pct_net": pct_net, "lxc_idmap": lxc_idmap,
                "lxc_idmap_stale": lxc_idmap_stale, "lxc_idmap_base": lxc_idmap_base,
                "lxc_idmap_live_base": lxc_idmap_live_base, "lxc_subid_lines": lxc_subid_lines,
                "ufw_rule": ufw_rule, "qm_net": qm_net,
                "seed_interface": seed_interface, "fw_file_owner": fw_file_owner,
                "fw_nic": fw_nic}

"""The property strings of a guest's `pct` and `incus` arguments, from the model's rows."""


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
        return {"pct_net": pct_net, "lxc_idmap": lxc_idmap, "ufw_rule": ufw_rule, "qm_net": qm_net,
                "seed_interface": seed_interface, "fw_file_owner": fw_file_owner,
                "fw_nic": fw_nic}

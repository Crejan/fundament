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
                "seed_interface": seed_interface}

"""What network_interfaces reads out of its netplan: what is networkd's, and which of the netplan
files NetworkManager saved stay a user's."""

import base64

import yaml
from ansible.errors import AnsibleFilterError


def netplan_networkd(plan):
    """The definitions of the netplan `plan` that are networkd's, the uplink and a bond uplink's
    members: name -> the units netplan writes for it."""
    units = {}
    for kind, suffixes in (("ethernets", ("network",)), ("bonds", ("netdev", "network"))):
        for name, definition in plan.get(kind, {}).items():
            if definition.get("renderer") == "networkd":
                units[name] = [f"10-netplan-{name}.{suffix}" for suffix in suffixes]
    return units


def netplan_users(saved, plan):
    """The paths, of the slurp results `saved`, whose definitions touch no port of the netplan
    `plan`, neither by the definition's name, which would merge into the port's stanza, nor by
    the name it matches, and put nothing on top of what is networkd's: a child device there, or
    a peer or member of that name."""
    ports = {*plan.get("ethernets", {}), *plan.get("bonds", {})}
    fixed = set(netplan_networkd(plan))
    paths = []
    for result in saved:
        path = result["item"]
        try:
            network = yaml.safe_load(base64.b64decode(result["content"]))["network"]
            named, under = set(), set()
            for section in network.values():
                if isinstance(section, dict):
                    for name, definition in section.items():
                        named |= {name, definition.get("match", {}).get("name")}
                        under |= {definition.get("link"), definition.get("peer"),
                                  *definition.get("interfaces", ())}
        except (yaml.YAMLError, AttributeError, KeyError, TypeError):
            # The parser's message quotes the file, which may hold a Wi-Fi key.
            raise AnsibleFilterError(f"{path} is no netplan file") from None
        if not (named & ports or under & fixed):
            paths.append(path)
    return paths


class FilterModule:
    def filters(self):
        return {"netplan_networkd": netplan_networkd, "netplan_users": netplan_users}

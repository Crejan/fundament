"""Which of the netplan files NetworkManager saved stay a user's."""

import base64

import yaml
from ansible.errors import AnsibleFilterError


def netplan_users(saved, plan):
    """The paths, of the slurp results `saved`, whose definitions touch no port of the netplan
    `plan`, neither by the definition's name, which would merge into the port's stanza, nor by
    the name it matches."""
    ports = {*plan.get("ethernets", {}), *plan.get("bonds", {})}
    paths = []
    for result in saved:
        path = result["item"]
        try:
            network = yaml.safe_load(base64.b64decode(result["content"]))["network"]
            named = set()
            for section in network.values():
                if isinstance(section, dict):
                    for name, definition in section.items():
                        named |= {name, definition.get("match", {}).get("name")}
        except (yaml.YAMLError, AttributeError, KeyError, TypeError):
            # The parser's message quotes the file, which may hold a Wi-Fi key.
            raise AnsibleFilterError(f"{path} is no netplan file") from None
        if not named & ports:
            paths.append(path)
    return paths


class FilterModule:
    def filters(self):
        return {"netplan_users": netplan_users}

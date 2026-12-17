from __future__ import annotations

DOCUMENTATION = r"""
name: site
author: fundament
short_description: The site model as the inventory
description:
  - Loads the site model and renders C(fundament_model.inventory.inventory(site)) as hosts,
    groups and variables, plus C(fundament_site_dir), the absolute site directory, and, empty,
    the groups the product's playbooks fill at run time. Nothing else, no SSH option and no
    secret value (a secret is a lazy lookup expression).
  - The source is a file named C(*.fundament.yml) that the converge runner writes per run.
  - Refused, before any host is added, are a relative or non-real C(site) (a relative
    path follows the working directory), a C(host_vars/) or C(group_vars/) directory beside
    the source (their values would outrank the projection), and a second source in one
    run (two sources merge hosts of one name).
  - A model error fails the parse with every problem at once.
  - Every value is plain data, untrusted as a template, except the secret lookups the
    projection itself recorded (C(Inventory.lookups)), trusted by key and by exact value;
    a recorded lookup whose value differs fails the parse. A param of any shape stays data.
  - Also refused, before any host is added, are a host named like the implicit localhost,
    a loopback or unspecified C(ansible_host), any key with a leading underscore, any magic
    name, any C(ansible_*) the projection does not write and an unrecorded become password.
options:
  plugin:
    description: The plugin's name.
    required: true
    choices: [fundament.core.site]
  site:
    description: The site directory, absolute and its own real path.
    required: true
    type: str
  as_of:
    description: The time of the site commit the run pins, UTC to the second; the bindings
      read it as C(Site.as_of). Absent outside a converge.
    type: str
  ways:
    description: The ways the runner chose for hosts with more than one (the tunnel, the
      public side, through a gateway), applied to the projection
      (C(fundament_model.inventory.rerouted)). Absent where it chose none.
    type: dict
"""

EXAMPLES = r"""
# <run>/site.fundament.yml
plugin: fundament.core.site
site: /home/op/sites/example
"""

import os  # noqa: E402
from collections.abc import Iterator  # noqa: E402

from ansible.errors import AnsibleParserError  # noqa: E402
from ansible.plugins.inventory import BaseInventoryPlugin  # noqa: E402
from ansible.template import trust_as_template  # noqa: E402

SUFFIX = ".fundament.yml"
SITE_VAR = "fundament_site_dir"
# The source this controller process loaded: a second one in the same run is refused.
_LOADED: dict[str, str] = {}


def connection_refusal(key: str, value: object, recorded: dict[str, str]) -> str | None:
    """Why a host variable the projection wrote may not reach Ansible, or None. The
    writer's own check (decision 46 ruling 2, decision 48 ruling 4): Ansible's ssh plugin
    writes ansible_user into `-o User="..."` unescaped and ansible_host as the destination,
    whatever the load checked. Refused: every `_` key (ansible-core honours `_ansible_*`
    debug and coverage variables), every magic name, every ansible_* the projection does
    not write, a loopback or unspecified address, and a become password that is not the
    lookup the projection recorded."""
    from fundament_model._check import LOGIN
    from fundament_model.inventory import (
        PCT_CONNECTION,
        PCT_VMID,
        address_refusal,
        lookup_value,
    )
    from fundament_model.rolespecs import MAGIC

    if key.startswith("_"):
        return "a leading _ names an Ansible internal variable"
    if key in MAGIC:
        return "a magic variable is Ansible's, never the projection's"
    if key in recorded:
        if value != lookup_value(recorded[key]):
            return (f"the projection recorded a lookup of {recorded[key]} but wrote another "
                    "value; a projection defect, nothing is trusted")
        return None
    if key == "ansible_user":
        ok = isinstance(value, str) and LOGIN.fullmatch(value) is not None
    elif key == "ansible_host":
        if (why := address_refusal(value)) is not None:
            return why
        ok = True
    elif key == "ansible_connection":
        ok = value == PCT_CONNECTION
    elif key == PCT_VMID:
        ok = isinstance(value, int) and not isinstance(value, bool) and value > 0
    elif key == "ansible_become":
        ok = isinstance(value, bool)
    elif key == "ansible_become_method":
        ok = value == "sudo"
    elif key == "ansible_python_interpreter":
        # network collection: an appliance's, pinned because discovery hangs on it.
        ok = value == "/usr/local/bin/python3"
    elif key == "ansible_become_password":
        return "a become password reaches Ansible only as the lookup the projection recorded"
    elif key.startswith("ansible_"):
        return "the projection writes no such connection variable"
    else:
        return None
    return None if ok else f"{value!r} is not what the projection writes there"


def host_variables(inv) -> Iterator[tuple[str, str, object]]:
    """(host, key, value) of every host variable: trusted as a template exactly where the
    projection recorded a secret lookup for that host and key and the value is that
    lookup's expression, byte for byte; every other value stays data whatever its shape
    (decision 46, ruling 3). A host named like Ansible's implicit localhost is refused
    first (decision 48, ruling 2)."""
    from fundament_model.inventory import RESERVED_HOSTS

    for host, variables in inv.hosts.items():
        if host in RESERVED_HOSTS:
            raise AnsibleParserError(f"{InventoryModule.NAME}: {host}: a name Ansible reads "
                                     "as the controller itself is never a site host")
        recorded = inv.lookups.get(host, {})
        for key, value in variables.items():
            if problem := connection_refusal(key, value, recorded):
                raise AnsibleParserError(f"{InventoryModule.NAME}: {host} {key}: {problem}; "
                                         "nothing from site data reaches Ansible's "
                                         "connection unchecked")
            yield host, key, trusted(value) if key in recorded else value


def trusted(value):
    """A recorded lookup trusted as a template: its expression, or each of a per-person map's."""
    if isinstance(value, dict):
        return {login: trust_as_template(v) for login, v in value.items()}
    return trust_as_template(value)


def refusal(source: str, site: object) -> str | None:
    """Why the source may not load, or None (projection traps 3, 10, 11)."""
    if not isinstance(site, str) or not os.path.isabs(site) or ".." in site.split(os.sep):
        return f"site {site!r} must be an absolute path without '..'"
    if os.path.realpath(site) != site:
        return f"site {site} is not its real path ({os.path.realpath(site)})"
    beside = os.path.dirname(os.path.abspath(source))
    for name in ("host_vars", "group_vars"):
        if os.path.lexists(os.path.join(beside, name)):
            return (f"{os.path.join(beside, name)} exists beside the source; its values "
                    "would outrank the model's")
    loaded = _LOADED.get("source")
    if loaded is not None and loaded != os.path.abspath(source):
        return (f"a second inventory source in one run: {loaded} (site {_LOADED['site']}) "
                "is loaded already")
    return None


# The groups the product's playbooks make at run time (add_host, group_by) and target in a later
# play. Declared empty here: a play on one nobody joined is skipped, while a pattern naming no
# group at all still stops the run (host_pattern_mismatch=error). A playbook asks whether one
# has members, never whether it exists.
PLAY_GROUPS = (
    "broker_tls_crl",
    "ca_revoke_appliances",
    "directory_person_window",
    "homes_node",
    "homes_pool",
    "homes_server",
    "nfs_tls_crl",
    "offboard_asked",
    "person_status_asked",
    "vpn_directory",
    "vpn_groups_directory",
    "vpn_groups_hosted",
    "vpn_list_appliances",
    "vpn_list_directory",
    "vpn_list_hosted",
    "vpn_sign_directory",
)


class InventoryModule(BaseInventoryPlugin):
    NAME = "fundament.core.site"

    def verify_file(self, path):
        return super().verify_file(path) and path.endswith(SUFFIX)

    def parse(self, inventory, loader, path, cache=True):
        super().parse(inventory, loader, path, cache)
        config = self._read_config_data(path)
        site_dir = config.get("site")
        # The source loads trusted as a template; str() makes the path plain data, whoever
        # wrote the source.
        site_dir = str(site_dir) if isinstance(site_dir, str) else site_dir
        problem = refusal(path, site_dir)
        if problem:
            raise AnsibleParserError(f"{self.NAME}: {problem}")
        from fundament_model import ModelError, load_site
        from fundament_model.inventory import inventory as project
        from fundament_model.inventory import rerouted

        as_of = config.get("as_of")
        # Plain data, whoever wrote the source; `rerouted` refuses an address that is none.
        ways = {str(h): {"address": str(w["address"])} if "address" in w else {"through": True}
                for h, w in (config.get("ways") or {}).items()}
        try:
            site = load_site(site_dir, as_of=str(as_of) if as_of is not None else None)
            inv = rerouted(project(site), ways)
        except ValueError as exc:
            raise AnsibleParserError(f"{self.NAME}: {exc}") from None
        except ModelError as exc:
            raise AnsibleParserError(f"{self.NAME}: {site_dir}: the model does not load:\n"
                                     + "\n".join(f"  {p}" for p in exc.problems)) from None
        _LOADED.update(source=os.path.abspath(path), site=site.info.name)
        variables = list(host_variables(inv))  # every refusal before the first host is added
        for group in (*inv.groups, *PLAY_GROUPS):
            self.inventory.add_group(group)
        for host in inv.hosts:
            self.inventory.add_host(host)
        for host, key, value in variables:
            self.inventory.set_variable(host, key, value)
        for group, members in inv.groups.items():
            for host in members:
                self.inventory.add_child(group, host)
        for key, value in {**inv.all_vars, SITE_VAR: site_dir}.items():
            self.inventory.set_variable("all", key, value)

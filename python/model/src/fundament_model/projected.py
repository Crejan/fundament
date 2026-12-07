"""Every variable the inventory projection and its plugin write for a host, in one list.

A role option becomes a host variable under its own name, so a name in this list is
refused as an option by the role catalogue's build and its load check alike: an option
named like the guest id would otherwise redirect the converge into another guest.
`inventory` re-exports it; it lives here because the role catalogue cannot import the
inventory (which reads the catalogue) without a cycle.
"""

from __future__ import annotations

PROJECTED = frozenset({
    # the connection (inventory._transport)
    "ansible_host", "ansible_user", "ansible_connection", "proxmox_vmid",
    "ansible_become", "ansible_become_method", "ansible_become_password",
    "fundament_jump", "fundament_public", "fundament_behind",
    # the host's model facts (inventory._host_vars)
    "fundament_host", "fundament_kind", "fundament_classes", "fundament_profiles",
    "fundament_tier", "fundament_roles", "fundament_hardware", "fundament_parent",
    "fundament_params", "fundament_os", "fundament_operator_run",
    # every host (inventory.inventory's all_vars) and the plugin
    "ansible_python_interpreter", "ansible_ssh_pipelining", "ansible_ssh_common_args",
    "fundament_site_dir",
})

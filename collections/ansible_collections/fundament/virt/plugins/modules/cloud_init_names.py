from __future__ import annotations

DOCUMENTATION = r"""
module: cloud_init_names
author: fundament
short_description: Read what cloud-init would do with the host's name and hosts file
description:
  - Asks cloud-init's own code for the configuration the next boot reads, in its own order of
    precedence, as the distribution's C(cloudinit) module has it (the Python of the distribution,
    so the module needs the interpreter that package is installed for) - C(cloud.cfg), the files
    of C(cloud.cfg.d) in the order of their names, the runtime configuration and the kernel
    command line, then the instance's cloud-config and the vendor's, which win over all of them.
  - A host whose cloud-init was removed and not purged still has its configuration directory but
    not the Python, so nothing there runs at a boot and the answer is that nothing manages the name
    or the hosts file (C(present) false), not a failure.
  - Changes nothing and runs in check mode.
options: {}
"""

EXAMPLES = r"""
- name: Read what the next boot of cloud-init does with the name
  fundament.virt.cloud_init_names:
  register: names
"""

RETURN = r"""
present:
  description: Whether cloud-init's Python module is importable here. Where it is not, nothing
    manages the hosts file and the name stays, and the other two values say so.
  type: bool
  returned: always
manages_hosts:
  description: Whether cloud-init would write C(/etc/hosts) at a boot (C(manage_etc_hosts) is a
    true value, C(template) or C(localhost), as C(cc_update_etc_hosts) reads it).
  type: bool
  returned: always
keeps_hostname:
  description: Whether C(preserve_hostname) is true, so cloud-init leaves the host's name alone.
  type: bool
  returned: always
"""

# Ansible's module layout: the documentation strings come first.
from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main():
    module = AnsibleModule(argument_spec={}, supports_check_mode=True)
    try:
        from cloudinit import helpers, stages, util
    except ImportError:
        module.exit_json(changed=False, present=False, manages_hosts=False, keeps_hostname=True)
    paths = helpers.Paths({})
    cfg = helpers.ConfigMerger(
        paths=paths, base_cfg=stages.fetch_base_config(paths.run_dir)
    ).cfg
    hosts = util.get_cfg_option_str(cfg, "manage_etc_hosts", False)
    module.exit_json(
        changed=False,
        present=True,
        manages_hosts=bool(util.translate_bool(hosts, addons=["template"]))
        or hosts == "localhost",
        keeps_hostname=util.get_cfg_option_bool(cfg, "preserve_hostname", False),
    )


if __name__ == "__main__":
    main()

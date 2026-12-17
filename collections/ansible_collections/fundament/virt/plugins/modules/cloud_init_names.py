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
  - Changes nothing and runs in check mode.
options: {}
"""

EXAMPLES = r"""
- name: Read what the next boot of cloud-init does with the name
  fundament.virt.cloud_init_names:
  register: names
"""

RETURN = r"""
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
    except ImportError as error:
        module.fail_json(msg=f"cloud-init's Python module is not importable here: {error}")
    paths = helpers.Paths({})
    cfg = helpers.ConfigMerger(
        paths=paths, base_cfg=stages.fetch_base_config(paths.run_dir)
    ).cfg
    hosts = util.get_cfg_option_str(cfg, "manage_etc_hosts", False)
    module.exit_json(
        changed=False,
        manages_hosts=bool(util.translate_bool(hosts, addons=["template"]))
        or hosts == "localhost",
        keeps_hostname=util.get_cfg_option_bool(cfg, "preserve_hostname", False),
    )


if __name__ == "__main__":
    main()

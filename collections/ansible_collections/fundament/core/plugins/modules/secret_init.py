from __future__ import annotations

DOCUMENTATION = r"""
module: secret_init
author: fundament
short_description: Create a secret with its slot's generator, on the controller
description:
  - Create-only. Runs the generator named by the ref's slot inside the store; the value is
    written and never returned. Returns only what the generator declares public.
  - A present ref is left alone (changed false). The public half of a key pair lands in the
    site file C(public/<ref>.pub).
  - An action plugin; this module only documents it.
options:
  ref:
    description: The ref; its slot names the generator and its parameters.
    required: true
    type: str
"""

EXAMPLES = r"""
- name: Create the host key
  fundament.core.secret_init:
    ref: host/{{ inventory_hostname }}/ssh-host-key
  delegate_to: localhost
"""

RETURN = r"""
public:
  description: The generator's public fields (public key, fingerprint, length).
  type: dict
  returned: changed
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="secret_init runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()

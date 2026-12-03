from __future__ import annotations

DOCUMENTATION = r"""
module: secret_put
author: fundament
short_description: Write a value the target minted back into the store
description:
  - Reads C(src) on the target into controller memory (slurp inside the action, no
    controller file) and writes it create-only to the ref, kind-checked.
  - C(content) instead is a value the run already holds, a copy the target keeps of its own
    (a configuration it exports). Nothing is written and nothing changes where the ref holds
    it already; check mode compares too and writes nothing.
  - Only a C(mint) slot is written; a C(stop) slot is the operator's import
    (C(fundament secret put)) and a C(generate) slot its generator's. A ref no slot derives
    is refused.
  - A ref that appeared meanwhile fails loudly; the target's old credential is already void.
  - C(src) is removed after a successful write and kept when the write fails.
  - An action plugin; this module only documents it.
options:
  ref:
    description: The ref; its slot's gate is C(mint).
    required: true
    type: str
  src:
    description: The file on the target holding the minted value; this or C(content).
    type: path
  content:
    description: The value as text, stored as its UTF-8 bytes; this or C(src).
    type: str
    no_log: true
  remove_src:
    description: Remove C(src) after the write.
    type: bool
    default: true
  replace:
    description: Replace a present ref; refused unless the slot declares C(replace), for a
      target that re-mints and has already voided the old value.
    type: bool
    default: false
"""

EXAMPLES = r"""
- name: Store the keytab the KDC minted
  fundament.core.secret_put:
    ref: account/svc-backup/keytab
    src: /root/svc-backup.keytab

- name: Keep the appliance's configuration where it changed
  fundament.core.secret_put:
    ref: host/fw/config-snapshot
    content: "{{ download.content }}"
    replace: true
  no_log: true
"""

RETURN = r"""
ref:
  description: The ref written.
  type: str
  returned: always
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="secret_put runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()

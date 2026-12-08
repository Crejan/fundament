from __future__ import annotations

DOCUMENTATION = r"""
module: secret_init
author: fundament
short_description: Create a secret with its slot's generator, on the controller
description:
  - Create-only. Runs the generator named by the ref's slot inside the store; the value is
    written and never returned. Returns only what the generator declares public.
  - A present ref is left alone (changed false). The public half of a key pair lands in the
    site file C(public/<ref>.pub), in a run that of the checkout the operator commits.
  - Only a C(generate) slot; a ref no slot derives is refused.
  - Every write is one store transaction under the store's lock, with a pull and a push.
    For many refs use M(fundament.core.secret_gate) once with C(run_once), not this
    action per host; parallel forks queue on the lock past its wait.
  - An action plugin; this module only documents it.
options:
  ref:
    description: The ref; its slot names the generator and its parameters.
    required: true
    type: str
"""

EXAMPLES = r"""
- name: Create the one missing site token
  fundament.core.secret_init:
    ref: site/api-token
  run_once: true

# Many hosts: gate every slot once, before any host changes.
- name: Secret gates
  fundament.core.secret_gate:
  run_once: true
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

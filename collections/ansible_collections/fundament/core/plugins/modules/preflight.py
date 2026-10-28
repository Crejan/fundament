from __future__ import annotations

DOCUMENTATION = r"""
module: preflight
author: fundament
short_description: Phase 0 of a converge, the pre-flight
description:
  - Runs once on the controller before the secret gates and before any host task, over
    the hosts Ansible resolved for the play.
  - Refuses the run, naming each host and rule, for a host outside the model, more than
    one site directory, a site checkout whose HEAD moved since the runner's boundary
    check, a target the model's check findings name (no derivable connection, decision
    43), a play target whose host-key slot is empty, or a pct guest as a target.
  - Warns, without failing, when the store nears a bound that would refuse it.
  - Reads C(fundament_run), which only the converge runner writes.
  - An action plugin; this module only documents it.
options: {}
"""

EXAMPLES = r"""
- name: Pre-flight
  fundament.core.preflight:
  run_once: true
"""

RETURN = r"""
refusals:
  description: Why the run may not go on, one line per host and rule.
  type: list
  returned: always
warnings:
  description: What the operator should act on; the run goes on.
  type: list
  returned: always
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="preflight runs on the controller as an "
                                                  "action plugin; the module only documents it")


if __name__ == "__main__":
    main()

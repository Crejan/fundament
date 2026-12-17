# Apply a converge plan's steps to a NetBird account; writes only objects the product marked.
from __future__ import annotations

DOCUMENTATION = r"""
---
module: netbird_apply
short_description: Apply a plan's steps to a NetBird account, marked objects only
description:
  - Runs the steps of C(fundament.network.netbird_plan) in order through the management REST
    API (POST, PUT, DELETE on groups, networks and their resources and routers, policies and
    nameserver groups).
  - Before the first write it refuses a plan with a step on an object that is not the
    product's own (a name without the C(fundament:) prefix, or a description that does not
    say so), whatever the plan claims.
  - In check mode it sends nothing and reports what it would do. A failure names the request
    and the status, never the token.
  - The token goes to an C(https) API base only; any other base is refused before a request.
  - After a failed step the deletes of policies and nameserver groups still run, so a removed
    flow's access is not kept by another write that fails; the failure carries C(applied), the
    steps done.
options:
  api:
    description: The API base, the URL in front of C(/api).
    required: true
    type: str
  token:
    description: "A personal access token of the account (C(Authorization: Token))."
    required: true
    type: str
    no_log: true
  found:
    description: The account as C(fundament.network.netbird_info) read it.
    required: true
    type: dict
  steps:
    description: The plan's steps, in write order.
    required: true
    type: list
    elements: dict
  timeout:
    description: Seconds per request.
    type: int
    default: 30
author: [fundament]
"""

EXAMPLES = r"""
- name: Apply the plan
  fundament.network.netbird_apply:
    api: https://api.netbird.io
    token: "{{ lookup('fundament.core.secret', 'site/provider/<mesh>/token') }}"
    found: "{{ mesh_found.account }}"
    steps: "{{ mesh_plan.steps }}"
"""

RETURN = r"""
applied:
  description: Each step done, or in a check run each step that would be.
  type: list
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.network.plugins.module_utils.netbird import (  # noqa: E402
    NetbirdClient,
    NetbirdError,
    apply_steps,
)


def main():
    module = AnsibleModule(
        argument_spec=dict(
            api=dict(type="str", required=True),
            token=dict(type="str", required=True, no_log=True),
            found=dict(type="dict", required=True),
            steps=dict(type="list", elements="dict", required=True),
            timeout=dict(type="int", default=30),
        ),
        supports_check_mode=True,
    )
    p = module.params
    try:
        client = NetbirdClient(p["api"], p["token"], p["timeout"])
        applied = apply_steps(client, p["found"], p["steps"], module.check_mode)
    except NetbirdError as exc:
        module.fail_json(msg=str(exc), applied=exc.applied)
    module.exit_json(changed=bool(applied), applied=applied)


if __name__ == "__main__":
    main()

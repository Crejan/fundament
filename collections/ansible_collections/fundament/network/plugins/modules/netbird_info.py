# Read every object of a NetBird account; GET only, check_mode-safe.
from __future__ import annotations

DOCUMENTATION = r"""
---
module: netbird_info
short_description: Read every object of a NetBird account, GET only
description:
  - Lists the account's settings, groups, peers, networks with their routers and resources,
    the deprecated routes, policies, nameserver groups, DNS settings, setup keys and posture
    checks through the management REST API, and returns them with ids resolved to names.
  - Sends GET and nothing else; a redirect is refused, not followed.
  - A setup key's key, masked or not, is dropped as it is read; a peer keeps its name,
    mesh address, groups, connection and approval state, never its user or public address.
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
  timeout:
    description: Seconds per request.
    type: int
    default: 30
author: [fundament]
"""

EXAMPLES = r"""
- name: Read the account
  fundament.network.netbird_info:
    api: https://api.netbird.io
    token: "{{ lookup('fundament.core.secret', 'site/provider/<mesh>/token') }}"
  register: found
"""

RETURN = r"""
account:
  description: The account's objects, by kind, and C(seen), its ranges and peer addresses.
  type: dict
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.network.plugins.module_utils.netbird import (  # noqa: E402
    NetbirdClient,
    NetbirdError,
    read_account,
)


def main():
    module = AnsibleModule(
        argument_spec=dict(
            api=dict(type="str", required=True),
            token=dict(type="str", required=True, no_log=True),
            timeout=dict(type="int", default=30),
        ),
        supports_check_mode=True,
    )
    client = NetbirdClient(module.params["api"], module.params["token"], module.params["timeout"])
    try:
        account = read_account(client)
    except NetbirdError as exc:
        module.fail_json(msg=str(exc))
    module.exit_json(changed=False, account=account)


if __name__ == "__main__":
    main()

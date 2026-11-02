#!/usr/bin/python


DOCUMENTATION = r"""
---
module: bmc_account
short_description: Change the BMC login's password over Redfish
description:
  - The password goes to the login's own account under AccountService/Accounts.
  - Check mode reports which login works and changes nothing.
options:
  address: {description: BMC address., required: true, type: str}
  user: {description: The BMC login., required: true, type: str}
  current_password: {description: The login record's password., required: true, type: str}
  password: {description: The desired password for that user., required: true, type: str}
author: [fundament]
"""

RETURN = r"""
login: {description: Which password logs in after the run, desired or current., type: str, returned: success}
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.fundament.enroll.plugins.module_utils.bmc_account import (
    AccountError,
    converge,
)
from ansible_collections.fundament.enroll.plugins.module_utils.bmc_redfish import HTTPError, Redfish


def main():
    module = AnsibleModule(
        argument_spec=dict(
            address=dict(type="str", required=True),
            user=dict(type="str", required=True),
            current_password=dict(type="str", required=True, no_log=True),
            password=dict(type="str", required=True, no_log=True),
        ),
        supports_check_mode=True,
    )
    p = module.params
    try:
        result = converge(lambda password: Redfish(p["address"], p["user"], password), p["user"],
                          p["current_password"], p["password"], check_mode=module.check_mode)
    except AccountError as exc:
        module.fail_json(msg=str(exc))
    except HTTPError as exc:
        module.fail_json(msg="{} -> HTTP {}: {}".format(exc.url, exc.code, exc.read()[:500].decode(errors="replace")))
    except OSError as exc:
        module.fail_json(msg="BMC {} unreachable: {}".format(p["address"], exc))
    module.exit_json(**result)


if __name__ == "__main__":
    main()

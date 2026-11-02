#!/usr/bin/python


DOCUMENTATION = r"""
---
module: bmc_bios
short_description: Set the BIOS administrator password, stage BIOS attributes and PowerRestorePolicy over Redfish
description:
  - The attributes that differ go to Bios/SD and apply at the next host reboot.
  - The administrator password goes through the Bios.ChangePassword action.
  - PowerRestorePolicy is PATCHed on the system object.
  - Check mode reports the diff and sends nothing.
options:
  address: {description: BMC address., required: true, type: str}
  user: {description: BMC user., required: true, type: str}
  password: {description: BMC password., required: true, type: str}
  attributes: {description: Registry AttributeName to value., type: dict, default: {}}
  admin_password: {description: BIOS setup administrator password; omitted leaves it., type: str}
  admin_password_name: {description: Its registry name., type: str, default: SETUP001}
  power_restore_policy:
    description: Desired PowerRestorePolicy; omitted leaves it as it is.
    type: str
    choices: [AlwaysOn, AlwaysOff, LastState]
author: [fundament]
"""

RETURN = r"""
pending: {description: The attributes sent to Bios/SD (in check mode, that would be sent)., type: dict, returned: always}
admin_password: {description: "not managed, set, already set, or in check mode: cannot verify, would attempt.", type: str, returned: always}
reboot_required: {description: True while any attribute differs from the running BIOS., type: bool, returned: always}
power_restore_policy: {description: PowerRestorePolicy before and after., type: dict, returned: always}
"""

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.fundament.enroll.plugins.module_utils.bmc_bios import (
    POWER_RESTORE_POLICIES,
    BiosError,
    converge,
)
from ansible_collections.fundament.enroll.plugins.module_utils.bmc_redfish import HTTPError, Redfish


def main():
    module = AnsibleModule(
        argument_spec=dict(
            address=dict(type="str", required=True),
            user=dict(type="str", required=True),
            password=dict(type="str", required=True, no_log=True),
            attributes=dict(type="dict", default={}),
            admin_password=dict(type="str", no_log=True),
            admin_password_name=dict(type="str", default="SETUP001"),
            power_restore_policy=dict(type="str", choices=list(POWER_RESTORE_POLICIES)),
        ),
        supports_check_mode=True,
    )
    p = module.params
    client = Redfish(p["address"], p["user"], p["password"])
    try:
        result = converge(client, p["attributes"], p["power_restore_policy"], check_mode=module.check_mode,
                          admin_password=p["admin_password"],
                          admin_password_name=p["admin_password_name"])
    except BiosError as exc:
        module.fail_json(msg=str(exc))
    except HTTPError as exc:
        module.fail_json(msg="{} -> HTTP {}: {}".format(exc.url, exc.code, exc.read()[:500].decode(errors="replace")))
    except OSError as exc:
        module.fail_json(msg="BMC {} unreachable: {}".format(p["address"], exc))
    module.exit_json(**result)


if __name__ == "__main__":
    main()

# Lifecycle a Verda (DataCrunch) instance, idempotent by hostname. All logic lives
# in module_utils/verda.py so it is unit-tested without this harness.
from __future__ import annotations

DOCUMENTATION = r"""
---
module: verda_instance
short_description: Create/reuse or tear down a Verda (DataCrunch) instance
description:
  - Idempotent by C(hostname). C(present) reuses an instance with that hostname
    (starting it if offline) or creates one - either on an explicit
    C(instance_type)+C(location) or, with C(instance_type=auto), on the cheapest
    available (type, location) that supports the image, advancing past 503
    capacity misses.
  - C(absent_keep_volume) is the builder teardown - it DETACHES the OS volume
    first, then deletes the instance with an empty volume list so the baked
    golden volume is preserved. If the detach fails it does not delete.
  - C(shutdown) API-enforces a power-off by hostname and re-fetches the current
    status. It is a no-op when the instance is already offline/stopped or absent.
    Meant to be driven by a C(retries)/C(until) loop so every poll re-issues the
    hypervisor shutdown until the instance reports offline.
options:
  action:
    description:
      - present (create/reuse), shutdown (API-enforced power-off, re-issue-safe),
        absent_keep_volume (success teardown - keep the OS volume), or absent
        (failure cleanup - delete the instance AND all its volumes).
    type: str
    choices: [present, create, shutdown, absent, absent_keep_volume]
    default: present
  client_id: {description: OAuth2 client id., required: true, type: str}
  client_secret: {description: OAuth2 client secret., required: true, type: str}
  api_base: {description: API base URL., type: str, default: "https://api.verda.com/v1"}
  hostname: {description: Instance hostname (idempotency key)., required: true, type: str}
  image: {description: Image id or existing OS-volume id (overrides image_name/type)., type: str}
  image_name: {description: Image friendly name to resolve., type: str}
  image_type: {description: Image type slug to resolve/filter autoselect on., type: str}
  ssh_key_ids: {description: SSH key ids to authorize., type: list, elements: str, default: []}
  ssh_key_name: {description: SSH key name to resolve to an id., type: str}
  is_spot: {description: Request a spot instance., type: bool, default: false}
  instance_type: {description: Explicit instance type, or "auto" for cheapest-available., type: str}
  location: {description: location_code for an explicit instance_type., type: str}
  candidates:
    description:
      - The site's ordered rows, first preferred, instead of C(instance_type) and C(location).
        A create walks them and takes the first the provider accepts; a capacity refusal
        (503) moves to the next row, any other error ends the run, and nothing outside the
        rows is ever ordered. Where a volume of the host's own names exists in a location,
        only the rows of that location are eligible. An instance that exists is reused where
        it is, whatever the rows say.
    type: list
    elements: dict
    default: []
    suboptions:
      instance_type: {description: Instance type of the row., type: str, required: true}
      location: {description: location_code of the row., type: str, required: true}
  description: {description: Instance description., type: str, default: ""}
  startup_script:
    description:
      - An inline script the provider runs once as root at the instance's first boot, sent in
        the create request only and never stored as a script of the project. It is secret
        (C(no_log)); a check run shows that there is one, never its text. It does not reach
        an instance that already exists.
    type: str
  os_volume:
    description: OS volume {name, size(GB)}.
    type: dict
    suboptions:
      name: {description: OS volume name., type: str, required: true}
      size: {description: OS volume size in GB., type: int, required: true}
  data_volume:
    description: Optional extra data volume {name, size(GB), type}; size 0 = none.
    type: dict
    suboptions:
      name: {description: Data volume name., type: str}
      size: {description: Data volume size in GB (0 = no extra volume)., type: int, default: 0}
      type: {description: Data volume type (NVMe, HDD, ...)., type: str, default: "NVMe"}
  autoselect_max_attempts: {description: Cap on the cheapest-first loop., type: int, default: 8}
  create: {description: Create when not found (false = find-only)., type: bool, default: true}
  start: {description: Start the instance if it is offline., type: bool, default: true}
  wait: {description: Wait until running with an IP., type: bool, default: true}
  wait_retries: {description: Readiness poll retries., type: int, default: 60}
  wait_delay: {description: Seconds between readiness polls., type: int, default: 10}
  assert_os_volume:
    description:
      - On the CREATE path only, assert the new instance booted a volume named
        os_volume.name (guards against drift to a stock/unvetted image). Not
        asserted when reusing an existing instance, whose volume was named at its
        original bake time and will not match a regenerated name.
    type: bool
    default: false
author: [fundament]
"""

EXAMPLES = r"""
- name: Reuse or create the cloud-gateway (static shape)
  fundament.cloud.verda_instance:
    client_id: "{{ token_id }}"
    client_secret: "{{ token_secret }}"
    hostname: cloud-gateway
    image_name: "Ubuntu 24.04"
    instance_type: "CPU.4V.16G"
    location: "eu-1"
    ssh_key_name: ansible
    os_volume: {name: "os-cloud-gateway", size: 50}
  register: gw

- name: Autoselect the cheapest spot GPU builder on the CUDA-13 base
  fundament.cloud.verda_instance:
    client_id: "{{ token_id }}"
    client_secret: "{{ token_secret }}"
    hostname: cloud-node-builder
    image_name: "Ubuntu 24.04 + CUDA 13.0 Open"
    instance_type: auto
    is_spot: true
    ssh_key_name: ansible
    # {region} is substituted with the actual location_code at create time.
    os_volume: {name: "_img v1 base {region}", size: 100}
    assert_os_volume: true

- name: Teardown the builder, keep the golden OS volume
  fundament.cloud.verda_instance:
    client_id: "{{ token_id }}"
    client_secret: "{{ token_secret }}"
    hostname: cloud-node-builder
    action: absent_keep_volume
"""

RETURN = r"""
instance:
  description: Instance facts (id, ip, status, os_volume_id, volume_ids, type, location, hostname).
  type: dict
  returned: success
order:
  description: The body of the first create the real run would send, ids and sizes, no credential.
  type: dict
  returned: present in check mode with no instance
rows:
  description: With candidates in check mode, each row in order with C(taken) and C(why).
  type: list
  returned: present in check mode with no instance
taken:
  description: The row an order took, C(instance_type) and C(location).
  type: dict
  returned: created from candidates
passed:
  description: The rows passed before it, each with C(why), the provider's answer or the reason.
  type: list
  returned: created from candidates
outside_candidates:
  description: The type and location of an existing instance that is none of the candidates.
  type: dict
  returned: an instance exists outside its rows
unready:
  description: The instance is not running with an address; it is neither started nor awaited.
  type: bool
  returned: present in check mode with such an instance
image_id: {description: Resolved image id (present action)., type: str, returned: success}
image_type: {description: Resolved image type slug (present action)., type: str, returned: success}
os_volume_name: {description: Final os-volume name, region filled., type: str, returned: success}
kept_volume_id: {description: OS volume kept by the action., type: str, returned: on teardown}
deleted_volume_ids: {description: Volume ids deleted by absent., type: list, returned: on teardown}
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.cloud.plugins.module_utils.verda import (  # noqa: E402
    DEFAULT_API_BASE,
    VerdaClient,
    VerdaError,
    ensure_absent,
    ensure_absent_keep_volume,
    ensure_present,
    ensure_shutdown,
)


def main():
    module = AnsibleModule(
        argument_spec=dict(
            action=dict(type="str", default="present",
                        choices=["present", "create", "shutdown",
                                 "absent", "absent_keep_volume"]),
            client_id=dict(type="str", required=True, no_log=True),
            client_secret=dict(type="str", required=True, no_log=True),
            api_base=dict(type="str", default=DEFAULT_API_BASE),
            hostname=dict(type="str", required=True),
            image=dict(type="str"),
            image_name=dict(type="str"),
            image_type=dict(type="str"),
            ssh_key_ids=dict(type="list", elements="str", default=[]),
            ssh_key_name=dict(type="str"),
            is_spot=dict(type="bool", default=False),
            instance_type=dict(type="str"),
            location=dict(type="str"),
            candidates=dict(type="list", elements="dict", default=[], options=dict(
                instance_type=dict(type="str", required=True),
                location=dict(type="str", required=True),
            )),
            description=dict(type="str", default=""),
            startup_script=dict(type="str", no_log=True),
            os_volume=dict(type="dict", options=dict(
                name=dict(type="str", required=True),
                size=dict(type="int", required=True),
            )),
            data_volume=dict(type="dict", options=dict(
                name=dict(type="str"),
                size=dict(type="int", default=0),
                type=dict(type="str", default="NVMe"),
            )),
            autoselect_max_attempts=dict(type="int", default=8),
            create=dict(type="bool", default=True),
            start=dict(type="bool", default=True),
            wait=dict(type="bool", default=True),
            wait_retries=dict(type="int", default=60),
            wait_delay=dict(type="int", default=10),
            assert_os_volume=dict(type="bool", default=False),
        ),
        supports_check_mode=True,
    )
    p = module.params
    action = "present" if p["action"] == "create" else p["action"]

    # Create-time params are only required when we may actually create. With
    # create=false (find-only, e.g. teardown's offline poll) none are needed.
    if action == "present" and p.get("create", True):
        if not (p.get("image") or p.get("image_name") or p.get("image_type")):
            module.fail_json(msg="present requires one of image, image_name, image_type")
        if not p.get("os_volume"):
            module.fail_json(msg="present requires os_volume {name, size}")
        if p.get("candidates"):
            if p.get("instance_type") or p.get("location"):
                module.fail_json(msg="candidates replace instance_type and location: not both")
        elif not p.get("instance_type"):
            module.fail_json(msg="present requires instance_type (or 'auto'), or candidates")
        elif p.get("instance_type") != "auto" and not p.get("location"):
            module.fail_json(msg="an explicit instance_type requires location")

    client = VerdaClient(p["client_id"], p["client_secret"], api_base=p["api_base"])
    try:
        if action == "shutdown":
            result = ensure_shutdown(client, p, check_mode=module.check_mode)
        elif action == "absent_keep_volume":
            result = ensure_absent_keep_volume(client, p, check_mode=module.check_mode)
        elif action == "absent":
            result = ensure_absent(client, p, check_mode=module.check_mode)
        else:
            result = ensure_present(client, p, check_mode=module.check_mode)
    except VerdaError as e:
        module.fail_json(msg=str(e))

    changed = result.pop("changed", False)
    module.exit_json(changed=changed, **result)


if __name__ == "__main__":
    main()

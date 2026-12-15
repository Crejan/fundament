# Resolve a Verda (DataCrunch) OS image by friendly name or image_type slug.
# Read-only, check_mode-safe.
from __future__ import annotations

DOCUMENTATION = r"""
---
module: verda_image_info
short_description: Resolve a Verda (DataCrunch) OS image to its id + image_type
description:
  - Looks up an image via GET /images by friendly C(name) or by C(image_type)
    slug and returns its id + image_type. Raises a clear error listing the
    available values on a miss.
options:
  client_id: {description: OAuth2 client id., required: true, type: str}
  client_secret: {description: OAuth2 client secret., required: true, type: str}
  api_base: {description: API base URL., type: str, default: "https://api.verda.com/v1"}
  name:
    description: Image friendly name, as the API lists it (e.g. "Ubuntu 24.04", "Debian 13").
    type: str
  image_type: {description: Image type slug (e.g. "ubuntu-24.04-cuda-13.0-open")., type: str}
  volume_name: {description: A template volume's name; returns its id., type: str}
  location: {description: The location a volume_name must be in., type: str}
  list: {description: Return every base image instead of resolving one., type: bool, default: false}
author: [fundament]
"""

EXAMPLES = r"""
- name: Resolve the CUDA-13 base image
  fundament.cloud.verda_image_info:
    client_id: "{{ token_id }}"
    client_secret: "{{ token_secret }}"
    name: "Ubuntu 24.04 + CUDA 13.0 Open"
  register: base_image
"""

RETURN = r"""
id: {description: Image id., type: str, returned: success}
image_type: {description: Image type slug., type: str, returned: success}
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402
from ansible_collections.fundament.cloud.plugins.module_utils.verda import (  # noqa: E402
    DEFAULT_API_BASE,
    VerdaClient,
    VerdaError,
)


def main():
    module = AnsibleModule(
        argument_spec=dict(
            client_id=dict(type="str", required=True, no_log=True),
            client_secret=dict(type="str", required=True, no_log=True),
            api_base=dict(type="str", default=DEFAULT_API_BASE),
            name=dict(type="str"),
            image_type=dict(type="str"),
            volume_name=dict(type="str"),
            location=dict(type="str"),
            list=dict(type="bool", default=False),
        ),
        supports_check_mode=True,
    )
    p = module.params
    client = VerdaClient(p["client_id"], p["client_secret"], api_base=p["api_base"])
    # list=true: return every base image (id + name + slug) for the operator to
    # pick from, instead of resolving one.
    if p["list"]:
        try:
            images = client.list_images() or []
        except VerdaError as e:
            module.fail_json(msg=str(e))
        module.exit_json(changed=False, images=[
            {"id": i.get("id"), "name": i.get("name", ""),
             "image_type": i.get("image_type", "")} for i in images])
    if p.get("volume_name"):
        try:
            found = client.resolve_volume(p["volume_name"], p.get("location"))
        except VerdaError as e:
            module.fail_json(msg=str(e))
        module.exit_json(changed=False, id=found, image_type="")
    if not p.get("name") and not p.get("image_type"):
        module.fail_json(msg="verda_image_info needs name, image_type, volume_name or list=true")
    try:
        info = client.resolve_image(name=p.get("name"), image_type=p.get("image_type"))
    except VerdaError as e:
        module.fail_json(msg=str(e))
    module.exit_json(changed=False, id=info["id"], image_type=info["image_type"])


if __name__ == "__main__":
    main()

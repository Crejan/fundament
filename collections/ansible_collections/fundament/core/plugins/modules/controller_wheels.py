from __future__ import annotations

DOCUMENTATION = r"""
module: controller_wheels
author: fundament
short_description: Fetch a pinned wheel on the controller and lay it beside the release's own
description:
  - Takes the wheel a release record names, from a controller path or an https URL, refuses
    it unless its sha256 is the pinned one and its file name ends in C(.whl), and puts it with
    the wheels found in C(beside) into one directory below the run's local temporary
    directory, which C(fundament.core.controller_files) reads and so
    C(fundament.linux.host_kit) installs from.
  - Runs in the controller process, never through an inventory host or a connection.
  - An action plugin; this module only documents it.
options:
  release:
    description: Exactly one of C(path) (on the controller) and C(url) (https), and C(sha256),
      64 lowercase hex digits.
    type: dict
    required: true
  beside:
    description: Absolute directories on the controller, below the role's files directory or
      the release root, whose C(*.whl) join it.
    type: list
    elements: str
    required: true
"""

EXAMPLES = r"""
- name: Take the pinned wheel beside the kit's
  fundament.core.controller_wheels:
    release: {url: "https://example.org/p-1.0-py3-none-any.whl", sha256: "{{ digest }}"}
    beside: ["{{ role_path }}/files/wheels"]
  register: wheels
"""

RETURN = r"""
dir:
  description: The directory holding the wheels.
  type: str
  returned: success
wheel:
  description: The fetched wheel's file name.
  type: str
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="controller_wheels runs on the controller "
                                                  "as an action plugin; the module only "
                                                  "documents it")


if __name__ == "__main__":
    main()

from __future__ import annotations

DOCUMENTATION = r"""
module: controller_release
author: fundament
short_description: Fetch a pinned release archive on the controller
description:
  - Takes the archive a release record names, from a controller path or an https URL, refuses
    it unless its sha256 is the pinned one and its file name ends in C(.tar.gz), and lays it
    below the run's local temporary directory, for a task to copy to a host that must not
    reach the release's server.
  - Runs in the controller process, never through an inventory host or a connection.
  - An action plugin; this module only documents it.
options:
  release:
    description: Exactly one of C(path) (on the controller) and C(url) (https), and C(sha256),
      64 lowercase hex digits.
    type: dict
    required: true
"""

EXAMPLES = r"""
- name: Take the pinned archive
  fundament.core.controller_release:
    release: {url: "https://example.org/tool-1.0.tar.gz", sha256: "{{ digest }}"}
  register: archive
"""

RETURN = r"""
path:
  description: The archive on the controller.
  type: str
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="controller_release runs on the controller "
                                                  "as an action plugin; the module only "
                                                  "documents it")


if __name__ == "__main__":
    main()

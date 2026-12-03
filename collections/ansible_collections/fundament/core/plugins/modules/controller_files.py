from __future__ import annotations

DOCUMENTATION = r"""
module: controller_files
author: fundament
short_description: List and hash files on the controller
description:
  - Lists the regular files directly in each of C(paths) whose name matches one of
    C(patterns), with their SHA-256, sorted by path. A missing directory lists nothing;
    other file types are skipped.
  - Refused are a path outside the calling role's C(files) directory, the release root and
    what C(fundament.core.controller_wheels) laid down in this run (by real path), a path with
    a C(..) component or a link on the way, a pattern that is a path, and a matching entry
    that is a link. A path is the role's own, set by the product; never a host or site
    variable.
  - Runs in the controller process, never through an inventory host or a connection, so
    a role needs no delegation to read its own files.
  - An action plugin; this module only documents it.
options:
  paths:
    description: Absolute directories on the controller, below the role's files directory,
      the release root or controller_wheels' directory.
    type: list
    elements: str
    required: true
  patterns:
    description: Shell patterns a file name matches (fnmatch, case-sensitive).
    type: list
    elements: str
    required: true
"""

EXAMPLES = r"""
- name: Locate the wheels
  fundament.core.controller_files:
    paths: ["{{ role_path }}/files/wheels"]
    patterns: ["*.whl"]
  register: wheels
"""

RETURN = r"""
files:
  description: One entry per file, path and sha256 checksum.
  type: list
  elements: dict
  returned: success
"""

from ansible.module_utils.basic import AnsibleModule  # noqa: E402


def main() -> None:
    AnsibleModule(argument_spec={}).fail_json(msg="controller_files runs on the controller "
                                                  "as an action plugin; the module only "
                                                  "documents it")


if __name__ == "__main__":
    main()

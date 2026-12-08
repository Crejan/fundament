from __future__ import annotations

DOCUMENTATION = r"""
module: seat_manager_build
author: fundament
short_description: Build the seat manager from its checkout on the controller
description:
  - Runs C(make tar) in the checkout with C(VITE_BASE_URL) and C(VITE_GRAFANA_URL_TEMPLATE) in
    the environment, so the frontend carries them, and returns the tarball the last output line
    names, its version and a digest of its content.
  - The digest covers the members' names, modes, types and contents, not the archive's bytes,
    which carry build times; an unchanged checkout yields the same digest.
  - Runs in the controller process, never through an inventory host; the controller needs make,
    tar, git and Node with npm. Reports no change, as the build writes only the checkout's dist/.
  - Does nothing in check mode.
  - An action plugin; this module only documents it.
options:
  checkout:
    description: The checkout's absolute path on the controller.
    type: path
    required: true
  package:
    description: The tarball's name before C(-<version>.tar.gz).
    type: str
    required: true
  base_url:
    description: The path the frontend is served under, ending in C(/).
    type: str
    required: true
  dashboard_url_template:
    description: A seat's dashboard link template; empty hides the link.
    type: str
    default: ""
"""

EXAMPLES = r"""
- name: Build the seat manager
  fundament.workstation.seat_manager_build:
    checkout: /srv/checkouts/seat-manager
    package: dcv-manager
    base_url: /
  register: build
"""

RETURN = r"""
tarball:
  description: The tarball's absolute path on the controller.
  type: str
  returned: success
version:
  description: The version in the tarball's name.
  type: str
  returned: success
digest:
  description: sha256 of the tarball's content.
  type: str
  returned: success
"""

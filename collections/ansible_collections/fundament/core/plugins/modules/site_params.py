from __future__ import annotations

DOCUMENTATION = r"""
module: site_params
author: fundament
short_description: Write a site role's params to its stage, its secrets resolved
description:
  - Reads the plain params the runner wrote and the refs of the role's secret options beside
    them, resolves each ref for the task's host and writes the whole to O(dest), mode 0600,
    every string under C(!unsafe).
  - A ref outside the scope of the host the file lands on (the delegate where the task has
    one) is refused, the lookup's check, before the store is read.
  - Sends the content through the module's argument over pipelining; nothing is written on the
    controller.
  - An action plugin; this module only documents it.
options:
  src:
    description: The params file on the controller.
    type: path
    required: true
  dest:
    description: The params file on the host.
    type: path
    required: true
"""

EXAMPLES = r"""
- name: Write the params to the stage
  fundament.core.site_params:
    src: "{{ site_role_params }}"
    dest: "{{ site_role_stage }}/params.yml"
"""

RETURN = r"""
dest:
  description: The params file on the host.
  type: str
takes_secrets:
  description: Whether a ref beside O(src) was resolved into the file.
  type: bool
"""

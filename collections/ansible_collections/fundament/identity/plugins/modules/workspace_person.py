from __future__ import annotations

DOCUMENTATION = r"""
module: workspace_person
author: fundament
short_description: Onboard or offboard a person at the site's hosted workspace directory
description:
  - On a hosted-ldap site, through the workspace's Admin SDK with the provider's admin key
    (C(site/provider/<provider>/admin-key)) acting as its C(admin_email).
  - C(onboard) creates or updates the user (primary mail in the base domain), allocates the
    next free uid in the provider's id range unless the person pins one, writes the POSIX
    account (gid = uid, home, shell) and the person's SSH keys, and adds the profile's
    groups; a new user gets the one-time password from C(person/<login>/initial-password),
    generated in the store if absent.
  - C(offboard) suspends the user, removes every group membership and signs it out; the
    services' own session revoke is the playbook's.
  - C(status) reads what the person still holds there (an active user, memberships, keys) and
    writes nothing, check mode or not.
  - Check mode lists the steps and writes nothing.
  - An action plugin; this module only documents it.
options:
  action:
    description: What to do.
    type: str
    required: true
    choices: [onboard, offboard, status]
  person:
    description: The person's login, a row of persons.yml.
    type: str
    required: true
"""

EXAMPLES = r"""
- name: Onboard a person
  fundament.identity.workspace_person:
    action: onboard
    person: "{{ person }}"
"""

RETURN = r"""
steps:
  description: What changed, or would change in check mode.
  type: list
  elements: str
revokes:
  description: Offboard only, the services whose sessions end by login or mail.
  type: list
  elements: dict
held:
  description: Status only, what the person still holds at the provider.
  type: list
  elements: str
notes:
  description: Status only, what the provider says beside it.
  type: list
  elements: str
password_route:
  description: Onboard of a new user only, how the person gets the one-time password.
  type: str
"""

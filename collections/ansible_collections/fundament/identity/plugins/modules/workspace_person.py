from __future__ import annotations

DOCUMENTATION = r"""
module: workspace_person
author: fundament
short_description: Onboard or offboard a person at the site's hosted workspace directory
description:
  - On a hosted-ldap site, through the workspace's Admin SDK with the provider's admin key
    (C(site/provider/<provider>/admin-key)) acting as its C(admin_email).
  - C(onboard) creates or updates the user (primary mail the person's one address in the base
    domain, C(<given>.<family>), never one with the login in it). It stops before any write,
    naming what to do by hand at the provider, for an account that is still under
    C(<login>@<base domain>) and for one that holds it as an alias. It renames no account and
    removes no alias. It allocates the
    next free uid in the provider's id range unless the person pins one, writes the POSIX
    account (gid = uid, home, shell) and the person's SSH keys, and adds the profile's
    groups, none of which it creates, and fails, in check mode too and before any write, naming
    each group the provider does not have; a new user gets the one-time password from
    C(person/<login>/initial-password), generated in the store if absent.
  - C(offboard) removes every group membership and the SSH keys, then suspends the user, then
    signs it out. A user the provider does not know has nothing to end and is no failure.
  - C(status) reads what the person still holds there (an active user, memberships, keys) and
    writes nothing, check mode or not.
  - C(vpn_groups) asks, for each group that stands for the members of a vpn segment that takes
    certificates, whether the person is a member now (C(members.hasMember)), and writes
    nothing. A person without a user there, or a question the provider does not answer, fails.
  - Check mode lists the steps and writes nothing.
  - An action plugin; this module only documents it.
options:
  action:
    description: What to do.
    type: str
    required: true
    choices: [onboard, offboard, status, vpn_groups]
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
held:
  description: Status only, what the person still holds at the provider.
  type: list
  elements: str
notes:
  description: Status, and an offboard of an unknown user, with what the provider says beside it.
  type: list
  elements: str
groups:
  description: Status only, the addresses of the groups the person is a member of now.
  type: list
  elements: str
member_of:
  description: vpn_groups only, the groups the person is a member of, direct or indirect.
  type: list
  elements: str
password_route:
  description: Onboard of a new user only, how the person gets the one-time password.
  type: str
"""

from __future__ import annotations

DOCUMENTATION = r"""
name: people
author: fundament
short_description: An estate's persons as a hosted workspace directory holds them
description:
  - C(estate_persons <estate>) gives C(fundament_model.estate_persons) on a hosted-ldap site
    with the members of the estate's group read from the workspace's Admin SDK (their POSIX
    accounts and SSH keys) with the provider's admin key; on any other site the model's own
    answer.
  - The site comes from the play variable C(fundament_site_dir).
options:
  _terms:
    description: The query and its argument.
    required: true
"""

EXAMPLES = r"""
- ansible.builtin.set_fact:
    persons: "{{ lookup('fundament.identity.people', 'estate_persons', estate) }}"
"""

RETURN = r"""
_raw:
  description: A list of {login, uid, gid, gecos, mail, keys}, or None on a directory site.
  type: list
"""

from dataclasses import asdict  # noqa: E402

from ansible.errors import AnsibleLookupError  # noqa: E402
from ansible.plugins.lookup import LookupBase  # noqa: E402
from ansible_collections.fundament.core.plugins.plugin_utils import secret_store  # noqa: E402
from ansible_collections.fundament.identity.plugins.module_utils import (  # noqa: E402
    workspace,
)


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        from fundament_model import ModelError, estate_persons, load_site
        from fundament_model.hosted import estate_group_mail, hosted_ldap

        if len(terms) != 2 or terms[0] != "estate_persons":
            raise AnsibleLookupError(f"people: estate_persons <estate>, got {terms}")
        variables = variables or {}
        try:
            site = load_site(secret_store.site_dir(variables))
            hosted = hosted_ldap(site)
            provided = None
            if hosted is not None:
                if not hosted.admin_email:
                    raise ModelError([f"provider {hosted.name}: state admin_email"])
                key = secret_store.store_for(variables).get(
                    f"site/provider/{hosted.name}/admin-key", "text")
                svc = workspace.directory(key, hosted.admin_email, workspace.READ_SCOPES)
                provided = workspace.group_members(svc, estate_group_mail(site, terms[1]))
            found = estate_persons(site, terms[1], provided)
        except (ModelError, ValueError) as exc:
            raise AnsibleLookupError(f"people: {exc}") from None
        return [None if found is None else [asdict(p) for p in found]]

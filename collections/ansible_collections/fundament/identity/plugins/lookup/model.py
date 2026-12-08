from __future__ import annotations

DOCUMENTATION = r"""
name: model
author: fundament
short_description: What a controller play of fundament.identity binds from the site model
description:
  - A thin wrapper over the model package, for the people plays that start on the controller,
    where no profile row projects a role's inputs.
  - C(leaver <login>) gives C(fundament_model.leaver.asks), the holders of the site that a
    task file asks what the person still holds, each with the host it is asked on, the task
    file, the key and the task file's inputs.
  - C(ends <login>) gives C(fundament_model.leaver.ends), the same holders the offboarding ends,
    in the order it ends them, each with its C(rank); it refuses a person whose row is enabled.
  - C(vpn_appliances) gives C(fundament_model.vpn.appliances), the appliances that take
    persons over IKEv2; C(vpn_peers <login>) the identities a person's client may show one
    (C(peer_identities)); C(vpn_list <logins>) who is asked for the groups of the persons a
    certificate list names (C(list_ask)).
  - C(vpn_holder <login>) gives C(fundament_model.vpn.holder_ask), who is asked for the
    memberships behind a VPN certificate of an enabled person, and with what.
  - C(vpn_names <login> <member_of>) gives the identities such a certificate may name
    (C(vpn_identity)); C(member_of) is the holder's answer, C(none) on a local site. It refuses
    where the answer is missing off a local site or admits the person nowhere.
  - The site comes from the play variable C(fundament_site_dir).
options:
  _terms:
    description: The query and its arguments.
    required: true
"""

EXAMPLES = r"""
- ansible.builtin.set_fact:
    asks: "{{ lookup('fundament.identity.model', 'leaver', person) }}"
"""

RETURN = r"""
_raw:
  description: The query's result.
  type: list
  elements: raw
"""

from ansible.errors import AnsibleLookupError  # noqa: E402
from ansible.plugins.lookup import LookupBase  # noqa: E402
from ansible_collections.fundament.core.plugins.plugin_utils import (  # noqa: E402
    secret_store,
)


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        from fundament_model import ModelError, load_site
        from fundament_model.leaver import asks, ends
        from fundament_model.vpn import (
            appliances,
            holder_ask,
            list_ask,
            peer_identities,
            vpn_identity,
        )

        queries = {"leaver": asks, "ends": ends, "vpn_appliances": appliances,
                   "vpn_holder": holder_ask, "vpn_list": list_ask,
                   "vpn_names": lambda site, login, member_of: list(
                       vpn_identity(site, login, member_of).names),
                   "vpn_peers": peer_identities}
        if not terms or terms[0] not in queries:
            raise AnsibleLookupError(f"model: one of {', '.join(sorted(queries))}, got {terms}")
        try:
            site = load_site(secret_store.site_dir(variables or {}))
            return [queries[terms[0]](site, *terms[1:])]
        except (ModelError, TypeError, ValueError) as exc:
            raise AnsibleLookupError(f"model: {exc}") from None

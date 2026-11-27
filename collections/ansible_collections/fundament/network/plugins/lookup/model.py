from __future__ import annotations

DOCUMENTATION = r"""
name: model
author: fundament
short_description: What a controller play of fundament.network binds from the site model
description:
  - A thin wrapper over the model package, for the mesh plays that run on the controller,
    where no profile row projects a role's inputs.
  - C(mesh [provider]) gives C(fundament_model.mesh.mesh_inputs), the provider, its driver,
    the API base and the token's ref; C(mesh_wanted <provider> <seen>) gives
    C(fundament_model.mesh.mesh_wanted), the objects the model derives for the account whose
    ranges and peer addresses C(seen) lists.
  - The site comes from the play variable C(fundament_site_dir).
options:
  _terms:
    description: The query and its arguments.
    required: true
"""

EXAMPLES = r"""
- ansible.builtin.set_fact:
    mesh: "{{ lookup('fundament.network.model', 'mesh', '') }}"
"""

RETURN = r"""
_raw:
  description: The query's result, a mapping.
  type: list
  elements: dict
"""

from ansible.errors import AnsibleLookupError  # noqa: E402
from ansible.plugins.lookup import LookupBase  # noqa: E402
from ansible_collections.fundament.core.plugins.plugin_utils import (  # noqa: E402
    secret_store,
)


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        from fundament_model import ModelError, load_site
        from fundament_model.mesh import mesh_inputs, mesh_wanted

        queries = {"mesh": mesh_inputs, "mesh_wanted": mesh_wanted}
        if not terms or terms[0] not in queries:
            raise AnsibleLookupError(f"model: one of {', '.join(sorted(queries))}, got {terms}")
        try:
            site = load_site(secret_store.site_dir(variables or {}))
            return [queries[terms[0]](site, *terms[1:])]
        except (ModelError, TypeError, ValueError) as exc:
            raise AnsibleLookupError(f"model: {exc}") from None

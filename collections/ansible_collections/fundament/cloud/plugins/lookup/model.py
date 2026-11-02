from __future__ import annotations

DOCUMENTATION = r"""
name: model
author: fundament
short_description: What a controller play of fundament.cloud binds from the site model
description:
  - A thin wrapper over the model package, for the lifecycle playbooks that run on the
    controller, where no profile row projects a role's inputs.
  - C(provision <host>) gives C(fundament_model.provision_inputs), C(public_dns) gives
    C(fundament_model.public_dns_inputs), C(provider <provider> <account>) gives
    C(fundament_model.provider_credential), C(web_deploy <service>) gives
    C(fundament_model.web_deploy_inputs).
  - The site comes from the play variable C(fundament_site_dir).
options:
  _terms:
    description: The query and its arguments.
    required: true
"""

EXAMPLES = r"""
- ansible.builtin.set_fact:
    inputs: "{{ lookup('fundament.cloud.model', 'provision', host) }}"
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
        from fundament_model import (
            ModelError,
            load_site,
            provider_credential,
            provision_inputs,
            public_dns_inputs,
            web_deploy_inputs,
        )

        queries = {"provision": provision_inputs, "public_dns": public_dns_inputs,
                   "provider": provider_credential, "web_deploy": web_deploy_inputs}
        if not terms or terms[0] not in queries:
            raise AnsibleLookupError(f"model: one of {', '.join(sorted(queries))}, got {terms}")
        try:
            site = load_site(secret_store.site_dir(variables or {}))
            return [queries[terms[0]](site, *terms[1:])]
        except (ModelError, TypeError, ValueError) as exc:
            raise AnsibleLookupError(f"model: {exc}") from None

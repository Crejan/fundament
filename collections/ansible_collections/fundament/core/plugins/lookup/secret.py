from __future__ import annotations

DOCUMENTATION = r"""
name: secret
author: fundament
short_description: Read a secret from the site's store
description:
  - Returns the value of each ref, decoded by its slot's kind (C(text) and C(hash) as a
    string, C(record) as a dict of strings), as unsafe data that is never templated.
  - A C(blob) is never returned; deliver it with M(fundament.core.secret_file).
  - Only a ref a slot derives is read; any other is refused, whatever C(kind) says.
  - Only a ref derived for the task's host (C(inventory_hostname)) is read or tested, that
    is its own slots, its services' and its command accounts'. A delegated task looks up
    for the task's host, not the delegate.
  - On the controller (the implicit localhost) only a provider slot the run declares in
    C(fundament_play.controller_refs), which C(fundament play) writes; a converge declares
    none.
  - Bind a secret role input lazily, so it resolves only where a task uses it,
    C("{{ lookup('fundament.core.secret', '<ref>') }}"), never into every host's vars.
  - The site comes from the play variable C(fundament_site_dir).
  - Refused under C(ANSIBLE_DEBUG), which prints task arguments whatever C(no_log) says.
options:
  _terms:
    description: The refs.
    required: true
    type: list
    elements: str
  kind:
    description: The kind the task expects; must equal the slot's.
    type: str
    choices: [text, record, hash]
  exists:
    description: Return whether each ref is present instead of its value.
    type: bool
    default: false
"""

EXAMPLES = r"""
- name: Configure the admin password
  ansible.builtin.command: set-admin-password --stdin
  args:
    stdin: "{{ lookup('fundament.core.secret', 'service/idp/admin-password') }}"
  no_log: true
"""

RETURN = r"""
_raw:
  description: One value (or bool with exists) per ref.
  type: list
"""

from ansible.errors import AnsibleLookupError  # noqa: E402
from ansible.plugins.lookup import LookupBase  # noqa: E402
from ansible.utils.unsafe_proxy import wrap_var  # noqa: E402
from ansible_collections.fundament.core.plugins.plugin_utils import secret_store  # noqa: E402
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (  # noqa: E402
    debug_refusal,
    describe,
    store_for,
)

from fundament_secrets import parse_ref  # noqa: E402


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        self.set_options(var_options=variables, direct=kwargs)
        refusal = debug_refusal()
        if refusal:
            raise AnsibleLookupError(f"secret: {refusal}")
        try:  # every ref in the host's scope before the store is opened
            for ref in terms:
                if problem := secret_store.scope_refusal(variables or {}, str(parse_ref(ref))):
                    raise AnsibleLookupError(f"secret: {problem}")
        except AnsibleLookupError:
            raise
        except Exception as exc:
            raise AnsibleLookupError(f"secret: {exc}") from None
        try:
            store = store_for(variables or {})
        except Exception as exc:
            raise AnsibleLookupError(f"secret: {exc}") from None
        kind, exists = self.get_option("kind"), self.get_option("exists")
        out = []
        for ref in terms:
            try:
                ref = store.owner(ref)
                if exists:
                    out.append(store.exists(ref))
                    continue
                parsed = parse_ref(ref)
                store.derived(parsed)
                resolved = store.kind_of(parsed, kind)
                if resolved == "blob":
                    raise ValueError("a blob is delivered with fundament.core.secret_file, "
                                     "never returned")
                out.append(wrap_var(store.get(ref, resolved)))
            except Exception as exc:
                raise AnsibleLookupError(f"secret: {describe(store, ref, exc)}") from None
        return out

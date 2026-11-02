# fundament.core

The core collection of fundament: the host kit and the base roles, the
controller-side plugins of the secret store, and the product converge
with its controller-side plugins.

| Plugin | Kind | Documentation |
|---|---|---|
| `host_kit` | role | `doc/host/kit.md` |
| `site_role` | role | `doc/converge/site_role.md` |
| `secret` | lookup | `doc/secret-store/ansible.md` |
| `secret_file`, `secret_put`, `secret_init`, `secret_gate` | action | `doc/secret-store/ansible.md` |
| `site` | inventory | `doc/converge/index.md#the-inventory-plugin` |
| `preflight` | action | `doc/converge/index.md#convergeyml` |
| `report` | callback | `doc/converge/index.md#the-report` |
| `converge` | playbook | `doc/converge/index.md#convergeyml` |

Options of each plugin: `ansible-doc`. Paths are the product's `doc/`.

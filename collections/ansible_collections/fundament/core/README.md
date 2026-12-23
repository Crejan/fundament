# fundament.core

The core collection of fundament: what runs on the controller and any OS
would use unchanged. The controller-side plugins of the secret store, and
the product converge with its controller-side plugins. The host-side roles
and modules are `fundament.linux`, whose README states the rule. A module here
only documents the action of its name.

| Plugin | Kind | Documentation |
|---|---|---|
| `secret` | lookup | `doc/secret-store/ansible.md` |
| `secret_file`, `secret_put`, `secret_init`, `secret_gate` | action | `doc/secret-store/ansible.md` |
| `site` | inventory | `doc/converge/index.md#the-inventory-plugin` |
| `preflight` | action | `doc/converge/index.md#convergeyml` |
| `controller_files` | action | `doc/core.md#controller_files` |
| `controller_wheels` | action | `doc/core.md#controller_wheels` |
| `controller_release` | action | `doc/core.md#controller_release` |
| `site_ca_sign` | action | `doc/core.md#site_ca_sign` |
| `iptables_persisted` | filter | whether the rule file the boot restores holds what runs now, per table |
| `report` | callback | `doc/converge/index.md#the-report` |
| `compact` | callback | `doc/converge/index.md#the-output` |
| `converge` | playbook | `doc/converge/index.md#convergeyml` |

Options of each plugin: `ansible-doc`. Paths are the product's `doc/`.

# fundament.cloud

A rented machine's life from the controller and what sets it apart on the host: the Verda driver, the
IONOS public zone, the tunnel hub's firewall and the golden image of a booked node. Documentation:
`doc/cloud.md`. Options of each role: `ansible-doc -t role`.

| Role | What it does |
|---|---|
| `verda_provision` | Creates or finds an instance by hostname, from a controller play |
| `ionos_dns_zone` | Reconciles the public zone against the model, from a controller play |
| `ionos_dns_record` | Upserts or withdraws one dynamic record, from a controller play |
| `hetzner_dns_zone` | Reconciles a Hetzner zone through community.dns's record-set modules, from `sync_public_dns` |
| `hetzner_dns_record` | Sets or withdraws one dynamic record set at Hetzner, from `provision` and `delete_cloud_vm` |
| `cloud_hub_firewall` | The hub's own firewall in raw iptables; profile `cloud-hub` |
| `cloud_node_image` | The substrate of a node's image; profile `cloud-node` |
| `booking` | The estate's booking service (`python/booking`) on its `cloud-booking` host |
| `node_anchor` | The anchor's half of the booking peer push, on its `node-anchor` host |

| Playbook | Variables | What it does |
|---|---|---|
| `provision` | `host` | The instance from its placement, then its dynamic public names |
| `delete_cloud_vm` | `host` | Deletes the instance and its volumes, then withdraws its dynamic public names |
| `list_cloud_bases` | `provider`, `account` | Prints the base images |
| `sync_public_dns` | none | Reconciles the public zone |
| `web_deploy` | `service` | Builds a static site's source and mirrors it onto its web-hosting provider, dry run first |
| `build_cloud_node_image` | `host`, `version` | Bakes the golden image on the builder |
| `update_cloud_node` | `host`, `ansible_host` | The user layer on a running node; no command starts it |

| Plugin | Kind | What it does |
|---|---|---|
| `verda_instance`, `verda_image_info` | module | The provider's API, `module_utils/verda.py` |
| `ionos_dns_plan` | filter | The zone's reconcile plan |
| `model` | lookup | What a controller play binds from the site model |

The driver names a vendor, not a customer: a provider's `driver` selects it. Paths are the product's `doc/`.

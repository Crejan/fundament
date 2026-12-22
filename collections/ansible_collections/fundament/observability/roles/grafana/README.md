# grafana

The dashboard server; dashboards arrive as contributions.

Inputs: `meta/argument_specs.yml`. Bound from the model: `grafana_prometheus_url`, `grafana_alertmanager_url`, `grafana_loki_url`, `grafana_topology_exporter_url`, `grafana_dashboards`, `grafana_admin_password`, `grafana_oauth_realm_url`, `grafana_oauth_client_id`, `grafana_oauth_client_secret`, `grafana_oauth_role_attribute_path`.

Traps:

- The server's usage reporting, update checks (Grafana and plugins) and feedback links are off in the configuration: they would contact the vendor with no word of the site. A new Grafana may add a setting of its own; the names were read at 13.4.0.
- A bind-mounted data directory lands root-owned over the package's: the role re-owns it.
- The admin password only takes effect on first start.
- A dashboard id with no file here is reported, not rendered.
- The repository's key is refused unless its text has the sha256 the role pins (`vars/main.yml`; the same key in grafana, loki and promtail). A rotated key stops the run with both hashes: update the pin in the three roles after comparing the new fingerprint, never switch the check off.

# topology_exporter

Shapes LLDP and bond metrics into a node graph for the dashboards.

Inputs: `meta/argument_specs.yml`. Bound from the model: `topology_exporter_kit_prefix`, `topology_exporter_prometheus_url`, `topology_exporter_listen_port`.

Traps:

- Only interfaces named by the prefixes are graphed; management NICs would add fake neighbours.

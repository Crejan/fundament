# node_exporter

The host exporter and the two-tier textfile collector runner.

Inputs: `meta/argument_specs.yml`. Bound from the model: `node_exporter_textfile_dir`, `node_exporter_kit_prefix`, `node_exporter_allow_from`, `node_exporter_systemd_units`, `node_exporter_listen_address`, `node_exporter_restart`, `node_exporter_collectors`, `node_exporter_mountstats`.

Traps:

- A collector ships no timer: it is a wrapper in a tier directory, and one hung collector never blocks the tier.
- The systemd collector runs only with an include regex: unrestricted it emits every unit times five states.
- A collector flag given twice stops the exporter (its flag parser refuses a repeated flag): the load refuses `--collector.mountstats` in `node_exporter_extra_args`, the binding gives it.
- A listener bound to a tunnel address starts after the tunnel (node_exporter_after) and retries the bind.

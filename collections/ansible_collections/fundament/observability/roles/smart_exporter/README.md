# smart_exporter

SMART health as a slow-tier collector, and self-test timers.

Inputs: `meta/argument_specs.yml`. Bound from the model: `smart_exporter_textfile_dir`,
`smart_exporter_alerted`.

Traps:

- Attribute polling only reads what the drive knows; a self-test makes it re-read its media.
- smartd goes off only where a metrics server scrapes the host and the `smart` pack's alerts
  reach a receiver (`smart_exporter_alerted`): the pack replaces its mail. Elsewhere it is enabled and started, one an earlier
  converge switched off too, under the first of `smartmontools.service` and `smartd.service` the
  release ships. A host where smartd finds no disk to watch fails that start. Where its mail
  goes: `doc/observability.md#smart-warnings`.

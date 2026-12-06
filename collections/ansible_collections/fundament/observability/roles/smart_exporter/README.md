# smart_exporter

SMART health as a slow-tier collector, and self-test timers.

Inputs: `meta/argument_specs.yml`. Bound from the model: `smart_exporter_textfile_dir`.

Traps:

- Attribute polling only reads what the drive knows; a self-test makes it re-read its media.
- smartd stays off, under whichever of `smartmontools.service` and `smartd.service` the
  release ships: the timer and the rules replace its local mail.

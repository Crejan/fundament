# loki

The log store, single tenant on the filesystem.

Inputs: `meta/argument_specs.yml`. Bound from the model: `loki_retention_period`, `loki_alertmanager_url`.

Traps:

- The package creates the user but no group: the role makes one so the data tree has a real owner.

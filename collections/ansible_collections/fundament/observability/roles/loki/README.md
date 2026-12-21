# loki

The log store, single tenant on the filesystem.

Inputs: `meta/argument_specs.yml`. Bound from the model: `loki_retention_period`, `loki_alertmanager_url`.

Traps:

- The package creates the user but no group: the role makes one so the data tree has a real owner.
- The repository's key is refused unless its text has the sha256 the role pins (`vars/main.yml`; the same key in grafana, loki and promtail). A rotated key stops the run with both hashes: update the pin in the three roles after comparing the new fingerprint, never switch the check off.

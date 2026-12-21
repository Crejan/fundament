# promtail

Ships the log archive's tree to the log store.

Inputs: `meta/argument_specs.yml`. Bound from the model: `promtail_loki_url`.

Traps:

- The account joins adm: the archive's files are 0640, group adm.
- The labels come from the path, so the path layout is log_aggregator's contract.
- The repository's key is refused unless its text has the sha256 the role pins (`vars/main.yml`; the same key in grafana, loki and promtail). A rotated key stops the run with both hashes: update the pin in the three roles after comparing the new fingerprint, never switch the check off.

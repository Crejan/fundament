# promtail

Ships the log archive's tree to the log store.

Inputs: `meta/argument_specs.yml`. Bound from the model: `promtail_loki_url`.

Traps:

- The account joins adm: the archive's files are 0640 syslog:adm.
- The labels come from the path, so the path layout is log_aggregator's contract.

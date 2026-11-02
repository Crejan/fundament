# log_aggregator

Receives remote syslog and files it per host.

Inputs: `meta/argument_specs.yml`. Bound from the model: `log_aggregator_tcp_port`, `log_aggregator_retention_days`.

Traps:

- Lines are filed under the sender-claimed host name: the archive trusts the segment.

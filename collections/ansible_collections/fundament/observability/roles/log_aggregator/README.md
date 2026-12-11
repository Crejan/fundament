# log_aggregator

Receives remote syslog and files it per host.

Inputs: `meta/argument_specs.yml`. Bound from the model: `log_aggregator_tcp_port`, `log_aggregator_udp_port`, `log_aggregator_retention_days`.

Traps:

- UDP is received only where the service declares a udp endpoint (`log_aggregator_udp_port` 0 loads no imudp).
- The archive belongs to who rsyslog writes as: `syslog` on Ubuntu, `root` on Debian, whose
  package creates no such user.
- Lines are filed under the sender-claimed host name: the archive trusts the segment.

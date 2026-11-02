# syslog_client

Forwards the host's logs to the site's log sink.

Inputs: `meta/argument_specs.yml`. Bound from the model: `syslog_client_server`, `syslog_client_server_port`, `syslog_client_transport`.

Traps:

- Transport tls and pull are model values: this role renders plain-tcp and refuses tls, pull has no client row.

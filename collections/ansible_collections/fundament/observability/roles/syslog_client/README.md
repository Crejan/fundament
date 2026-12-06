# syslog_client

Forwards the host's logs to the site's log sink.

Inputs: `meta/argument_specs.yml`. Bound from the model: `syslog_client_server`, `syslog_client_server_port`, `syslog_client_transport`.

Traps:

- Transport tls and pull are model values: this role renders plain-tcp and refuses tls, pull has no client row.
- OpenSSH from 9.8 (Ubuntu 26.04, Debian 13) logs a session as `sshd-session`, the listener as `sshd`: both are forwarded.

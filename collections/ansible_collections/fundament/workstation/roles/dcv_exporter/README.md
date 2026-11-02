# dcv_exporter

DCV's sessions and the seat's reservation as textfile metrics: `dcv_server_*`, `dcv_session*`,
`fundament_reservation_*`.

Inputs: `dcv_exporter_textfile_dir` (bound), `dcv_exporter_collector_dir`.

Traps: a reservation has no end, so `fundament_reservation_expires_timestamp` is the connect
token's. The label set stays stable with empty strings. The seat manager's account and its sudoers
are the manager satellite's, not here.

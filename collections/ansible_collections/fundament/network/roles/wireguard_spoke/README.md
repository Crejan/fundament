# wireguard_spoke

A VM dialling out to a WireGuard hub with a configuration the operator wrote and keeps in the
store (slot `host/<host>/wireguard-config`, class `wireguard-spoke`).

Inputs: bound `wireguard_spoke_config`; `wireguard_spoke_interface`.

Traps: an outbound dial needs no inbound rule, so this can be the first role on a public address.
`flush_handlers` puts a changed tunnel in place before anything later depends on it. The role
never makes a key.

# node_anchor

The anchor's half of the booking peer push, where an estate's `node-anchor` service is. The
booking host sends the open bookings' peers to the `anchor-sync` account; its forced command
`fundament-anchor-sync` refuses any set that is not well-formed inside the pool and hands it to
`sudo -n fundament-anchor-apply apply` (grant `anchor-apply`), which reconciles the interface and
persists what applied. `fundament-anchor-replay.service` replays that set after wg-quick.

Inputs: all bound by `bind_node_anchor`; the account name is the model's.

Traps: `wg set` peers are runtime-only and a wg-quick restart drops them, so the unit is `PartOf`
it and the role replays unconditionally. The interface is not this role's: its wg-quick
configuration must exist first. Only peers the state file listed are ever removed. The grant is
rendered by the identity roles, so the push lands only where admin_keys runs.

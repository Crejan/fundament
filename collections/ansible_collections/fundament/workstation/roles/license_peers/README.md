# license_peers

The booking-managed WireGuard peer set on the host owning the licensing `wg0`: `apply` over a forced
SSH command, `replay` after wg-quick. Its row is on the class `license-tunnel`; the booking service
is the cloud collection's.

Inputs: `license_peers_kit_prefix` (bound), `license_peers_booking_key`,
`license_peers_management_public_key`, `license_peers_management_address`.

Traps: `wg set` peers are runtime-only and a wg-quick restart drops them, so the unit is `PartOf` it
and the role replays unconditionally. The helper only touches peers its own file has listed. Stdout
is the booking service's reply.

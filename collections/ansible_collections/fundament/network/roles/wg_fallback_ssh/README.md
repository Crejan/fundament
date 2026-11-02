# wg_fallback_ssh

The break-glass door of an internet-facing VM: public SSH opens when one peer's handshake is
absent and closes when it returns. Metrics: `wg_fallback_open{interface,port}`,
`wg_fallback_handshake_age_seconds{interface}` (absent, not a sentinel, with no handshake).

Inputs: per host `wg_fallback_ssh_peer` and `wg_fallback_ssh_backend`; bound kit prefix and
textfile directory; the tick, grace and rule identity by level.

Traps: one peer decides, a hub also carries other peers. The desired state is enforced on every
tick and read back from the firewall, so a role that removes the `ufw` rule is survivable. The
state file stays on `/run`. A command that does not answer reads as a shut door, which is the
direction that opens it while the tunnel is down. A failed metric write fails the run: a stale
`wg_fallback_open 0` would hide an open door.

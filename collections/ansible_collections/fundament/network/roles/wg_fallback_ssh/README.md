# wg_fallback_ssh

The break-glass door of an internet-facing VM: public SSH opens when the way in is lost and closes
when it returns. The way in is one peer's WireGuard handshake (`wg_fallback_ssh_peer`), the IKEv2
responder the host itself is (`wg_fallback_ssh_unit`, bound there), or both: the door opens when any
the host names is lost. On a cloud VM the runner dials it by itself (the converge guide, the way to
a cloud VM). Metrics: `wg_fallback_open{interface,port}`,
`wg_fallback_handshake_age_seconds{interface}` (absent, not a sentinel, with no handshake or no peer).

Inputs: per host `wg_fallback_ssh_peer` and `wg_fallback_ssh_backend`; bound `_unit`, kit prefix and
textfile directory; the tick, grace and rule identity by level.

Order: phase `access`, ahead of every firewall role (the profile table's `after`). The role installs
the backend's tool, takes one tick of the watchdog and waits for it, so the door stands before
public SSH is shut and a converge that fails later can be run again. The tick fails the host where a
way in is lost and the door cannot be opened.

A converge holds the door: the role touches a marker (`wg_fallback_ssh_hold_file`, on `/run`) and the
play's last task on the host (`release.yml`, the post_tasks of `fundament.core.converge`) removes it and
takes one tick, which shuts public SSH where the responder runs. While the marker is younger than
`wg_fallback_ssh_hold_seconds` the watchdog opens a door and never shuts one, so a run that still has
work on the host never needs a new connection after the shutting; a converge that died leaves the door
open for that long.

Every tick the watchdog also deletes each `INPUT` rule that carries its tag and is not the current
spec (the port and the tag as set now), so a changed port leaves no old door. A changed tag leaves the
old rule to the host's firewall role, which keeps only the rule of the tag it is bound to.

Traps: one peer decides, a hub also carries other peers. The desired state is enforced on every
tick and read back from the firewall, so a role that removes the `ufw` rule is survivable. The
state file stays on `/run`. `ufw_base` deletes an unscoped SSH rule, the `ufw` door among them: the
next tick puts it back while the way in is lost. A command that does not answer reads as a shut door, which is the
direction that opens it while the way in is down; `systemctl is-active` answering anything but
`active`, or not at all, is a responder that does not run. The grace period applies to the handshake
only: a responder that is not active opens the door on the next tick, since nothing blips a unit
that runs. A failed metric write fails the run: a stale `wg_fallback_open 0` would hide an open door.

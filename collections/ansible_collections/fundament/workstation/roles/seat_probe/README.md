# seat_probe

Whether the DCV seat of a host is in use, asked before something ends its console session. The
module `fundament.workstation.seat_probe` answers; the role sets `seat_probe_seat` (the reason,
empty when idle) and `seat_probe_blocks` (busy and not forced) for the play that includes it.

Inputs: `seat_probe_variant` (`workstation`, `cloud-node`; a class value), `seat_probe_force`.

A workstation counts the seat helpers' reservation record and a live DCV session of a real user
(uid >= 1000); a cloud node only the live session, and only once its first boot wrote the
personalised marker, so a bake's own session never stops it.

Traps: absent or unreadable machinery reads as idle, never as busy. A reservation never expires,
which is why a cloud node ignores it. The module runs on Ansible's interpreter, not the host kit's:
a baked node carries no kit.

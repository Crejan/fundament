# acme_run_timer

On the Proxmox node that carries the issuer container: a daily persistent timer starts it, waits
up to 60 s for systemd inside, and triggers its `acme-run.service`, which powers it off afterwards.

Inputs: bound `acme_run_timer_vmid`; the schedule is a default.

Traps: `pct` only, so a Proxmox parent; the row holds only for an issuer container of such a node.
Any other issuer host stays up and has the timer of `acme_issuer` itself. A container the node
starts is `presence: ephemeral`, so monitoring does not alert on it being down.

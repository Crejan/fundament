# acme_run_timer

On the Proxmox node that carries the issuer container: a daily persistent timer starts it, waits
up to 60 s for systemd inside, and triggers its `acme-run.service`, which powers it off afterwards.

Inputs: bound `acme_run_timer_vmid`; the schedule is a default.

Traps: `pct` only, so a Proxmox parent. An issuer outside a container is refused by its binding.
The issuer's host is `presence: ephemeral`, so monitoring does not alert on it being down.

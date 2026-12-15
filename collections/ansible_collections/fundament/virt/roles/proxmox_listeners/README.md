# proxmox_listeners

A Proxmox node that is a cloud hub: its management daemons listen on the tunnel address, not on every
address. pveproxy (tcp 8006) and spiceproxy (tcp 3128) read `LISTEN_IP` from `/etc/default/pveproxy`
and are restarted on a change, ordered after the tunnel's unit by a drop-in; postfix is set to
loopback-only where installed; `rpcbind.service` and `rpcbind.socket` are masked. More:
`doc/virt.md#proxmox_listeners`.

Inputs: bound by `bind_proxmox_listeners` (the host's own address on the tunnel, the tunnel's unit,
whether rpcbind goes).

Traps: the time between the install of the Proxmox packages and this role's bind is covered by the
hub's firewall, which stands before the install (phase `access`; the install refuses without the
default drop), and nothing else guards it. The install preseeds postfix as local only; this role
holds that at every converge. The drop-in is `Wants`, never `Requires`: a
tunnel restart must not stop the web interface that is the way back in. pvedaemon (127.0.0.1:85) and
pmxcfs (no TCP socket) need nothing; corosync listens only where a cluster wrote
`corosync.conf`, on the ring addresses the cluster role states. Never ssh: sshd stays on every
address, the hub's firewall and the fallback door scope it. The list of what is left listening is
`fundament.cloud.cloud_hub_listener_check`'s, run last.

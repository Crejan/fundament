# proxmox_firewall

A Proxmox node's own firewall, pve-firewall with its iptables backend: `cluster.fw` (the
datacenter's switch, the `management` IP set) and the node's `host.fw` (its switch, ndp, the
conntrack option, its rules from the model, deny before allow, both families, ICMP included),
both written whole. Beside them one guest file per fenced guest of the node (`<vmid>.fw`: `policy_out:
DROP`, the guest's outbound set as `OUT` rows, no `IN`), only where the datacenter level is to be on;
the NIC flag is `lxc_container`'s and `proxmox_vm`'s. More: `doc/virt.md#proxmox_firewall`.

Inputs: `proxmox_firewall_enable` (`none`, `datacenter`, `node`; default `none`),
`proxmox_firewall_hand_check` (the date of the recorded read-only hand check) and
`proxmox_firewall_take_over` (the date the site took the files over), per node;
`_conntrack_allow_invalid`; the rest bound by `bind_proxmox_firewall`.

Traps: nothing goes on by default, and nothing goes on before the hand check of `doc/virt.md`
is recorded and its date stands beside the switch. A `cluster.fw` or `host.fw` the product did
not write (no first line naming the role: a hand, the GUI or pvesh wrote it) is never replaced,
whatever its enable, at `none` too: the role refuses before any write, naming it and `cat
<file>`, until the site states `proxmox_firewall_take_over: "YYYY-MM-DD"` beside the switch; a
file changed after that day (UTC) is refused again until the date is renewed, guest files too.
A file that is there and cannot be read fails the run. A file with that line is the product's: the model switches it on and off. Before a level goes on it
refuses a guest `.fw` with enable 1 or a NIC with `firewall=1` that the product did not write (a flag whose `<vmid>.fw` carries the product's first line, on
any member of a cluster, is the product's), a `pve-firewall localnet` other
than the model's network, rules without a NIC-wide ssh allow, and a compile warning; then a
transient timer copies the product's file with enable 0 back unless a fresh ssh connection (and
on a cluster member the quorum and the corosync links) proves the node reachable. While a guest
is fenced and the datacenter level is to be on, a compile warning fails the run at once and so
does a `pve-firewall` that is not active.
The status probe, the compile check, the localnet check and the rule order the model relies on hold for the classic backend only; `host.fw` states `nftables: 0`.

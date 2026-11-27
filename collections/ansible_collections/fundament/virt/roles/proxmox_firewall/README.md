# proxmox_firewall

A Proxmox node's own firewall, pve-firewall with its iptables backend: `cluster.fw` (the
datacenter's switch, the `management` IP set) and the node's `host.fw` (its switch, ndp, the
conntrack option, its rules from the model, deny before allow, both families, ICMP included),
both written whole. No guest firewall file, no NIC flag. More: `doc/virt.md#proxmox_firewall`.

Inputs: `proxmox_firewall_enable` (`none`, `datacenter`, `node`; default `none`) and
`proxmox_firewall_hand_check` (the date of the recorded read-only hand check), per node;
`_conntrack_allow_invalid`; the rest bound by `bind_proxmox_firewall`.

Traps: nothing goes on by default, and nothing goes on before the hand check of `doc/virt.md`
is recorded and its date stands beside the switch. Before a level goes on the role refuses a
guest `.fw` with enable 1 or a NIC with `firewall=1`, a `pve-firewall localnet` other than the
model's network, rules without a NIC-wide ssh allow, and a compile warning; then a transient
timer reverts the level unless a fresh ssh connection (and on a cluster member the quorum and
the corosync links) proves the node reachable. A cluster's members switch the datacenter
alike. A hand edit of either file is replaced.

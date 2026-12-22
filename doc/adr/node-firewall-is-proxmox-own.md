---
id: node-firewall-is-proxmox-own
title: A Proxmox node's firewall is Proxmox's own, written whole from the model and switched on by the site node by node
date: 2026-12-03
status: accepted
---

# A Proxmox node's firewall is Proxmox's own, written whole from the model and switched on by the site node by node

## Context

The model derives inbound rules for a Proxmox node like for any host, and a converge must
enforce them without cutting a cluster, stranding the operator or breaking the guests' traffic.
`ufw_base` does not fit a node: it leaves the forward policy at drop, which cuts routed NAT
and, with bridge netfilter loaded, bridged guest frames, and it knows nothing of a cluster.

The operator chose on 2026-11-27 Proxmox's own firewall, with the datacenter firewall switched
on and `cluster.fw` and each node's `host.fw` written by the product, over an input-only
nftables table of the product's own beside a datacenter firewall that stays off. This record
holds that choice and the design built around it. Home text:
[../virt.md#proxmox_firewall](../virt.md#proxmox_firewall) and
[../operate/switch-node-firewall.md](../operate/switch-node-firewall.md).

## Decision

- `fundament.virt.proxmox_firewall` writes the datacenter's `cluster.fw` and the node's
  `host.fw` whole, as files in pmxcfs, so no API token is needed. The backend is the classic
  iptables one and the files state it (`nftables: 0`, `policy_in: DROP`, `policy_out: ACCEPT`).
- A node's inbound rules are the model's host rules, deny before allow, both families, ICMP
  included. What a cluster and its management need is in the model as implicit flows, so the
  lock states it: kind `cluster` (corosync, ssh and the API between members, the members to
  the quorum device) and kind `pve-management` (the proxy, console and migration ports from
  the node's local segment, the admin sources and the controller).
- Guests keep their own firewall. The product writes no guest firewall file and no NIC flag.
- The site switches on, per node: `proxmox_firewall_enable` is `none` (the default),
  `datacenter` (only the guests' path changes) or `node` (the node's input too). The members
  of a cluster are all `none` or none is. A level needs the date of the node's recorded
  read-only check beside it.
- A firewall file without the product's first line is never replaced, at `none` either, until
  the site states the date it read the file and accepted the replacement.
- Before a level goes on, in the dry run too, the role refuses a guest firewall that would come
  to life, another node whose input the datacenter switch would turn on, a local network other
  than the model's, rules without a NIC-wide ssh allow and a compile warning.
- A switch runs under a transient timer on the node that puts the level back after 5 minutes.
  Only a probe stops it: the rules applied, a fresh ssh connection from the controller, and on
  a cluster member quorum and no disconnected corosync link.
- The first run on a live node or cluster is the operator's: the lock, every node at `none`,
  the `datacenter` stage watched for a day, then one node at a time, a non-master first, each
  followed by a hand check.

## Consequences

- At a repin the lock shows the node's rules, and a node left off is a finding and a
  `host <node> firewall off` line until the site switches it on or accepts it. What a node
  holds in its own firewall files shows only at the first converge, as the refusal.
- The `datacenter` stage already changes the guests' path: Proxmox turns bridge netfilter on,
  so bridged frames pass connection tracking, which drops invalid packets. Neither the revert
  nor switching off turns it back; a reboot or reapplying the sysctl file does. A routing guest
  with asymmetric paths needs `proxmox_firewall_conntrack_allow_invalid`.
- A node answers ping only where a flow pings it.
- A cluster switches a level only with every member up: each node writes its own `host.fw`,
  and the link probe fails on a member that is down, so the timer puts the level back. This is
  read from the sources of the role and of corosync 3.1.9, not run on a cluster.
- The dry run shows the file diffs and the refusals; it compiles what the node holds, not the
  files it would write.
- A move to the nftables backend is a new decision: there Proxmox's built-in allows come
  before the product's rules, corosync is open from any source, and the probe and the
  refusals are written for the classic backend.
- Rejected, `ufw_base` on a node: see Context; it is also additive, so a removed flow keeps
  its rule.
- Rejected, an nftables table of the product's own: a second filter beside Proxmox's, unseen
  in its interface and without its cluster allows.
- Rejected, writing through the API: it needs a token, one more secret for files a root
  session writes.
- Rejected, writing the model's prefix over Proxmox's `local_network` alias: a node that
  detects another network has a name or an address the model does not state, so the role
  refuses.
- Open: no level has been switched on on any node. The chain order and the bridge netfilter
  switch are read from the source of pve-firewall 6.0.4 and confirmed by reads on one node;
  not run: Proxmox parsing the files' first line, the revert's copy into pmxcfs, the output
  strings the probe reads, the ICMPv6 and `ndp` options and the reset of the ssh connection.
- Implemented in `fundament.virt.proxmox_firewall`, `fundament_model.bindings`
  (`bind_proxmox_firewall`, `node_firewall_rules`) and `fundament_model.derived` (the kinds
  `cluster` and `pve-management`).

## Corrections

- 2026-12-17: the statement that the product writes no guest firewall file and no NIC flag holds only for a
  guest the model does not fence. For a guest that states `outbound: fenced` the node writes its
  guest file and the guest's NICs carry `firewall=1`; the decision (the node's firewall is
  Proxmox's own, inbound stays in the guest) stands.
- 2026-12-22: `ufw_base` is no longer additive: it deletes the rules it marked that the model no
  longer states. The other reasons for rejecting it on a node stand.

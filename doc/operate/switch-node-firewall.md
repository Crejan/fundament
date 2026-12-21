# Switch on a node's firewall

*Task.*

A Proxmox node's own firewall is Proxmox's (pve-firewall), written by
`fundament.virt.proxmox_firewall`: off on every node until the site switches it on, node by
node, in a window the site agrees on. Nothing goes on before the read-only hand check on one
node is recorded and its date stands beside the switch. The first run on a live node or cluster
is the operator's ([../virt.md#proxmox_firewall](../virt.md#proxmox_firewall)).

## Files

- `hosts/<node>.yml` `params`, per node (or a class in `catalogue/profiles.yml`):
  `fundament.virt.proxmox_firewall.proxmox_firewall_enable` (`none`, `datacenter`, `node`) and
  `fundament.virt.proxmox_firewall.proxmox_firewall_hand_check` (`"YYYY-MM-DD"`, quoted); where
  a node's `cluster.fw` or `host.fw` holds hand content,
  `fundament.virt.proxmox_firewall.proxmox_firewall_take_over` (`"YYYY-MM-DD"`, the date the
  operator read it and accepted its replacement). Every member of a cluster is `none`, or none
  is.
- `policy.lock`: the node's lines come back once the role writes its firewall, with the implicit
  kinds `cluster` and `pve-management`, and `host <node> firewall off` while the node level is off.
- The record of the hand check: the site's own pages or the tracker.

## Commands

In this order. The agent runs the first two rows and writes the rest out for the operator.

| Step | Who | Command | Expect |
|---|---|---|---|
| Lock | agent | `fundament flows`, review, `--apply`, commit | the nodes' `host` lines, `implicit cluster` and `implicit pve-management` lines, `host <node> firewall off` |
| Check | agent | `fundament check` | one `the default of fundament.virt.proxmox_firewall sets the firewall off` line naming the nodes |
| Hand check | operator, on one node, as root | the product-wide reading (once, on one node of the site), then the five node-check commands of [../virt.md#the-hand-check](../virt.md#the-hand-check) on each node | outputs recorded with property, date, product commit and node; nothing changes |
| Prepare | operator | `fundament converge --limit <node> --tags fundament.virt.proxmox_firewall`, every node, switch `none` | each `host.fw` written with `enable: 0`; nothing changes on the node. A refusal naming `cat /etc/pve/firewall/cluster.fw` or `cat /etc/pve/nodes/<node>/host.fw` means a file without the product's first line (hand content, a GUI or `pvesh` edit, a level switched on by hand): read the file there, then the agent states `proxmox_firewall_take_over` with that date, commits, and the operator converges again |
| Stage | agent | every node: `proxmox_firewall_enable: datacenter` and the hand check's date; commit | `fundament check` without the hand check line |
| Dry run | operator | `fundament converge --limit <node> --check --diff --tags fundament.virt.proxmox_firewall` | the `cluster.fw` and `host.fw` diffs, the compile's output, `the real run switches the datacenter firewall on`; no refusal |
| Stage run | operator | the same without `--check`, every node of the cluster in one run | `cluster.fw` enable 1, `host.fw` enable 0; the timer stopped after the probe |
| Watch | operator | a day: one guest per bridge, the NAT guests' egress, `journalctl -u pve-firewall` | guests as before |
| One node | agent | that node: `proxmox_firewall_enable: node`; commit; a non-master first | `policy.lock` loses `host <node> firewall off` |
| Dry run | operator | `fundament converge --limit <node> --check --diff --tags fundament.virt.proxmox_firewall` | `host.fw` enable 0 to 1, `the real run switches the node's input firewall on` |
| Node run | operator | the same without `--check`, a second ssh session to the node open | the timer started, the probe's fresh ssh, `pvecm status` quorate, links connected, the timer stopped |
| Hand check | operator | per node, recorded with commit and date | from outside the admitted set 8006 and 22 do not answer, from an admin source they do; quorate; guests and NAT egress work; after a reboot the firewall is on and `rules.v4` restored the NAT |

Then the next node. A refusal names what it found and the command that shows it: a
`cluster.fw` or `host.fw` the product did not write (before any write, at `none` too), a guest
firewall file with `enable: 1` or a NIC with `firewall=1`, before the stage another node whose
`host.fw` is not `enable: 0` (converge it at `none` first), a `local_network` other than the
model's, rules without a NIC-wide ssh allow, a compile warning, a missing hand check date.

## Who does what

- **Agent:** the switch and the date in the site, the lock, the commits; the operator's list of
  runs, node by node, each written out.
- **Operator:** the hand check, the window, each run, the second ssh session and the GUI while a
  node switches. If a probe fails the timer switches the level off within
  5 minutes; to keep it after checking by hand, on the node:
  `systemctl stop fundament-node-firewall-revert.timer`.

## Concept page

[../virt.md#proxmox_firewall](../virt.md#proxmox_firewall); the kinds:
[../model/policy.md#the-kinds](../model/policy.md#the-kinds).

## Not needed

The nftables backend, the guests' own firewall files, Aerleon.

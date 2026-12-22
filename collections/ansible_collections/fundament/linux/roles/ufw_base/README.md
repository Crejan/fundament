# ufw_base

Default-deny firewall for a machine or VM reached only over the network. A container's
firewall is the hypervisor's to set; a Proxmox node's own is `fundament.virt.proxmox_firewall`'s
(ufw's forward policy would cut its guests).

Inputs: `ufw_base_enabled` (class or host); `ufw_base_rules`, bound from the host's flows
(`policy.flows_to`): one row per rule, ICMP left to ufw's own before.rules, the rule's
destination address not rendered (a rule holds on every address of the host).

Traps: enabling without a NIC-wide port 22 strands the host (refused; a rule on all ports
counts, a port range does not). A `deny` ahead of an `allow` relies on the rule order at
first insert. The jail's nftables bans work beside ufw.

The host admits only what the model states: every rule the role writes carries the ufw comment
`fundament:ufw_base:<12 hex of its words>`, the stated rules are written first, and then each rule
that carries the mark and is not stated is deleted (`ufw show added` is the list, `ufw delete` the
act). A rule without the mark is never deleted: it is listed in the run's output ("delete by hand if
the model no longer states it"). The first converge of this release re-marks, in place and without
a gap, every older rule the model still states, so what it lists is what the model does not state:
an operator's rule, another role's, or one an older release wrote for a flow that has gone. `--check`
prints the rules to add or mark, the marked rules to delete and the unmarked ones; a rule the
real run will mark is still unmarked there, so only the real run's list is exact. The mark stands
in ufw's comment, so a rule an operator re-adds by hand with a comment of their own is theirs from
then on. A converge started from an address that only a rule the model dropped admitted is not
guarded: a CIDR is not compared.

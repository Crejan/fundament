# ufw_base

Default-deny firewall for a machine or VM reached only over the network. A container's
firewall is the hypervisor's to set; a Proxmox node's own is `fundament.virt.proxmox_firewall`'s
(ufw's forward policy would cut its guests).

Inputs: `ufw_base_enabled` (class or host); `ufw_base_rules`, bound from the host's flows
(`policy.flows_to`): one row per rule, ICMP left to ufw's own before.rules, the rule's
destination address not rendered (a rule holds on every address of the host).

Traps: enabling without a NIC-wide port 22 strands the host (refused; a rule on all ports
counts, a port range does not). ufw is additive: a flow removed from the model leaves its
rule until an operator deletes it. A `deny` ahead of an `allow` relies on the rule order at
first insert. The jail's nftables bans work beside ufw.

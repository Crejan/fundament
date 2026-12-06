# network_interfaces

Pins the physical ports (`interface_pinning`), writes `/etc/netplan/01-network.yaml` and applies on
change. The uplink, a bond's members with it, is systemd-networkd's, its units pinned in
`/etc/systemd/network`; NetworkManager keeps the other ports, systemd-resolved the names, and
NetworkManager's list of unmanaged devices names the uplink and the types `wireguard`, `dummy` and
`loopback`. A udev rule rebuilds a bond uplink that was removed. Every other file in `/etc/netplan`
goes except a connection NetworkManager saved (`90-NM-*.yaml`, on Ubuntu its only copy) that
touches neither a port with a stanza nor anything on the uplink.

Inputs, all bound from `fundament_model.netconfig`: `network_interfaces_pins`,
`network_interfaces_netplan`, `network_interfaces_uplink`. Set by level:
`network_interfaces_bond_parameters` (the switch decides) and
`network_interfaces_unmanage_bmc_nic` (a hardware row).

Traps: a bond's MAC is pinned to member 0's, or lease and reservation flip across reboots; the
binding refuses a bond without one. A port with no stanza stays out of netplan on purpose: a declared
NIC gets a profile a user's nmcli would fight. A secondary stanza is `optional`, or an unplugged
cable holds the boot; its `dhcp` is IPv4 only. `netplan apply` drops the session: async, reset,
wait, then read the job; check mode skips it. NetworkManager must not read its list before netplan
has given the uplink away: the file notifies no reload. A cutover of the uplink to a bond wants a
dead man's switch (an `at` job restoring the old netplan).

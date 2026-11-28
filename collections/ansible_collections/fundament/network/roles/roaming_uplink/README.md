# roaming_uplink

A travelling node's egress uplink, whatever appears: systemd-networkd leases IPv4 on any USB
Ethernet port or tether but the home ports (metric 200) and on any radio iwd joins on site (metric
600); the table `inet fundament_uplink`, loaded by `fundament-uplink-fence.service`, admits nothing
new from the uplink and masquerades the node's NAT sources out of it, the only traffic forwarded
there. The home ports are the table's physical ports; `away` takes the default route's port out of
them, so it leases like any USB port.

Inputs: bound `roaming_uplink_wired`, `_wireless`, `_ports`, `_sources`; by level
`roaming_uplink_group`, `_wired_metric`, `_wireless_metric`, `_firmware_packages`.

Traps: never enable `nftables.service` here, its `/etc/nftables.conf` flushes the whole ruleset.
A driver the kernel marks WWAN is `Type=wwan` and not matched. An iPhone tethers once "Trust" is
tapped on the phone (usbmuxd pairs it). pve-firmware conflicts with Debian's `firmware-*` packages.

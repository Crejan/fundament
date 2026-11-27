# roaming_uplink

A travelling node's egress uplink, whatever appears: systemd-networkd leases IPv4 on any USB
Ethernet port or tether the interfaces table does not name (metric 200) and on any radio iwd joins
on site (metric 600); the table `inet fundament_uplink`, loaded by `fundament-uplink-fence.service`,
admits nothing new from the uplink, logs and drops the never-set toward it and masquerades the
node's NAT sources out of it. No converge per venue.

Inputs: bound `roaming_uplink_wired`, `_wireless`, `_ports`, `_never`, `_sources`; by level
`roaming_uplink_group`, `_wired_metric`, `_wireless_metric`, `_firmware_packages`,
`_firmware_release` (the backports pin, off by default).

Traps: never enable `nftables.service` here, its `/etc/nftables.conf` flushes the whole ruleset.
`DenyList` refuses an offer by its server identifier, never by the address offered: a relayed
server handing out a lease inside a site range is caught by nothing. A driver the kernel marks
WWAN is `Type=wwan` and not matched; an iPhone tethers only once paired. pve-firmware conflicts with `firmware-iwlwifi`: a backports
pin of it fails instead of removing pve-firmware. The home dongle plugged into a venue keeps the
home route (it has carrier).

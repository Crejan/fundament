# interface_pinning

Writes `/etc/systemd/network/10-<name>.link` per pin and removes its own orphans.

Inputs: `interface_pinning_pins` (name -> match and tuning, from
`fundament_model.netconfig.pins`), and three switches a hypervisor sets (match type,
installer-link removal, initramfs rebuild).

Traps: a rename applies on the next reboot, never live; on a host without a console drive
it from the BMC's serial. A stale `10-<old>.link` matching the same MAC outranks the new pin,
which is why orphans go. A typo in a MAC renders a `.link` udev ignores, and the netplan then
names a NIC that never appears; the role refuses one. A driver not yet loaded is no failure:
the pin takes effect once it loads and the host reboots. The caller passes `pins` from a
binding, so a bond, bridge or BMC port is never pinned here.

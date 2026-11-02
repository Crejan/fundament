# lldp

lldpd on the host's switch-facing ports and `node_network_lldp_neighbor_{info,present}` through
the fast collector tier.

Inputs: bound `lldp_system_description`, `lldp_textfile_dir`, `lldp_interface_pattern`; by level
`lldp_collector_dir`, which must match the node exporter's runner.

Traps: the series that matters stays at zero: `_present{interface} 0` is what an alert reads, the
`_info` series vanishes. Without the fast tier's runner `lldp.prom` is never written. Ports with a
model `role` (fieldbus and experiment sides) are left out: a mis-patched fieldbus link is invisible
by design.

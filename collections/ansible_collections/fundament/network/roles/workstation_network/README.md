# workstation_network

A polkit rule granting `org.freedesktop.NetworkManager.*` to one group.

Input: `workstation_network_group`.

Traps: this rests on `network_interfaces`: a port without a netplan stanza is the user's, the
uplink's profile is root-owned. The experiment-side ports face whatever a user plugs in; only the
host firewall's interface-scoped rules guard them.

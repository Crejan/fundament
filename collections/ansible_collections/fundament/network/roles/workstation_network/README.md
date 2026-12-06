# workstation_network

A polkit rule granting `org.freedesktop.NetworkManager.*` to a group, but for
`settings.modify.hostname` and `settings.modify.global-dns`: the right is the machine's other
ports. Everyone else asks an administrator for `settings.modify.own`, `network-control` and
`enable-disable-network`: no connection of one's own and no connecting, disconnecting or
networking off without one.

Input: `workstation_network_groups`, bound from the entitlement `network-admin` of the class
`workstation` on every host that runs the role: its group (`ent-network-admin`, or the site's
mapped group) and, on a directory or hosted directory site, the roles that hold it.

Traps: the uplink is out of the grant only because `network_interfaces` gives it to networkd; a
host with `network_managed: false` runs this role without that. The distribution's own rule still
lets a member of `sudo` or `netdev` at the seat change system connections without a password. What
a holder can still do beyond the other ports is listed in `doc/network.md`. The experiment-side
ports face whatever a user plugs in; only the host firewall's interface-scoped rules guard them. A site with no host of the
class `workstation` has no `network-admin` in force, and the binding refuses its hosts until a
site entitlement brings `network-connections`.

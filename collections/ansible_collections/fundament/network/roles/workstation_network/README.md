# workstation_network

A polkit rule granting `org.freedesktop.NetworkManager.*` to a group, but for
`settings.modify.hostname` and `settings.modify.global-dns`: the right is the machine's other
ports. Everyone else asks an administrator for `settings.modify.own`, `settings.modify.system`,
`network-control` and `enable-disable-network`: no connection, no connecting, disconnecting or
networking off without one. That includes a member of `sudo` or `netdev`, whom the distribution's
own rule would admit to `settings.modify.system`.

Input: `workstation_network_groups`, bound from the entitlement `network-admin` of the class
`workstation` on every host that runs the role: its group (`ent-network-admin`, or the site's
mapped group) and, on a directory or hosted directory site, the roles that hold it.

Traps: the uplink is out of the grant only because `network_interfaces` gives it to networkd; a
host with `network_managed: false` runs this role without that. What
a holder can still do beyond the other ports is listed in `doc/network.md`. The experiment-side
ports face whatever a user plugs in; only the host firewall's interface-scoped rules guard them. A site with no host of the
class `workstation` has no `network-admin` in force, and the binding refuses its hosts until a
site entitlement brings `network-connections`.

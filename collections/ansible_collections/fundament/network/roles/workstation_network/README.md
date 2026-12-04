# workstation_network

A polkit rule granting `org.freedesktop.NetworkManager.*` to one group.

Input: `workstation_network_group`, bound from the entitlement `network-admin` of the class
`workstation` (group `ent-network-admin`, or the site's mapped group) on every host that runs
the role.

Traps: the grant covers every device NetworkManager manages, the uplink included: the netplan's
renderer is NetworkManager, and the uplink's root-owned profile file does not stop a holder. The
experiment-side ports face whatever a user plugs in; only the host firewall's interface-scoped
rules guard them. A site with no host of the class `workstation` has no `network-admin` in force,
and the binding refuses its hosts until a site entitlement brings `network-connections`.

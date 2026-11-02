# mesh_peer

The client of the site's `mesh` provider (`driver: netbird`) on a host that provides a
`mesh-peer` service: the vendor's client from its signed apt repository (never a
curl-to-shell), the service, one enrolment with the provider's setup key under the host's
name, forwarding for the families of the segments the service `routes` (or both, as an
`exit_node`), and the peer's mesh address as a report. The routes are assigned to the peer in
the mesh's management; the mesh's prefix is a `foreign` row of policy.yml.

Inputs: bound by `bind_mesh_peer` (`_management_url`, `_setup_key`, `_hostname`, `_routes`,
`_exit_node`); `_apt_url`, `_key_url` by level.

Traps: the client owns `/etc/resolv.conf` on the peer (a stub on the mesh address); a guest
that inherits the node's file resolves nothing, so every guest states its resolvers, which
the container role does from the model. A changed setup key re-enrols nothing: `netbird down`
and a converge.

# mesh_peer

The client of the site's `mesh` provider (`driver: netbird`) on a host that provides a
`mesh-peer` service: the vendor's client from its signed apt repository (never a
curl-to-shell; through `fundament.linux.apt_source`, which retires the installer's `netbird.list`), the service, one enrolment with the provider's setup key under the host's
name, forwarding for the families of the segments the service `routes` (or both, as an
`exit_node`), and the peer's mesh address as a report. The routes are assigned to the peer in
the mesh's management; the mesh's prefix is a `foreign` row of policy.yml.

Inputs: bound by `bind_mesh_peer` (`_management_url`, `_setup_key`, `_hostname`, `_routes`,
`_exit_node`, `_dns`); `_apt_url`, `_key_url`, `_config_path` by level.

DNS has one owner. `mesh_peer_dns` is true only where the host's resolver is this mesh
(`resolver: <provider>`, `query.resolver_owner` is `mesh`); then the client writes
`/etc/resolv.conf` and every product role leaves it. Otherwise the client runs with
`--disable-dns` and the product's file stands. The switch is stored in the client's profile
(`DisableDNS` in `/var/lib/netbird/default.json`; an old client's `/etc/netbird/config.json`
is copied there on its first start), and `netbird up` on a connected peer changes nothing, so
an enrolled peer whose stored switch differs goes `down` and `up` again, without the key.

Traps: a client switched from managing DNS to not restores its saved file on `down`; the
product's resolver role rewrites it on its next run. A changed setup key re-enrols nothing:
`netbird down` and a converge.

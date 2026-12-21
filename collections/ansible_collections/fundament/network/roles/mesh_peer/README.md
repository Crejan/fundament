# mesh_peer

The client of the site's `mesh` provider (`driver: netbird`) on a host that provides a
`mesh-peer` service: the vendor's client from its signed apt repository (never a
curl-to-shell; through `fundament.linux.apt_source`, which retires the installer's `netbird.list`), the service, one enrolment with the provider's setup key under the host's
name, forwarding for the families of the segments the service `routes` (or both, as an
`exit_node`), and the peer's mesh address as a report. The routes are assigned to the peer in
the mesh's management; the mesh's prefix is a `foreign` row of policy.yml.

Inputs: bound by `bind_mesh_peer` (`_management_url`, `_setup_key`, `_hostname`, `_routes`,
`_exit_node`, `_dns`, `_resolver_servers`, `_resolver_search`); `_apt_url`, `_key_url`, `_key_sha256`, `_config_path` by level.

DNS has one owner. `mesh_peer_dns` is true only where the host's resolver is this mesh
(`resolver: <provider>`, `query.resolver_owner` is `mesh`); then the client writes
`/etc/resolv.conf` and every product role leaves it. Otherwise the client runs with
`--disable-dns` and the product's file stands. The switch is stored in the client's profile
(`DisableDNS` in `/var/lib/netbird/default.json`; an old client's `/etc/netbird/config.json`
is copied there on its first start), and `netbird up` on a connected peer changes nothing, so
an enrolled peer whose stored switch differs goes `down` and `up` again, without the key.

A client switched from managing DNS to not puts back its saved file (the one from before the
mesh) on `down`. Where a product role writes the host's resolver file (the node role),
`mesh_peer_resolver_servers` and `_search` carry the same values, and the role writes the file
again after the switch through `fundament.linux.resolver_file`, the template the node role uses.

Traps: The repository's key is refused unless its text has the sha256 the role pins (taken from
the URL on 2026-12-21; it signs the repository's Release, but the vendor states no fingerprint
for it): a key the vendor rotates needs the new `mesh_peer_key_sha256`, which a site can set. A site
that points `mesh_peer_key_url` at a file that is not the vendor's byte for byte states that file's
sha256, and drops its own value when a release moves the default. A changed setup key re-enrols nothing:
`netbird down` and a converge. A client that does not answer `netbird status` fails the run; the key is
used only where the client answers and is not connected. A dry run of a host without the client
announces the install and the enrolment and asks nothing.

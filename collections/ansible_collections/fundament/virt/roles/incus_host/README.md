# incus_host

A plain VM becomes an Incus host: the runtime from the Incus project's own package repository, one pool, one managed NAT bridge, and the source limit of
each forward through it. Not the tunnel, nor the host firewall. The host side of a `storage.yml` volume
is `guest_volumes`, which runs before this role.

Inputs: bound (`bind_incus_host`: the bridge on the host's `backend` segment, the forwards with a `from`
limit); pool and driver by option; the repository's LTS line (`incus_host_line`, `lts-6.0` or `lts-7.0`) is an option too.

`incus admin init` runs only where `incus storage list` does not name the pool; a failed list fails the
run.

Traps: the source is `fundament.linux.apt_source` on `pkgs.zabbly.com/incus/<line>`, the suite the host's
`distribution_release`, its signing key pinned by checksum in the role (a key the project rotates is a
change of the product). A host that has the distribution's Incus keeps it until a repin installs the
project's. The bridge's address and NAT are re-applied every run. A proxy device (`nat=true`) is a
DNAT Incus writes at prerouting priority -100 and takes no source: the limit is the chain `fundament-forward`
in mangle `PREROUTING` (-150), RETURN per source then DROP, rebuilt whole by one `iptables-restore --noflush`
and saved by `netfilter-persistent`; a failed `iptables-save` fails the run, and a surplus jump is deleted. IPv4 only, as the listener is. The host's own connections to the
listener take `OUTPUT` and are not limited.

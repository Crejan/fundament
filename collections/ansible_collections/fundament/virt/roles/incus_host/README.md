# incus_host

A plain VM becomes an Incus host: the runtime, one pool, one managed NAT bridge, the host side of each
LUKS volume in `storage.yml` with the directories its guests receive, and the source limit of each forward
through it. Not the tunnel, nor the host firewall.

Inputs: bound (`bind_incus_host`: the bridge on the host's `backend` segment, the volumes with their
`luks-<name>` slots, the forwards with a `from` limit); pool and driver by option.

A host with a volume gets `cryptsetup`. `incus admin init` runs only where `incus storage list` does not
name the pool; a failed list fails the run.

Traps: a volume is found by its LUKS2 label and set up only on a blank disk
(`fundament.linux.luks_volume`, `doc/linux.md#luks_volume`). The host owns the volume: device-mapper needs `CAP_SYS_ADMIN`, and a guest that could
open it would be privileged. The bridge's address and NAT are re-applied every run. A proxy device (`nat=true`) is a
DNAT Incus writes at prerouting priority -100 and takes no source: the limit is the chain `fundament-forward`
in mangle `PREROUTING` (-150), RETURN per source then DROP, rebuilt whole by one `iptables-restore --noflush`
and saved by `netfilter-persistent`; a failed `iptables-save` fails the run, and a surplus jump is deleted. IPv4 only, as the listener is. The host's own connections to the
listener take `OUTPUT` and are not limited.

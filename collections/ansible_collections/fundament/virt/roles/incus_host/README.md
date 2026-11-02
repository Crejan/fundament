# incus_host

A plain VM becomes an Incus host: the runtime, one pool, one managed NAT bridge, the host side of each
LUKS volume in `storage.yml` with the directories its guests receive. Not the tunnel, nor the host firewall.

Inputs: bound (`bind_incus_host`: the bridge on the host's `backend` segment, the volumes with their
`luks-<name>` slots); pool and driver by option.

Traps: a device that is LUKS is opened, never reformatted; a foreign signature aborts; one fact gates
`luksFormat` and `mkfs`. The host owns the volume: device-mapper needs `CAP_SYS_ADMIN`, and a guest that could
open it would be privileged. The bridge's address and NAT are re-applied every run.

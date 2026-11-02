# nfs_client

Each share a class of the host mounts: an fstab line and a systemd automount; a krb5 share gets
a self-healing `rpc-gssd`, a container its own `rpc.idmapd`.

Inputs: bound `nfs_client_mounts`, `_kerberos`, `_idmapd`, `_idmap_domain`;
`nfs_client_base_opts`, `nfs_client_extra_opts` (per host; read-write shares only).

Traps: `hard`, never `soft`, on read-write data; a share's own `soft` drops the base's `hard`. No
idle timeout on homes: the last unmount drops the client ID. A remount does not apply `hard` or
`nconnect`: reboot, one host at a time. A server never mounts its own share. A container also
needs `/dev/autofs`, the `mount=nfs;autofs` feature and a silent hypervisor `id_resolver`: virt's.

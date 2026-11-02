# nfs_server

NFSv4 only: exports from the model, threads, the sunrpc slot table; with a krb5 share gssproxy,
the idmap domain and the `nfs/` principal; with a homes share the snapshot primer.

Inputs: bound `nfs_server_exports`, `_home_root`, `_kerberos`, `_idmap_domain`, `_realm`,
`_directory`, `_fqdn`; `nfs_server_threads` (per host), `_admin_ccache`, the primer's delays.

Traps: restart gssproxy, then nfsd, always both: a lone gssproxy restart denies every krb5 mount.
`ipa-getkeytab -r` never rotates. The first `nfs/` principal takes an admin ticket a hand places
at `nfs_server_admin_ccache`; the role refuses without one. The hypervisor half (masking
`nfs-server`, `fs.leases-enable=0`, the `id_resolver` rule) is the proxmox role's.

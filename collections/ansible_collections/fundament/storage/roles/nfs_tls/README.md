# nfs_tls

RPC-with-TLS for NFS (`xprtsec`), both ends: `tlshd` from ktls-utils, the host's P-256 key made
on the host, its certificate (`/etc/fundament/tls/`) signed by the site CA on the controller
(`fundament.core.site_ca_sign`), the CA certificate as tlshd's only trust store.

Inputs: bound `nfs_tls_names` (the subject first; a server's carry what clients mount it by);
`nfs_tls_days`, `nfs_tls_renew_days`.

Traps: Linux 6.5 or later on both ends, asserted. The key never leaves the host and the CA key
never leaves the controller: only a CSR and a certificate cross. Renewal is the next converge
inside `nfs_tls_renew_days`; a lapsed certificate fails every mount. A client checks the
server's certificate against the name it mounts, so the server's names include it.

# nfs_tls

RPC-with-TLS for NFS (`xprtsec`), both ends: `tlshd` from ktls-utils, the host's P-256 key made
on the host, its certificate (`/etc/fundament/tls/`) signed by the site CA on the controller
(`fundament.core.site_ca_sign`), the CA certificate as tlshd's only trust store.

With a `ca` service (step-ca) a server checks its clients against the online signer's CRL
(`x509.crl`, fetched at converge and by `fundament-crl-fetch.timer`), and `nfs_tls_renewal:
daemon` (set per class) leaves the renewal to `step ca renew --daemon` at the signer.

Inputs: bound `nfs_tls_names` (the subject first; a server's carry what clients mount it by),
`nfs_tls_crl_url`, `nfs_tls_ca_url`, `nfs_tls_ca_days`, `nfs_tls_kit_prefix`; `nfs_tls_days`,
`nfs_tls_renew_days`, `nfs_tls_renewal`, `nfs_tls_crl_interval`, `nfs_tls_step_apt_*`.

Traps: Linux 6.5 or later on both ends, asserted. The key never leaves the host and the CA key
never leaves the controller: only a CSR and a certificate cross. Renewal is the next converge
inside `nfs_tls_renew_days`; a lapsed certificate fails every mount. A client checks the
server's certificate against the name it mounts, so the server's names include it. The CRL
covers what the signer issued (daemon renewal); a certificate the controller signed has none.
tlshd must know `x509.crl` (ktls-utils' current man page has it): check the distribution's
ktls-utils before relying on revocation.

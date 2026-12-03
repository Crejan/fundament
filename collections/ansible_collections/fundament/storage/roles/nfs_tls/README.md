# nfs_tls

RPC-with-TLS for NFS (`xprtsec`), both ends: `tlshd` from ktls-utils with the host's key and
certificate and the site CA certificate as its only trust store, all three from
`fundament.linux.host_tls` (`/etc/fundament/tls/`), which runs before this role and restarts
tlshd when the pair changes.

With a `ca` service (step-ca) a server checks its clients against the online signer's CRL
(`x509.crl`, fetched at converge and by `fundament-crl-fetch.timer`).

Inputs: bound `nfs_tls_crl_url`, `nfs_tls_kit_prefix`; `nfs_tls_crl_interval`. The
certificate's names and renewal are host_tls's (`host_tls_renewal`).

Traps: Linux 6.5 or later on both ends, asserted. A client checks the server's certificate
against the name it mounts, so the server's names include it (the binding adds them). The CRL
covers what the signer issued (daemon renewal); a certificate the controller signed has none.
tlshd must know `x509.crl` (ktls-utils' current man page has it): check the distribution's
ktls-utils before relying on revocation. tlshd takes the system trust store when `ca.pem`
is missing: its unit refuses a start or restart without it, a running tlshd does not notice.

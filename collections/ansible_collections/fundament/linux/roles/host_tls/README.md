# host_tls

The host's TLS certificate for its own DNS name from the site's authority, for every service
on the host that listens with TLS: `/etc/fundament/tls/host.key` (P-256, made on the host,
`root:<host_tls_group>` 0640), `host.pem` (server and client usage) and `ca.pem` (the site
root, then `host_tls_roots`: what a client verifies the host's listeners and its peers
against), each 0644 but the key. Signed by the site CA on the controller
(`fundament.core.site_ca_sign`); under `host_tls_renewal: daemon` renewed by `step ca renew
--daemon` at the online signer. Watched for expiry (`certs.d/host-tls.paths`).

Inputs: bound `host_tls_names` (the subject first), `host_tls_ca_url`, `host_tls_ca_days`,
`host_tls_reload`, `host_tls_roots` (the origin's root on a site its machines visit);
`host_tls_renewal`, `host_tls_group`, `host_tls_days`, `host_tls_renew_days`,
`host_tls_step_apt_*`.

Traps: the key never leaves the host and the CA key never leaves the controller. A service
reads the pair from the files (its account in `host_tls_group`) or by `LoadCredential=`, and
should re-read it on its own; one that reads it only at start goes into `host_tls_reload`.
Under converge renewal a host not converged inside `host_tls_renew_days` lapses. A further
root takes no name scope: whatever its CA signed verifies here. Where daemon renewal keeps the
certificate, the bundle's first block stands for the site root.

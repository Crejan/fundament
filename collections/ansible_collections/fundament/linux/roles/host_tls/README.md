# host_tls

The host's TLS certificate for its own DNS name from the site's authority, for every service
on the host that listens with TLS: `/etc/fundament/tls/host.key` (P-256, made on the host,
`root:<host_tls_group>` 0640), `host.pem` (server and client usage) and `ca.pem` (the site
root alone: what a client verifies the site's listeners against), each 0644 but the key.
Signed by the site CA on the controller (`fundament.core.site_ca_sign`); under
`host_tls_renewal: daemon` renewed by `step ca renew --daemon` at the online signer. Watched
for expiry (`certs.d/host-tls.paths`).

Inputs: bound `host_tls_names` (the subject first), `host_tls_ca_url`, `host_tls_ca_days`,
`host_tls_reload`, `host_tls_reload_renewal`; `host_tls_renewal`, `host_tls_group`,
`host_tls_days`, `host_tls_renew_days`, `host_tls_step_apt_*`.

Traps: the key never leaves the host and the CA key never leaves the controller. A service
reads the pair from the files (its account in `host_tls_group`) or by `LoadCredential=`, and
should re-read it on its own; one that reads it only at start goes into `host_tls_reload`
(try-restarted at converge and by the renewal hook). A unit whose own role checks its files
before every restart goes into `host_tls_reload_renewal` instead: the hook alone restarts it,
and at converge its role does, on finding the pair newer than the unit's start, so a run with
`--tags` that leaves that role out leaves the unit on the old pair until the next full one.
Under converge renewal a host not converged inside `host_tls_renew_days` lapses. `ca.pem`
takes no further root: a root has no name scope, and an origin's CA signs names that hosts of
this site answer to. Where daemon renewal keeps the certificate, the file's first block stands
for the site root.

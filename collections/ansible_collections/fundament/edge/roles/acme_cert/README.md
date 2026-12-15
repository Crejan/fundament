# acme_cert

The consumer of a `share` delivery: checks the certificate under the mount and installs a path
unit that reloads the service's units when it changes. The certificate is listed for
`fundament-cert-expiry` (`certs.d/acme-cert.paths`).

Inputs: bound (`edge.certificates`): `acme_cert_dir`, the mount the virt layer derives
(`guests.guest_mounts`, a read-only row with the certificate's directory as `subdir`);
`acme_cert_reload_units`, the units of the services the certificate covers.

Traps: the converge fails when the certificate is missing, so the issuer runs first on a new
host; the message names both causes. A consumer that needs other file names links them itself.

# cert_receive

A delivered certificate where the host's servers read it: each service type's `certificate`
block names the key, the chain and the units to reload. `push` (an ACME certificate): the
`cert-push` account with the issuer's key bound to `sudo -n fundament-cert-receive`, the kit
program that checks the pair (key is the leaf's, valid now, every name) and writes it where it
differs; the issuer sends it at its own converge. `site-ca` (`tls: internal-ca`): a key made
here, its request signed by `fundament.core.site_ca_sign`, renewed `cert_receive_renew_days`
before expiry. The chain of each place is listed for `fundament-cert-expiry`
(`certs.d/cert-receive.paths`).

Inputs: bound by `bind_cert_receive`; `cert_receive_days`, `cert_receive_renew_days`.

Traps: a push lands only where admin_keys runs and the sudo grant `cert-install` is rendered
(local_accounts, ldap_client, or admin_keys on a directory site); the account key's
slot `account/cert-push/ssh-key` is the issuer's, its public half missing is a load finding.
Before the first push a place with no pair gets a day's self-signed stand-in, so nginx starts.
A refused push leaves the pair in place and fails the issuer's run.

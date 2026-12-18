# step_ca

step-ca on the provider of the site's `ca` service: the online signer of persons' VPN
certificates, under the VPN CA. Its key and certificate are an intermediate (path length 0) the
VPN CA signs on the controller (`fundament.core.site_ca_sign` kind `intermediate`, slot
`site/ca/intermediate`); that root never leaves the controller. Provisioners: `login` (OIDC at
the site's issuer, where the sign-in can say whom a vpn segment admits), `revoke` (a JWK key
made on this host that signs revocation tokens and no certificate) and `enrol` (a JWK key that
signs the one request of a person's enrolment, `/usr/local/sbin/fundament-ca-sign`; its
certificates renew). Renewal by mTLS is step-ca's
own. The CRL is on; `/usr/local/sbin/fundament-ca-revoke` revokes a serial or a person's
certificates, and with `--issued` prints those still valid (`fundament ca list`). The store keeps
beside the key the moment it first lay on a signer's host (`handed`, written once by the task
right before the first start, never by a renewal, and only for a key that has `made`); the revoke
command gets it as `--key-handed`, which lets a young signer's journal count as whole.

Inputs: bound `step_ca_dns_names`, `_port`, `_root`, `_login`, `_login_client_id`,
`_login_secret`, `_revoke_provisioner`, `_enrol_provisioner`, `_vpn_days`, `_crl_hours`,
`_intermediate_days`, `_intermediate_renew_days`, `_kit_prefix`; `step_ca_version` and
`step_ca_cli_version` (exact package versions, pinned: 0.30.2-1 and 0.31.0-1), `step_ca_apt_uri`,
`step_ca_apt_key_url`, `step_ca_apt_key_sha256`. State under `/etc/step-ca` (configuration, certificates, keys) and
`/var/lib/step-ca/db`.

Traps: a host that holds a newer package than its pin fails the install; apt does not downgrade
a signer. The repository's key is refused unless its text has the sha256 the role pins (taken from the
URL on 2026-12-17, not compared with a fingerprint the vendor publishes): a key the vendor
rotates needs the new `step_ca_apt_key_sha256`, which a site can set. The
person revoke reads the signer's journal (JSON lines, one per issued certificate): journald must
keep the longest validity. Its `--list` drops what the CRL names, asked of the running signer; no
CRL, no list. A person removed from a segment's group gets no new certificate, but one already
issued renews until it is revoked, and nothing else bounds the renewals (step-ca 0.30.2 has no
setting for a limit; doc/network.md says what one would take).
`fundament-ca-sign` uses `step ca token --set-file`; the template `enrol.tpl` reads the
identities from `.Token.user.names`, where `--set-file` puts its data (run against step-ca 0.30.2 with step-cli 0.31.0); a token without a name issues nothing, and the sign command refuses a certificate whose names are not the asked ones before it answers.

# step_ca

step-ca on the provider of the site's `ca` service: the online signer under the site CA. Its
key and certificate are an intermediate (path length 0) the root signs on the controller
(`fundament.core.site_ca_sign` kind `intermediate`, slot `site/ca/intermediate`); the root
never leaves the controller. Provisioners: `login` (OIDC at the site's issuer, a person's VPN
client certificate, only for the persons a vpn segment admits), `acme`, and `revoke` (a JWK key
made on this host that signs revocation tokens and no certificate). Renewal by mTLS is
step-ca's own. The CRL is on; `/usr/local/sbin/fundament-ca-revoke` revokes a serial or a
person's certificates.

Inputs: bound `step_ca_dns_names`, `_port`, `_root`, `_login`, `_login_client_id`,
`_login_secret`, `_acme`, `_revoke_provisioner`, `_vpn_days`, `_host_days`, `_crl_hours`,
`_intermediate_days`, `_intermediate_renew_days`, `_kit_prefix`; `step_ca_version`,
`step_ca_apt_uri`, `step_ca_apt_key_url`. State under `/etc/step-ca` (configuration,
certificates, keys) and `/var/lib/step-ca/db`.

Traps: a root made with path length 0 signs no intermediate: `fundament play
identity.ca_root` re-issues it first. The person revoke reads the signer's journal (JSON
lines, one per issued certificate): journald must keep the longest validity. Its `--list`
drops what the CRL names, asked of the running signer; no CRL, no list. A person
removed from a vpn segment gets no new certificate, but one already issued renews until
it is revoked.

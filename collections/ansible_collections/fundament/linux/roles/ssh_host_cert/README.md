# ssh_host_cert

The host's ed25519 host key signed by the site's SSH CA on the controller
(`fundament.core.site_ca_sign`), installed beside the key, and a drop-in naming it
(`HostCertificate`), listed in `/etc/fundament/certs.d` for the expiry alerts. A client with the CA's `@cert-authority` line
(`public/site/ca/ssh.pub`) trusts every host whose name is a principal.

Inputs: bound `ssh_host_cert_principals` (the model name and every name resolving to the host);
`ssh_host_cert_days`, `ssh_host_cert_renew_days`.

Traps: renewal happens only at converge, inside `ssh_host_cert_renew_days`; a lapsed
certificate falls back to the plain key, which the client then has to know. A principal the
client typed but the certificate lacks is the same fallback. The CA key never leaves the
controller. sshd loads the certificate through `fundament.linux.sshd_service` (`sshd -t`, then a
reload; a Debian sshd on `ssh.socket` is moved to `ssh.service` instead).

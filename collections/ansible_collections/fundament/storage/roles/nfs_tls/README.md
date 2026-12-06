# nfs_tls

RPC-with-TLS for NFS (`xprtsec`), both ends: `tlshd` from ktls-utils with the host's key and
certificate and the site CA certificate as its only trust store, all three from
`fundament.linux.host_tls` (`/etc/fundament/tls/`), which runs before this role and restarts
tlshd when the pair changes.

The site CA's CRL of the revoked host certificates is signed on the controller at each run
(`fundament.core.site_ca_sign`, kind `crl`) and written as `crl.pem`, named by `x509.crl` in the
server section. The tasks of `crl.yml` are also the play `storage.nfs_crl`, which
`fundament ca revoke --host` ends with.

Inputs: bound `nfs_tls_revoked` (the serials revoked in the site, `public/site/ca/revoked.txt`);
`nfs_tls_crl_days` (validity of a new list, 90), `nfs_tls_crl_renew_days` (signed anew with fewer
days left, 30).

Traps: Linux 6.5 or later on both ends, asserted. A client checks the server's certificate
against the name it mounts, so the server's names include it (the binding adds them). Of the
supported distributions only Ubuntu 26.04's tlshd reads `x509.crl`; the list is written on every
release (`doc/storage.md#nfs_tls`). tlshd skips a configured CRL file that is missing, without a
word, so its unit refuses a start without the file. Ubuntu 24.04's tlshd reads no
`x509.truststore` either. The file is `/etc/tlshd/config` on 26.04, `/etc/tlshd.conf` before;
26.04's tlshd takes an `/etc/tlshd.conf` over it where one exists. tlshd takes the system trust
store when `ca.pem` is missing: its unit sees no `/etc/ssl/certs` and refuses a start or restart
without the file.

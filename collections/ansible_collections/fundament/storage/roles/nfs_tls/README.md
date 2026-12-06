# nfs_tls

RPC-with-TLS for NFS (`xprtsec`), both ends: `tlshd` from ktls-utils with the host's key and
certificate and the site CA certificate as its only trust store, all three from
`fundament.linux.host_tls` (`/etc/fundament/tls/`), which runs before this role and restarts
tlshd when the pair changes. It takes no input; the certificate's names and renewal are
host_tls's.

Traps: Linux 6.5 or later on both ends, asserted. A client checks the server's certificate
against the name it mounts, so the server's names include it (the binding adds them). The
site CA publishes no CRL: a host's certificate counts until it expires
(`doc/storage.md#nfs_tls`). Ubuntu 24.04's tlshd reads no `x509.truststore`. The file is
`/etc/tlshd/config` on 26.04, `/etc/tlshd.conf` before; 26.04's tlshd takes an
`/etc/tlshd.conf` over it where one exists. tlshd takes the system trust store when
`ca.pem` is missing: its unit sees no `/etc/ssl/certs` and refuses a start or restart without
the file.

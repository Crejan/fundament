# Revoke a host's certificate

*Task.*

A host's TLS certificate, the one the site CA signed for it (`fundament.linux.host_tls`), is
not to be trusted any more: the host was lost, rebuilt or taken. The site records the serial, and
the site CA's list of revoked host certificates is signed anew and taken to the two places that
read it: the NFS-over-TLS servers, and the approval broker, which sends it on to every pledge and
through the pledges' bundles to every pact.

## Files

- `public/site/ca/revoked.txt`: written by the command below, never by hand; commit it. A
  converge from a checkout without it signs a list without the serial.
- `services.yml`, the approval broker's `client_release`: `reads_tls_crl: true` once the pinned
  release reads the list ([../model/approvals.md](../model/approvals.md)). Until then the broker
  is left without the setting and `fundament check` says so, so nothing breaks.

## The command

```
openssl x509 -in /etc/fundament/tls/host.pem -noout -serial     # on the host; the serial in hex
fundament ca revoke --host <serial in decimal> [--check]
```

From the controller, by the operator; an agent session is refused. The command writes the serial
into `revoked.txt`, then runs the play `storage.nfs_crl`: it signs the list with the site CA's key
(the key whose certificate is the bundle's `tls_root`) on the controller and installs it on every
NFS-over-TLS host and, where the pinned release reads it, as `/etc/page/tls-crl.pem` on the
broker's host (root's, mode 0644, written by rename). The broker reads it again within a minute and
sends it to every signed-in pledge; a pledge then refuses a service whose certificate is on it, and
a new bundle carries it for pact. A host that does not answer takes the list at its next converge.

## What to expect

- The list is valid for 90 days and signed anew at the first run with fewer than 30 left (a
  converge of the host or this command): there is no timer, the key lives on the controller. The
  broker and the pledges use a list past its time and say so; nothing stops. The alert is for the
  operator: `CrlExpiring` (warning, under 21 days left) and `CrlStale` (past it)
  ([../observability.md#certificate-expiry](../observability.md#certificate-expiry)).
- The list may hold 16 KiB of DER (about 775 serials). Past it the run fails with the size and the
  broker keeps the list it has: the serials of certificates that have ended are the ones to drop,
  and the controller keeps no ledger of their ends, so this is for a decision of the site.
- A broker whose pinned release does not read the list gets none: it would close the connection on
  the message. The finding `The revoked host certificates and the pinned pledge`
  ([../model/findings.md](../model/findings.md#finding-tls-crl-release)) says so while a serial is
  recorded.

Not read: a persons' VPN certificate, which is the signer's and has its own revocation
(`fundament ca revoke <serial|person>`, [../identity.md](../identity.md)).

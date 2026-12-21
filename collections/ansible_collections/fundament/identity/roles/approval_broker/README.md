# approval_broker

The approval broker `page` on the provider of the site's `approval-broker` service, in the order
of the tools' install document: refusals, `sudo` (for `become_user`), the release (through `fundament.linux.release_archive`: a
controller path or https url, sha256 checked on the host, unpacked under
`/usr/local/lib/releases/<archive>`, shared with `player` on one host; `bin/page` and the unit
copied by content), the account `page-svc`, `/etc/page`, the state directory once, the settings
(`"log": "stderr"`), `site.json`, `directory.json`, the approvals CA's public half, the broker's
key and certificate, the persons' certificates, the drop-ins, `page init` once. TLS is the
host's pair from the site CA (`fundament.linux.host_tls`): the drop-in `tls.conf` hands the key
to the unit with `LoadCredential=`, the settings name it under `/run/credentials/page.service/`
and the certificate in place. One handler chain: `page check` as `page-svc` in a transient unit
given the same credential (`/etc/page/check.json`, the settings but that path), restart,
`page status` until it answers, exit 0 with the directory loaded. The broker's and the persons'
certificates are listed for `fundament-cert-expiry` (`certs.d/approval-broker.paths`).

On a site with a directory the role writes no `directory.json`: it sets up the kit's
`fundament-approval-directory`, runs it once where the sync changed or the file is missing, and
states `directory_max_age_seconds`; the timer is `monitored_job`'s (job `approval-directory`).

Where `client_release` states `reads_tls_crl` the role also signs the site CA's list of the revoked
host certificates on the controller (`site_ca_sign`, kind crl, valid 90 days, signed anew with fewer
than 30 left), installs it by rename as `/etc/page/tls-crl.pem` (root, 0644), names it in the
settings' `tls_crl` and watches its nextUpdate (`CrlExpiring`, `CrlStale`); the broker reads it
again within a minute. `fundament ca revoke --host` runs the same tasks (`storage.nfs_crl`). Where
it is not stated, nothing of this is written: a pledge or a pact of an older release refuses the
message and the member. A list over 16 KiB of DER fails the run.

Who administers the broker holds the entitlement `approval-broker-admin`; the host must resolve
its group (`ent-approval-broker-admin` unless mapped) before the broker restarts. On a hosted
directory the site makes it at the provider; the provider's number for it is the group's.

Inputs: all bound by `bind_approval_broker` (release, listeners, limits, the site file,
directory.json or how the sync reads it, the converge's time, the public halves, the key's slot,
the certificates, `client_release`: the pinned `pledge` as tag and `sha256:<hex>`, empty where
none); mechanism defaults for the clock slack, certificate days and the readiness wait.

Traps: the release is built from the tools' commit the site pins, `cdf9039` or later (one release
for both roles, `player` enforces the floor); `BUILD-INFO` and `page --version` ("built from
<commit>") show it, but the role decides by the sha256 alone, so the operator checks the commit
once when building and stating the release. `client_release` in the settings needs `06cd3b1`
or later; the role cannot tell an older archive (a commit id is no order), so `page check`
refuses it in the handlers (`unknown field`) before the restart, with `/etc/page.json` already
written. Every person's `pledge` is at that commit before the pin is set. The credential's owner and mode are systemd's: hand
check H10 (`doc/model/approvals.md#hand-check-h10`). The broker reads the pair only at start:
where `host.key` or `host.pem` is newer than the unit's copy of the key
(`fundament.linux.host_tls` wrote a pair earlier in the run), the role notifies the chain, so
the check comes first and the broker restarts once; `host_tls` does not restart it. A file of the pair
dated ahead of the host's clock restarts the broker at every converge until then. The run
refuses outside a converge
(no `as_of`) and on a host whose clock is behind the pinned site commit. The state directory is
made once and then left to the broker, which hands it to the administrators' group at 0710;
only where it stands at 0710 for a group the settings no longer name (another, a new one, none)
the role sets it back to 0700 and notifies the chain, because the broker refuses it otherwise
and the restart hands it to the new group. The broker runs `/usr/bin/ssh-keygen` by that path, never from PATH:
the role installs `openssh-client` and refuses the host unless that file is executable; without
it the broker starts and vouches for nothing (`page status`: ssh-keygen-unusable, exit 7). With
a directory the release is `e65dd17` or later (an older `page check` refuses the age), and no
test meets a real directory: the hand check `doc/model/approvals.md#hand-check-directory` comes
before anyone relies on it. A dry run on a fresh host writes nothing under `/etc/page`.

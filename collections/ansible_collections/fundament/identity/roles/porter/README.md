# porter

procession's command service `porter serve` on the provider of a service of type `porter`:
compiled catalogues of commands offered to agents, each run under its catalogue's account.
Refused first: a malformed release, a host without the catalogue's account at the stated home,
and after `openssh-client` a live host key that is not the committed half. Then `sudo`, the
account `porter-svc`, the release through `fundament.linux.release_archive` (`bin/porter` and the three
units of `contrib/p-orter`, unchanged), `/var/lib/porter/used`, `/etc/sudoers.d/porter` (the one
rule: `porter run mail *` as the catalogue's account), `/etc/porter/site-ca.pub`,
`/etc/porter.json` and the check's copy, the drop-in `tls.conf` with the host's TLS key from the
site CA as a systemd credential, `porter setup --if-due` as root, key and certificate given to
`porter-svc`, the renewal timer and the unit. A change runs `porter check` in a transient unit,
restarts, and waits until the process it started holds the listener.

Inputs: all bound by `bind_porter`; a mechanism default for the wait.

Traps: sudo writes each call's command line to the host's auth log, so a sent mail's subject and
body stand there, and leave the host where the site forwards logs
(`doc/model/approvals.md#sudos-log-holds-a-mails-text`). `porter check` runs neither sudo nor
anything under the catalogue's account: the hand check does. The unit must not get
`NoNewPrivileges` or a drop-in that implies it. gc, bd and dolt are the site's to install. `url`
and `host_cert` go into the settings both or neither, only with a valid certificate of the live
host key, which a first converge gets later in the same run: the next one enters the service. The
release is one built with `porter` named to procession's `ci/package` (not in its default set).

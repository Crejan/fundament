# zulip

A `zulip` service: the pinned installer with a self-signed certificate (the trusted one replaces it
through `cert_receive`, by the type's `certificate` block), Postgres and uploads bound onto a LUKS2
data volume found by its label (`fundament.linux.luks_volume`), the sign-in at the site's issuer, the
first organisation where there is none, the bots whose zuliprc slots it writes (`zulip_bots`), and
the three programs the type's `restore` block names for `fundament.storage.backup` (dump, guard,
load). The dump is a directory: Zulip's tar.gz and its compressed database files unpacked, so that
restic deduplicates it; `load` packs it again (`doc/storage.md#backup`, also for the room it needs on
the root filesystem).

Inputs bound by `bind_zulip`: `zulip_hostname` (the first `via: self` publication, else the host's
name), the host's one volume (`zulip_data_device` where stated, `zulip_data_size`,
`zulip_data_mount`, `zulip_luks_mapper_name`, `zulip_luks_key` from slot `host/<host>/luks-<volume>`), `zulip_oidc_*` from the site's IdP or
external issuer (client id the service name), `zulip_bots`, the mail relay (`zulip_email_*`, `zulip_noreply_domain`, below), and the entries of the backup the restore point
reprovisions (`zulip_restore_kit`, `zulip_restore_preserve`, `zulip_restore_lock_wait`). Site values: `zulip_admin_email`,
`zulip_organization_name`, `zulip_organization_owner` (all required), `zulip_version`, `zulip_installer_sha256`,
`zulip_installer_url` (an https URL without a trailing slash, checked at load), `zulip_oidc_display_name`,
`zulip_usage_statistics` (false unless stated) and `zulip_enable_push_and_agree_to_terms` (required, true or
false: see below).

## The restore point

Zulip's `restore-backup` needs Zulip installed, so a lost chat host is restored here and not in the
backup role's phase: after the installer, the data volume and the uploads bind, and before anything of
the role's own (the settings it holds, the IdP login, the organisation, the bots), the role includes
`fundament.storage.backup` with `tasks_from: restore_point` for the entries of this service. A
repository that holds snapshots of the entry is restored from the newest (the dump's database,
`/etc/zulip` and uploads replace the fresh install's); an empty one is proven empty and the role goes
on. The guard file the verb makes only afterwards is the one gate: the backup unit of a fresh host
fails, naming it, until then. After the restore the role writes the public name and the
administrator's address (`EXTERNAL_HOST`, `ZULIP_ADMINISTRATOR`: the model's, on every run), the two
push lines, the IdP block and its secret; the organisation's name and owner stay the dump's.

Traps: `fundament-zulip-load` refuses a dump of another Zulip version, base OS or Postgres major than
the host's, naming both, because `restore-backup` checks none; a load killed half-way is done again by
the next run (`restore-backup` drops and recreates the database); every run checks each filled bot
slot against the server and fails, naming the slot, where the server lacks the bot or holds another
key (the operator removes the slot's value and converges, as
`doc/adr/chat-server-writes-its-bots-credentials.md` says; the role removes no value).

## The vendor's push service

The role never accepts a vendor's terms and never registers a server unless the site states it, and
it has no default either way. `zulip_enable_push_and_agree_to_terms` is required and states both
at once. Not stated, the run is refused before anything changes (the pre-flight names the value and
links the vendor's terms, <https://zulip.com/policies/terms>; check mode too, on a fresh host and
on an installed one, since the role holds the two push lines of `settings.py` on every converge).
`true` states the site's acceptance of the vendor's Terms of Service for the Mobile Push
Notification Service, in the name of `zulip_admin_email`. The server is then registered at the vendor with its public name and that address,
the vendor gets the basic metadata of each organisation every hour, a site of more than ten users
needs a paid plan, and every organisation requires end-to-end encrypted notifications (an app older
than 12.0 gets none, where it would otherwise send content in clear through the vendor).
`zulip_usage_statistics: true` adds the usage statistics and is refused unless the first is true;
stating nothing sends nothing. `false`, and statistics false: the installer gets
`--no-push-notifications --no-submit-usage-statistics`, and a site loses only push notifications to
the official mobile apps. A server installed earlier with push on and now stated `false` gets both
lines off; its registration stays at the vendor (see "Switching push off").

Every converge holds `ZULIP_SERVICE_PUSH_NOTIFICATIONS` and `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS` in
`/etc/zulip/settings.py` to the two values: the line the installer wrote is replaced in place, so the
file holds one assignment of each. The role registers with `manage.py register_server` once per name
and address: the file `/var/lib/fundament-zulip-push-registration` (written after a registration that
succeeded) says so, and the vendor is never asked. A first install registers through the installer
and then once more through the role, which fails the run where the installer only warned. The role's
registration is its last step, after the IdP login, the organisation and the bots, so a refusal at the
vendor stops the converge only when the server is otherwise complete. A dry run registers nothing and
contacts nobody; it announces the registration last.

### A name another server registered

The vendor refuses a plain registration where another server id already holds the public name (a
machine that was destroyed, a host rebuilt without its dump). The run then stops, after the vendor's
own text, with one line of the role's that names this section; the marker is not written and every
later converge tries again. The role never transfers: the transfer takes over the old record, which
the operator alone knows to be abandoned, and it accepts the vendor's terms again. It is a hand step,
once, and a site wraps these steps in one script of its own.

It needs the public name to serve this server over HTTPS with a certificate public clients trust: the
vendor fetches a one-time answer from `https://<public name>/api/v1/zulip-services/verify/...` within
ten seconds, so the proxy, the DNS name and the certificate come first, with no login or source list in
front of that path. On the chat host, as root:

1. `su zulip -c '/home/zulip/deployments/current/manage.py register_server --registration-transfer --agree-to-terms-of-service'`;
   it ends with "Mobile Push Notification Service registration successfully transferred."
2. `/home/zulip/deployments/current/scripts/restart-server`.
3. A converge: the plain call now succeeds as an update with the transferred id and key, and the role
   writes the marker.

The old record is taken over, not copied: its `zulip_org_key` becomes invalid, so any server still
using it loses push at once, and a paid plan moves with the record. What becomes of the organisations
the old server uploaded is the vendor's side and not readable here. The secrets file now holds the
transferred id and key, and the next dump carries them. The decision behind this is in
`doc/adr/a-chat-server-registers-at-the-vendors-push-service-only-where-the-site-states-it.md`.

### Switching push off

A server of an earlier release was installed with both on. A site that states
`zulip_enable_push_and_agree_to_terms: false` for it gets both settings off at its next converge: the server stops
forwarding and uploading, and the mobile apps get no notifications. The converge says in one line
that a registration made earlier stays at the vendor. The role never deactivates it, because that
cannot be undone without the vendor's support. Deactivating, and asking the vendor to delete what it
holds, is a hand step of the site's operator, after cancelling any paid plan. The command refuses
to run while the setting is off, so on the server, as root: set `ZULIP_SERVICE_PUSH_NOTIFICATIONS = True`
in `/etc/zulip/settings.py`, run
`su zulip -c '/home/zulip/deployments/current/manage.py register_server --deactivate'`, set the line
back to `False` and run `/home/zulip/deployments/current/scripts/restart-server` (the next converge
would also put it back). The server's credentials (`zulip_org_id`, `zulip_org_key`) stay in
`/etc/zulip/zulip-secrets.conf` and in every dump either way.

## Mail

The server sends mail only through the site's one `smtp-relay` provider (`doc/model/operations.md`);
without one it sends none: Zulip's dummy back end discards every mail without an error. A person
then gets no missed-message mail, no new-login notice, and the administrator no error report; joining
by an invitation link still works, since the sign-in is the issuer's.

With a relay, every converge holds `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` (starttls) or
`EMAIL_USE_SSL` (implicit), `EMAIL_HOST_USER` (empty without a login), `NOREPLY_EMAIL_ADDRESS`
(`noreply@<base domain>`) and `TOKENIZED_NOREPLY_EMAIL_ADDRESS` (`noreply-{token}@<base domain>`) in
`/etc/zulip/settings.py`, after the restore point with the role's other settings, and restarts the
server on a change. Without one it withdraws those lines, so a restored `/etc/zulip` does not send
through an earlier server's relay. The login's password is the slot `site/provider/<relay>/password`
(imported); the role writes it only as `email_password` in `/etc/zulip/zulip-secrets.conf` (root,
group zulip, mode 0640, `no_log`), never into `settings.py`. A login goes only over TLS: the role
refuses `zulip_email_tls: none` with a user.

Traps:

- The relay must let the host send for `noreply@`, `noreply-{token}@` and the administrator's
  address (`zulip_admin_email`), all of the base domain.
- The DNS rows for SPF, DKIM and DMARC of the base domain are the site's, in `dns-records.yml`; the
  product derives none of them, since they are the relay's. Where the zone host publishes an SPF row
  of its own, a `remove` row withdraws it.
- The sender is the base domain's, so a relay of the site's own that admits by source address admits
  the host's tunnel address, never a public address the provider assigned.

## Installed means finished

The role runs the installer where `/var/lib/fundament-zulip-installed` is absent and the installer's
own link `/home/zulip/deployments/current` is too, and writes the marker once the installer ended
with rc 0. The link alone proves nothing: the installer makes it before it creates the database. A
host with the link and no marker (installed by an older form of the role, or an installer that died)
counts as finished where `manage.py migrate --check` as the zulip user says every migration is
applied; the role then writes the marker and does not install again. Otherwise the run stops with
one line, because the installer's `create-database` drops and recreates the database and the role
will not do that over one it cannot read. If Postgres and the data volume are up and the install
never finished, remove the link as root (`rm /home/zulip/deployments/current`) and converge again:
the installer is meant to be retried.

Traps: the installer tarball is fetched against a sha256 (`vars/main.yml` pins the one of the default
version, `zulip_installer_sha256` states another's). A version without one is fetched unchecked: the
download task warns and `fundament check` lists a finding; a digest the file does not match stops the
download. The vendor publishes no checksum or signature, so the pinned value is first-use trust
until the operator has compared it once with a download he has looked at (`sha256sum` of the file). What
the installer then fetches itself (apt packages, Python wheels, node) is the vendor's and is not pinned
here. `zulip_version` is bumped only in lockstep with the live server, and a restore installs it;
`files/zulip_accounts.py` calls into Zulip's code and is checked again at each bump; the bots belong
to the organisation's first owner and are deactivated with that account; the OIDC block is written
after the installer so the current issuer wins over a restored one; a volume set up without a label
is labelled by hand before the role finds it without a `device` (`doc/linux.md#luks_volume`);
in-place upgrades are by hand.

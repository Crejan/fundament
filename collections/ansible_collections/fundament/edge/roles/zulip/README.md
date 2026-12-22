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
external issuer (client id the service name), `zulip_bots`. Site values: `zulip_admin_email`,
`zulip_organization_name`, `zulip_organization_owner` (all required), `zulip_version`, `zulip_installer_sha256`,
`zulip_installer_url` (an https URL without a trailing slash, checked at load), `zulip_oidc_display_name`,
`zulip_push_notifications` and `zulip_usage_statistics` (both false unless stated).

## The vendor's push service

The role never accepts a vendor's terms and never registers a server unless the site states it.
`zulip_push_notifications: true` states the site's acceptance of the vendor's Terms of Service,
Privacy Policy and Rules of Use for the Mobile Push Notification Service, in the name of
`zulip_admin_email`. The server is then registered at the vendor with its public name and that address,
the vendor gets the basic metadata of each organisation every hour, a site of more than ten users
needs a paid plan, and every organisation requires end-to-end encrypted notifications (an app older
than 12.0 gets none, where it would otherwise send content in clear through the vendor).
`zulip_usage_statistics: true` adds the usage statistics and is refused without the first. Both
false: the installer gets `--no-push-notifications --no-submit-usage-statistics`, and a site loses
only push notifications to the official mobile apps.

Every converge holds `ZULIP_SERVICE_PUSH_NOTIFICATIONS` and `ZULIP_SERVICE_SUBMIT_USAGE_STATISTICS` in
`/etc/zulip/settings.py` to the two values: the line the installer wrote is replaced in place, so the
file holds one assignment of each. The role registers with `manage.py register_server` once per name
and address: the file `/var/lib/fundament-zulip-push-registration` (written after a registration that
succeeded) says so, and the vendor is never asked. A first install registers through the installer
and then once more through the role, which fails the run where the installer only warned. A
dry run registers nothing and contacts nobody.

### Switching push off

A site that stated push before this role held the values (every earlier server was installed with
both on) and states nothing now gets both settings off at its next converge: the server stops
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
version, `zulip_installer_sha256` states another's), and a version without one stops the run before
its first change. The vendor publishes no checksum or signature, so the pinned value is first-use trust
until the operator has compared it once with a download he has looked at (`sha256sum` of the file). What
the installer then fetches itself (apt packages, Python wheels, node) is the vendor's and is not pinned
here. `zulip_version` is bumped only in lockstep with the live server, and a restore installs it;
`files/zulip_accounts.py` calls into Zulip's code and is checked again at each bump; the bots belong
to the organisation's first owner and are deactivated with that account; the OIDC block is written
after the installer so the current issuer wins over a restored one; a volume set up without a label
is labelled by hand before the role finds it without a `device` (`doc/linux.md#luks_volume`);
in-place upgrades are by hand.

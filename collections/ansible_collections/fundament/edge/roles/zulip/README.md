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
`zulip_installer_url` (an https URL without a trailing slash, checked at load), `zulip_oidc_display_name`.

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

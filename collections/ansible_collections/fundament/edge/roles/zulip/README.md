# zulip

A `zulip` service: the pinned installer with a self-signed certificate (the trusted one replaces it
through `cert_receive`, by the type's `certificate` block), Postgres and uploads bound onto a LUKS2 data volume the role opens
(formatting it only when blank), the sign-in at the site's issuer, and the three programs the
type's `restore` block names for `fundament.storage.backup` (dump, guard, load).

Inputs bound by `bind_zulip`: `zulip_hostname` (the first `via: self` publication, else the host's
name), the host's one volume (`zulip_data_device`, `zulip_data_mount`, `zulip_luks_mapper_name`,
`zulip_luks_key` from slot `host/<host>/luks-<volume>`), `zulip_oidc_*` from the site's IdP or
external issuer (client id the service name). Site values: `zulip_admin_email` (required),
`zulip_version`, `zulip_oidc_display_name`.

Traps: `zulip_version` is bumped only in lockstep with the live server, and a restore installs it;
the OIDC block is written last so the current issuer wins over a restored one; the volume needs
its `device`, the role does not probe; in-place upgrades and the first organisation's creation
link are by hand.

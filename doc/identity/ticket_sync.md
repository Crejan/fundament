# The ticket_sync role

`fundament.linux.ticket_sync` installs the Kerberos ticket renewal and
cross-host sync: a timer that runs `fundament-krb-sync`, and a session
hook that starts it at once when a login brings a fresh ticket. SSSD
renews only the tickets it minted; a ticket delegated by an `ssh -K` hop
or obtained by `kinit` is renewed by nothing else, and a `krb5p` home or
an onward hop fails once it lapses. Phase `service`, predicate
`realm_member`, on the families its row's `os` admits
([index.md](index.md#which-families)), after `identity_client` and `host_kit`. The program:
[../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync).

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the patterns, the ccache directory (the
client's contract), the unit and timer names, the regexp that finds an
earlier hook line.

## What the binding emits

`bind_ticket_sync`:

| Option | From |
|---|---|
| `ticket_sync_realm` | `people.realm(site)` |
| `ticket_sync_min_uid` | `realm().id_range` first; a directory site always states it |
| `ticket_sync_share` | true when a `query.home_mounts(site, host)` share has `sec` in `bindings.SHARE_SEC` (`krb5i`, `krb5p`) |
| `ticket_sync_kit_prefix` | the host's resolved `host_kit_prefix` |

Sharing is on when `ticket_sync_share` and the class value
`ticket_sync_share_enabled` (default true) both are. A shared ticket lets
a password typed at any internal login spare the bastion's prompt, so a
site whose internal hosts are not reached through a bastion turns it off.
Plain `krb5` authenticates the mount but not the data, so anyone on the
path could plant the shared copy: a home of that flavour shares no ticket.
Before storage declares a `krb5i` or `krb5p` home no host mounts one, and
the sync stays local. A shared ticket never skips the login gate's
password ([login_gate.md#the-gate](login_gate.md#the-gate)).

Class values with mechanism defaults: `ticket_sync_enabled` (a class
nobody logs in on turns it off), `ticket_sync_renew`, `ticket_sync_sweep`
and the integer-second timings `ticket_sync_renew_before`, `_interval`
(the timer's period), `_margin`, `_share_timeout`, `_start_timeout` (the
unit's start timeout).

## Order of a converge

Enabled:

1. **Guard**: the realm, the uid floor, the prefix a canonical path, the
   timings positive.
2. Settings `/etc/fundament/krb-sync.json`: realm, uid floor, ccache
   directory, the switches and timings, and `share` as above.
3. The units `fundament-krb-sync.service` (oneshot, no `PrivateTmp`,
   since the ccaches are the host's `/tmp`; after SSSD, `rpc-gssd` and the
   network; runtime directory `/run/fundament/krb-sync`, kept between
   ticks; state directory `/var/lib/fundament/krb-sync`, 0700, for the
   share record
   ([../host/programs.md#the-share-record](../host/programs.md#the-share-record));
   `ExecStart` the kit's entry point) and `.timer` (after boot,
   then every interval).
4. Daemon reload on a changed unit; the timer enabled and started.
5. Last, the session hook, `ticket_sync_pam_line`
   (`pam_exec` of `<prefix>/current/venv/bin/python -I -m
   fundament_host.identity.kick`), as the `pam-auth-update` profile
   `/usr/share/pam-configs/fundament-ticket-sync` (a template, the kit
   prefix being a role input): additional, interactive-only, priority 0,
   so it sorts last in the session phase. First the hook an earlier
   release appended to `common-session` is taken out
   (`ticket_sync_old_hook`: that line joins its words with spaces, the
   line `pam-auth-update` writes from the profile has a tab after
   `session`, so the pattern never matches the profile's). `pam-auth-update
   --package --enable fundament-ticket-sync` runs when the profile changed
   or the line is missing; then (not in check mode) the profile's line must
   be the only line of `common-session` that starts the sync, else the role
   fails naming `pam-auth-update --force`, since `pam-auth-update` leaves a
   locally modified stack alone. The unit exists before the hook asks for
   it.

Disabled: the hook out first (the earlier release's appended line, then
`pam-auth-update --package --remove fundament-ticket-sync`, then the
profile file deleted, the order Debian's package scripts use); then (not
in check mode) no line of `common-session` may still start the sync, else
the role fails naming `pam-auth-update --force`; then the timer stopped
and disabled; settings and units stay. Reversed, a login would start a
unit about to go.

`optional` keeps a failing hook from refusing a session; the hook itself
exits 0 always.

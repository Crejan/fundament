# The login_gate role

`fundament.linux.login_gate` asks a person logging in over SSH for a key
and the directory password, or a delegated ticket, and skips the password
while the login's ticket comes from a recent authentication. Root, the
host's command accounts and the unattended accounts log in by key alone.
Phase `identity`, predicate `realm_member`, on the families its row's `os`
admits ([index.md](index.md#which-families)), after `identity_client` and
`host_kit`. Managed hosts are converged as root, so the exemption is the
run's own login path: every step below is ordered against a lockout.

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the patterns, the drop-in path and its
staged name, the drop-in name pattern, the methods,
the probe login (which need not exist and is never exempt), the keys
command, the sshd unit, the PAM control and the regexp that finds an
earlier gate line.

## What the binding emits

`bind_login_gate`:

| Option | From |
|---|---|
| `login_gate_realm` | `people.realm(site)` |
| `login_gate_max_authtime_age` | `realm().reauth_after` in seconds; it falls back to `max_life` |
| `login_gate_renewable_lifetime` | `realm().max_renew` in seconds, the client's number ([identity_client.md#what-the-binding-emits](identity_client.md#what-the-binding-emits)) |
| `login_gate_pubkey_only` | `people.pubkey_only(site, host)`: `root`, then the host's command accounts, then every active account with `unattended`, each sorted, each once, each a `LOGIN` |
| `login_gate_kit_prefix` | the host's resolved `host_kit_prefix` |
| `login_gate_addresses` | `bindings.own_addresses(site, host)`, as the client's ([identity_client.md#what-the-binding-emits](identity_client.md#what-the-binding-emits)) |

`login_gate_enabled` (default true) is a class value: a site without the
password cadence turns it off and keeps the join.

## Order of a converge

Enabled:

1. **Guard**: the realm, the integers, each exempt login a `LOGIN` with
   `root` first and no duplicate, the prefix a canonical path, each own
   address an address.
2. Settings `/etc/fundament/login-gate.json` (realm, age, window).
3. In one `block`, `05-` staged, checked whole, then put in place:
   - **Stage**: the drop-in rendered to `05-fundament-mfa.conf.pending`
     beside its place (`login_gate_staged`), a name outside sshd's
     `*.conf` glob, validated with `sshd -t -f`:
     `AuthenticationMethods gssapi-with-mic
     publickey,keyboard-interactive:pam`, keyboard-interactive on, then
     `Match User <exempt list>` with `publickey`. `/run/sshd` is ensured
     first.
   - **Probe configuration**: the drop-ins of `/etc/ssh/sshd_config.d`
     listed; a name an `Include` line cannot carry unquoted
     (`login_gate_dropin_name`) fails the role. The template
     `probe-sshd_config.j2` writes `/run/fundament/login-gate-sshd_config`
     (0600): one `Include` per live drop-in in sshd's order (sorted
     case-sensitively, byte order, as sshd's glob in the C locale) with the
     staged file in `05-`'s place, then the main file. The main file's
     glob reads the drop-ins a second time; sshd keeps the first value, so
     the second read changes nothing, and the staged file is no `*.conf`
     it would read.
   - **Check**, against the probe configuration (not in check mode):
     `sshd -t`, then `sshd -T -C` for every exempt login and the probe,
     each from loopback and from each of `login_gate_addresses` (a `Match
     Address` block of an earlier drop-in can differ by source):
     - `publickey` for every exempt login from every source;
     - the MFA pair for the probe from every source, with
       keyboard-interactive, `UsePAM` and GSSAPI on (the last from the
       installer's drop-in: the check makes the dependency loud);
     - keys command `none` for root (the client's `03-`,
       [identity_client.md#order-of-a-converge](identity_client.md#order-of-a-converge)),
       SSSD's for the probe; the other exempt logins are exempt from the
       second factor only and take their keys from SSSD: the `Match` did not swallow the `50-` drop-in
       after it.
   - **Reload marker**: whether the checked file would change the live
     `05-`, asked in check mode; if so,
     `/var/lib/fundament/login-gate.reload-pending` goes down before the
     rename ([The reload marker](#the-reload-marker)).
   - **Rename**: the checked file copied over `05-` with `copy
     remote_src`, a temporary file renamed onto the destination: the live
     `05-` is the old checked one or the new checked one, never part of
     either.
4. `rescue`: the gate's PAM line out, `05-` and the staged file removed,
   then the role fails with the effective lines and the likely cause
   ([The lockout paths](#the-lockout-paths)). After the block the staged
   file is removed.
5. Whether the PAM line would change, asked in check mode with the same
   arguments as step 7.
6. When the drop-in changed, the PAM line is still to come or the marker
   exists: `sshd -t`, then a reload, inline; then the marker cleared. No handler: with password authentication on,
   the gate's success would otherwise stand for the password until a
   queued handler ran. The PAM condition: a run that wrote `05-` and
   stopped before its reload must not let the next run put the gate in
   front of a running sshd that never read `05-`. A converged run changes
   nothing and reloads nothing.
7. Last, the PAM line, before `@include common-auth` in `/etc/pam.d/sshd`,
   replacing any earlier gate line:
   `auth [success=done default=ignore] pam_exec.so quiet <prefix>/current/venv/bin/python -I -m fundament_host.identity.gate`.

Disabled: the PAM line out first; a staged file an interrupted run left
removed; the marker put down while `05-` is still present; then the drop-in removed, test and reload while the drop-in
changed or the marker exists, and the marker cleared. A disable path that
took the drop-in first would leave PAM pointing at a gate sshd no longer
asks for.

### The reload marker

A changed `05-` reaches sshd only with a reload. A run that stopped in
between left the running sshd on the old drop-in, and the next run, finding
`05-` unchanged, would not reload: a newly exempt unattended or command
account would stay behind the second factor, or a removed drop-in stay in
force, until the next change. So the marker
`/var/lib/fundament/login-gate.reload-pending` goes down before `05-`
changes, on the way in and on the way out, and is cleared only after the
test and reload; while it exists every run tests and reloads. A leftover
marker on a host means the last run did not reload sshd; the next run
does.

`05-` sorts after a bastion's `00-`, `admin_keys`'s `03-`
([../base/admin_keys.md](../base/admin_keys.md)), the client's `03-` and
the installer's `04-`, and before the client's `50-`. `admin_keys`'s
`03-` sorts before the `Match` and is not re-checked here.

## The gate

Exit 0 skips the rest of the auth stack; anything else falls through to
`pam_sss`, which prompts for the password and acquires a ticket. The
control `[success=done default=ignore]` makes every failure, a missing kit
included, only add a prompt: the gate can refuse a shortcut, never a
login. The program: [../host/programs.md#the-login-gate](../host/programs.md#the-login-gate).

The gate assures the user's own recent authentication. A ticket the
sync's user step copied from the shared copy in the home is never one:
whoever can write the home as the user (the file server's root, a
restore, a writer on the path) could have chosen its bytes, so the gate
refuses it through the sync's share record
([../host/programs.md#the-share-record](../host/programs.md#the-share-record)).
The cost: after a share-sourced ticket the user's SSH login asks the
password until a password login on that host replaces the ticket. The
gate is not a defence against a process already running as that user on
the host, and forging a cache there needs exactly such a process. The
ticket is not validated against the host keytab
([../decisions/2026-10-29-identity-client-fixes.md#open](../decisions/2026-10-29-identity-client-fixes.md#open)).

## The lockout paths

| Attack | Holds |
|---|---|
| sshd before OpenSSH 8.9 ignores or mis-scopes a `Match` in an included file: root would need the MFA pair | The effective check runs on the host's own sshd; the rescue removes `05-` before any reload reads it, so `force_handlers` reloads a configuration without it. The failure names the release; the host keeps the join and logs in by key, without a gate. No version table: the check tests the sshd that runs. |
| Another role's handler, a package or a reboot reloads sshd while an unchecked `05-` is on disk, an interrupted run included | `05-` is checked staged under a name sshd does not read and renamed into place only after the check of the whole configuration. |
| A name in the `Match` list that is a pattern or empty | `LOGIN` at load, in the binding and in the guard; the template joins the checked list. |
| A command account or an unattended account forgotten | Derived, not listed; rendered tests on both fixtures. |
| A cache planted at the user's predictable `/tmp` name | The gate reads the canonical cache itself and refuses one the user does not own or another user may write ([../host/programs.md#the-login-gate](../host/programs.md#the-login-gate)); the cost is a password prompt. The sync's root pass removes a cache name another owner holds ([../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync)). |
| A ticket planted in the shared copy in the home | The gate refuses what a share step wrote ([../host/programs.md#the-share-record](../host/programs.md#the-share-record)). |
| An interrupted run left `05-` on disk but unread by sshd | [The reload marker](#the-reload-marker) and the PAM condition of step 6. |
| The gate's interpreter missing or broken | The PAM control: a prompt is added, nothing refused. |
| A `.pth` planted through the caller's environment runs as root | `python -I -m`; the gate starts no child. |
| SSSD down in the account phase, or a hung responder at key lookup | Local accounts skip `pam_sss` in the account and session phases; root takes no keys command ([identity_client.md#order-of-a-converge](identity_client.md#order-of-a-converge)). |
| `sshd -t` fails for lack of `/run/sshd` | Ensured before every validation. |

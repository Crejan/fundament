# The login_gate role

`fundament.core.login_gate` asks a person logging in over SSH for a key
and the directory password, or a delegated ticket, and skips the password
while the login's ticket comes from a recent authentication. Root, the
host's command accounts and the unattended accounts log in by key alone.
Phase `identity`, predicate `realm_member`, after `identity_client` and
`host_kit`. Managed hosts are converged as root, so the exemption is the
run's own login path: every step below is ordered against a lockout.

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the patterns, the drop-in path, the methods,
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
3. **Reload marker**: `/var/lib/fundament` ensured; whether `05-` would
   change, asked in check mode; if so,
   `/var/lib/fundament/login-gate.reload-pending` is put down before the
   write ([The reload marker](#the-reload-marker)).
4. In one `block`: the drop-in `05-fundament-mfa.conf`, validated with
   `sshd -t -f`: `AuthenticationMethods gssapi-with-mic
   publickey,keyboard-interactive:pam`, keyboard-interactive on, then
   `Match User <exempt list>` with `publickey`. `/run/sshd` is ensured
   first. Then the effective check, `sshd -T -C` for every exempt login
   and the probe, each from loopback and from each of
   `login_gate_addresses` (a `Match Address` block of an earlier drop-in
   can differ by source; not in check mode):
   - `publickey` for every exempt login from every source;
   - the MFA pair for the probe from every source, with keyboard-interactive, `UsePAM` and
     GSSAPI on (the last from the installer's drop-in: the check makes the
     dependency loud);
   - the client's keys command for root and the probe: the `Match` did not
     swallow the `50-` drop-in after it.
5. `rescue`: the gate's PAM line out, `05-` removed, then the role fails
   with the effective lines and the likely cause
   ([The lockout paths](#the-lockout-paths)).
6. Whether the PAM line would change, asked in check mode with the same
   arguments as step 8.
7. When the drop-in changed, the PAM line is still to come or the marker
   exists: `sshd -t`, then a reload, inline; then the marker cleared. No handler: with password authentication on,
   the gate's success would otherwise stand for the password until a
   queued handler ran. The PAM condition: a run that wrote `05-` and
   stopped before its reload must not let the next run put the gate in
   front of a running sshd that never read `05-`. A converged run changes
   nothing and reloads nothing.
8. Last, the PAM line, before `@include common-auth` in `/etc/pam.d/sshd`,
   replacing any earlier gate line:
   `auth [success=done default=ignore] pam_exec.so quiet <prefix>/current/venv/bin/python -I -m fundament_host.identity.gate`.

Disabled: the PAM line out first; the marker put down while `05-` is
still present; then the drop-in removed, test and reload while the drop-in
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

`05-` sorts after a bastion's `00-` and before the client's `50-`
([../base/admin_keys.md](../base/admin_keys.md) owns `03-`, which sorts
before the `Match` and is not re-checked here).

## The gate

Exit 0 skips the rest of the auth stack; anything else falls through to
`pam_sss`, which prompts for the password and acquires a ticket. The
control `[success=done default=ignore]` makes every failure, a missing kit
included, only add a prompt: the gate can refuse a shortcut, never a
login. The program: [../host/programs.md#the-login-gate](../host/programs.md#the-login-gate).

The gate assures the user's own recent authentication. It is not a
defence against a process already running as that user, and forging a
cache needs exactly such a process. The ticket is not validated against
the host keytab
([../decisions/2026-10-29-identity-client.md#open](../decisions/2026-10-29-identity-client.md#open)).

## The lockout paths

| Attack | Holds |
|---|---|
| sshd before OpenSSH 8.9 ignores or mis-scopes a `Match` in an included file: root would need the MFA pair | The effective check runs on the host's own sshd; the rescue removes `05-` before any reload reads it, so `force_handlers` reloads a configuration without it. The failure names the release; the host keeps the join and logs in by key, without a gate. No version table: the check tests the sshd that runs. |
| Another role's handler reloads sshd while an unchecked `05-` is on disk | `05-` is removed in the block that wrote it. |
| A name in the `Match` list that is a pattern or empty | `LOGIN` at load, in the binding and in the guard; the template joins the checked list. |
| A command account or an unattended account forgotten | Derived, not listed; rendered tests on both fixtures. |
| A cache planted at the user's predictable `/tmp` name | The gate reads the canonical cache itself and refuses one the user does not own or another user may write ([../host/programs.md#the-login-gate](../host/programs.md#the-login-gate)); the cost is a password prompt. |
| An interrupted run left `05-` on disk but unread by sshd | [The reload marker](#the-reload-marker) and the PAM condition of step 7. |
| The gate's interpreter missing or broken | The PAM control: a prompt is added, nothing refused. |
| A `.pth` planted through the caller's environment runs as root | `python -I -m`; the gate starts no child. |
| SSSD down in the account phase | The client's `common-account` ([identity_client.md#order-of-a-converge](identity_client.md#order-of-a-converge)). |
| `sshd -t` fails for lack of `/run/sshd` | Ensured before every validation. |

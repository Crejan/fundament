# Identity client fixes

Branch `agent/identity-client-fixes`. Layout and format:
`../conventions/index.md`.

## Change

Decision 58, the thirteen rulings of the identity client's guiding
review, on `identity_client`, `login_gate`, `ticket_sync`, `host_kit`, the
host domain `fundament_host.identity` and the model's bindings, catalogue,
people and role surface. `fundament.core` 0.8.1, `fundament-model` 0.8.1,
`fundament-host` 0.3.1.

## Decisions

1. **Local accounts skip `pam_sss`** (ruling 1), in the account and the
   session phase. `common-account`, written whole, puts
   `[success=1 default=ignore] pam_localuser.so` before `pam_sss`;
   `common-session` stays `pam-auth-update`'s, so the role inserts the
   same jump directly before the sss profile's `pam_sss` line, refuses a
   stack without that profile and checks that every `pam_sss` session
   line follows the jump, which refuses a `pam_localuser` line elsewhere.
   Reason:
   a stopped or crash-looping SSSD leaves its socket file behind, and
   `pam_sss` then answers an error, never `user_unknown`, so
   `user_unknown=ignore` alone did not keep root, the automation login and
   cron off SSSD. Home:
   [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge),
   [../identity/index.md#how-a-person-logs-in](../identity/index.md#how-a-person-logs-in).
2. **The gate refuses share-sourced tickets** (ruling 2). The root pass
   wraps every user step, while the share is configured, between a
   pending line and the sha256 of what the step wrote into the canonical
   ccache, in a per-uid share record; the gate refuses a recorded content,
   every cache of the uid while the pending line stands, and every cache
   on a record it cannot trust. The record fails closed: without a
   writable record the step does not run; a pending line an interrupted
   pass left records the current canonical as share-sourced; an
   unreadable record is kept, logged, and the step skipped, so the gate
   goes on refusing until an operator removes it; a record is pruned only
   when no `krb5cc_<uid>` of any type exists. Only the canonical is
   tracked: it is the one cache the gate reads. Chosen over bringing
   keytab validation forward. Home:
   [../host/programs.md#the-share-record](../host/programs.md#the-share-record).
3. **The share record is state, not runtime**:
   `/var/lib/fundament/krb-sync/share-sourced/<uid>`, the unit's
   `StateDirectory`, root 0700. Reason: `/tmp` may outlive a reboot and
   its copies with it, and a record under `/run` would not. The ruling
   named the runtime directory; see Open. Home:
   [../host/programs.md#the-share-record](../host/programs.md#the-share-record),
   [../identity/ticket_sync.md#order-of-a-converge](../identity/ticket_sync.md#order-of-a-converge).
4. **Sharing binds only over `krb5i` or `krb5p`** (ruling 2,
   `bindings.SHARE_SEC`). Reason: plain `krb5` authenticates the mount,
   not the data, so anyone on the path could plant the shared copy.
   Revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entry 18, which bound on any `krb5*`. Home:
   [../identity/ticket_sync.md#what-the-binding-emits](../identity/ticket_sync.md#what-the-binding-emits).
5. **Foreign cache names go** (ruling 3). A `krb5cc_<uid>` name in sticky
   `/tmp` that the uid does not own, of any type, is unlinked by root, the
   owner read again just before, and logged; one that will not go is
   logged hourly. Reason: the user's own login cannot replace or remove
   it. Home:
   [../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync).
6. **`05-` is staged and checked whole** (ruling 4). `login_gate` writes
   `05-fundament-mfa.conf.pending`, outside sshd's `*.conf` glob, checks
   `sshd -t` and every `sshd -T -C` probe against a probe configuration
   that includes the live drop-ins in sshd's order with the staged file in
   `05-`'s place, then the main file, and renames the checked file into
   place with `copy remote_src`. The rescue and the disable path remove
   the staged file; a drop-in name an `Include` line cannot carry is
   refused. Reason: no reload, a reboot's or a package's included, ever
   reads an unchecked `05-`. Revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entries 15 and 25 (the drop-in written in place and removed by the
   rescue). Home:
   [../identity/login_gate.md#order-of-a-converge](../identity/login_gate.md#order-of-a-converge).
7. **Root alone takes no keys command** (ruling 5, narrower than its
   wording). `03-fundament-root-keys.conf`, a static file: `Match User
   root`, `AuthorizedKeysCommand none`; root's keys come from the file
   `admin_keys` writes. `03-`, because the installer's `04-ipa.conf` sets
   SSSD's command for everyone and sshd keeps the first value. Both roles
   assert `none` for root and SSSD's command for the probe. Reason: a
   hung SSSD responder must not hold root's login past `LoginGraceTime`.
   The ruling named the command accounts too, but the model holds a
   command account's key only as a store slot whose delivery to the host
   (decision 29) is not built, so no file exists for `none` to fall back
   on; they keep SSSD's command until that delivery writes their key
   file. Unattended directory accounts keep SSSD's command: only SSSD
   serves their keys, and they are exempt from the second factor only.
   No bound list (`identity_client_pubkey_only` is not built). Revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entry 15 (the keys command asserted for root). Home:
   [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
8. **SSSD restarts inline; every responder socket runs** (ruling 6). The
   services line is removed and SSSD restarted in the task list when it
   or the checked drop-in changed; the restart handler is gone. Then the
   nss, pam, pam-priv, ssh and sudo sockets are enabled and started (a
   refusal restarts SSSD once and retries; `sssd-pam-priv.socket` is
   skipped with a note where the package ships none), and `getent -s sss
   group` of
   the probe group must answer, retried. Reason: the sockets start only
   once SSSD runs without the services line, and the lookup probes the
   configuration just checked. Revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entry 31 (the restart queued as a handler). Home:
   [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
9. **The keytab is proven every run** (ruling 7). New module
   `fundament.core.krb5_host_ticket` (`kinit -k` into a memory cache) runs
   on every converge of an enrolled host; `module_utils/krb5_host.py` is
   shared with `ipa_join`. An unreachable KDC and a clock skew past the
   KDC's limit have their own messages naming no re-arm (the skew: fix
   the host's time); a refused key names host-disable, re-arm and the uninstall
   by hand. Reason: a key the KDC stopped accepting is found by the next
   converge, not by a user. Home:
   [../identity/identity_client.md#modules](../identity/identity_client.md#modules).
10. **Enrolled means the model principal among the keytab's** (ruling 8);
    extra host principals are reported, never unenrolled. Reason: an
    uninstall unenrols a working host on the directory and the rejoin
    finds its password consumed. Revises
    [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
    entry 20 (exactly the model's principal). Home:
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
11. **The join slot is bound as plain text** (ruling 9).
    `identity_client_join_password` becomes `identity_client_join_slot`,
    the ref; the join task looks it up with `fundament.core.secret` inside
    the join block. Reason: argument validation templates every option at
    role entry, so a bound lookup was read on every run of a joined host.
    Revises the lazy lookup of
    [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
    entry 6. Home:
    [../identity/identity_client.md#the-join](../identity/identity_client.md#the-join).
12. **Renewals are capped** (ruling 10): at most `sync.MAX_RENEW_PER_UID`
    (4) paths per uid and tick, the canonical first, the rest logged
    hourly; the step copies the freshest ticket into them. Reason: each
    renewal costs up to `KINIT_TIMEOUT`, and one user's many delegated
    ccaches must not push the tick past its start timeout. Home:
    [../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync).
13. **A type's `realm_ca.restart` units are among its `units`** (ruling
    11), checked at load. Reason: `ca_trust` restarts by name, and a unit
    the type does not run is no restart of the type's. Home:
    [../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule).
14. **`validate:` and `environment:` are literal** (ruling 12), rules of
    the role surface. A `validate:` is an argv in one string: literal, an
    absolute program first, no shell. An `environment:` is a literal
    mapping with literal names, and the names in
    `rolesurface.ENV_REFUSED` (what the loader, libc, an interpreter, a
    library or a shell takes code, a search path, options or trust from,
    `PATH` included) are refused even literal; values may be templated. Reason: the review's probe role (a templated validate
    program and argument, `LD_PRELOAD` from a site value) passed the
    surface. Home:
    [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
15. **`host_kit` meets the literal rule without an exception**: the two uv
    tasks take a literal `UV_*` mapping, and `host_kit_python_mirror`
    moves from `UV_PYTHON_INSTALL_MIRROR` to the sync's
    `--python-install-mirror` argument, so no name is conditional. The two
    `umask` exceptions carry their new digests. Home:
    [../host/kit.md#the-environment-routine](../host/kit.md#the-environment-routine).
16. **A parked host is no realm member** (ruling 13): it derives no join
    slot and runs no identity row. Home:
    [../model/inventory.md#realm-members](../model/inventory.md#realm-members).
17. **The gate's limit, narrower** (decision 57 as revised). The gate
    refuses share-sourced caches (entry 2), so a writer of the home no
    longer stands in for the password. It remains no defence against a
    process already running as the user on the host. Revises
    [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
    entry 34. Home:
    [../identity/login_gate.md#the-gate](../identity/login_gate.md#the-gate).

## Consequences

- A ticket that reached a host through the shared copy costs a password
  prompt at that host's SSH login until a password login there replaces
  it; a password login that lands during a share step counts as
  share-sourced too.
- A `KRB-SYNC-RECORD-UNREADABLE` line means that user's SSH asks the
  password and the sync skips the user until
  `/var/lib/fundament/krb-sync/share-sourced/<uid>` is checked and
  removed by hand.
- A clock-skew failure at the keytab proof or the join means fixing the
  host's time source, not a re-arm.
- On realm members the command accounts' keys come from SSSD; a hung
  SSSD can hold their logins until their key delivery exists.
- A `/home` share of `sec` `krb5` no longer shares tickets; `krb5i` or
  `krb5p` does.
- An enrolled host whose key the KDC refuses fails every converge with
  the re-arm text; the operator disables and re-arms the entry, runs the
  uninstall on the host by hand and converges
  ([../identity/index.md#until-the-server-theme-exists](../identity/index.md#until-the-server-theme-exists)).
- Extra host principals in a keytab are reported on every converge;
  `ipa-rmkeytab` removes them where they are no deliberate alias.
- A leftover `/etc/ssh/sshd_config.d/05-fundament-mfa.conf.pending` means
  an interrupted `login_gate` run; the next run removes it.
- A site role's `validate:` and `environment:` follow the literal rules;
  an optional value goes on the argv.

## Open

- **Ruling against build**: ruling 2 named the sync's root-only runtime
  directory for the record; it is built in the state directory (entry 3).
  The operator confirms.
- **Ruling against build**: ruling 5 named root and the command accounts
  for `AuthorizedKeysCommand none`; built for root alone (entry 7). The
  operator confirms.
- **Backlog**: the command accounts' key delivery (decision 29: the key
  file on the host, with `from=` and expiry); once it writes their key
  file, they join root in `03-` (entry 7).
- **Remaining SSSD dependency of local accounts** (ruling 1): NSS group
  lookups, `group: files sss`, still ask SSSD for a local account's
  supplementary groups; unchanged.
- **Backlog**: a host leaving the realm (removing `05-`, the PAM lines,
  the session hook, the keys drop-ins), with host decommissioning (ruling
  13).
- **identity-backlog**: validation of the gate's ticket against the host
  keytab, now only against a process running as the user (entry 17).
- **Not verified**: any play or host run; `pam_localuser` and the jump on
  a real PAM stack; sshd honouring `AuthorizedKeysCommand none` and the
  probe configuration's double include on a real sshd; socket activation
  and the `getent` probe against a real SSSD; `uv sync
  --python-install-mirror` on a host; `kinit`'s KDC-unreachable texts
  beyond the two MIT messages the tests carry, and the skew text beyond
  its one string; the `sssd-pam-priv.socket` unit path on a real SSSD
  package.

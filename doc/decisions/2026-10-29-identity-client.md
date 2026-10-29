# Identity client

Branch `agent/identity-client`. Layout and format: `../conventions/index.md`.

## Change

The client side of the identity platform: the roles `identity_client`,
`login_gate`, `ticket_sync` and `ca_trust` of `fundament.core`, the modules
`krb5_keytab`, `ipa_join`, `krb5_ccache_guard` and `ca_anchors`; the
profile `directory-client` and `base`'s `ca_trust` row; the join slot, the
realm CA's public file, four bindings and their queries in the model; the
host domain `fundament_host.identity` (gate, sync, user step, session hook,
ccache reader, ticket rules). Decisions 55 and 56. `fundament.core` 0.8.0,
`fundament-model` 0.8.0 (depends on `fundament-host>=0.3.0`),
`fundament-host` 0.3.0; `fundament-secrets` 0.3.6 and `fundament-cli` 0.2.5
untouched.

## Decisions

1. **How a host joins** (decision 55, C1). No client reads the realm
   admin's password. The directory's hub step pre-creates each realm
   member's host entry under the model FQDN, binds it into its hostgroups
   and arms an entry without a keytab with the host's one-time password
   `host/<h>/join-password`; the client joins with that password and the
   realm CA's public file as `--ca-cert-file`. No `--force-join`; a lost
   keytab is re-armed on the server side. Reason: the realm admin's
   password would be the widest secret any client run holds, the
   reference's delegated self-binding is refused by decision 49, and the
   pin closes the unauthenticated CA fetch of an unattended join. Cost: a
   half-failed install becomes an operator action, and nothing joins until
   the server theme or a manual arm. Home:
   [../identity/identity_client.md#the-join](../identity/identity_client.md#the-join),
   [../identity/index.md#boundary-with-the-server-theme](../identity/index.md#boundary-with-the-server-theme).
2. **Debian family only** (decision 55, C2). `identity_client` refuses any
   other family by name. Reason: the PAM files the role writes are
   Debian's; an RHEL path (authselect, `system-auth`) has no reference and
   no site, and an untested path is worse than a refusal. Home:
   [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
3. **One SSH client drop-in, no `ForwardAgent`** (decision 55, C3), no
   host-key exception. Reason: where the SSH baseline runs, forwarding is
   refused anyway; where it works, it hands the user's agent to root on
   the far host; GSSAPI delegation is the in-realm path. A site that
   forwards agents writes its own site role; whether the first site does
   is asked in its port. Home:
   [../identity/identity_client.md#the-ssh-client-drop-in](../identity/identity_client.md#the-ssh-client-drop-in).
4. **The first live run is the operator's** (decision 55, C4): a throwaway
   realm on the operator's cluster, a fresh VM joined twice (fail, arm,
   join), then one enrolled host of the first site. The build did not wait
   for it. Home:
   [../identity/index.md#what-the-operator-still-verifies](../identity/index.md#what-the-operator-still-verifies).
5. **Realm members refuse to render without the realm CA's public file**
   (decision 55, as decision 51 D5 for the automation key). The file is
   `public/realm-ca.pem`, read from the snapshot and checked whole at
   load; a missing file loads, and every binding that needs it refuses, so
   the pre-flight refuses every realm member and every
   `realm_ca_consumer` as a target. Home:
   [../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file).
6. **The one-time password on the installer's argv** (decision 56, C-Q1).
   Accepted: the installer has no stdin path in one-time-password mode and
   hands the value on to `ipa-join -w`. The join runs once and is never
   retried; success is a ticket for the host principal from the new keytab
   (`kinit -k`), never the installer's exit code alone; a failure names
   the re-arm. Exposure: the install's seconds in the process list of the
   host being joined; on disk only masked in the installer's log.
   Everything else of the secret path holds (lazy lookup, `no_log`, the
   pipelining assert, only the keytab written). The alternative, a keytab
   by slot, would put a long-lived secret in the store. Home:
   [../identity/identity_client.md#the-join](../identity/identity_client.md#the-join).
7. **The login gate trusts the effective sshd check alone** (decision 56,
   C-Q2), no version table. Its failure removes `05-` and the gate's PAM
   line, and the message names sshd before 8.9 (which ignored or
   mis-scoped `Match` in included files). The host keeps the join and
   logs in by key, without a gate. Reason: the check tests
   the sshd that runs, not a release list. Home:
   [../identity/login_gate.md#the-lockout-paths](../identity/login_gate.md#the-lockout-paths).
8. **The model imports `fundament_host.x509` and nothing else of the host
   library** (decision 56, D5). `fundament-model` depends on
   `fundament-host>=0.3.0` for the strict DER reader that checks the CA
   file; a fresh-interpreter test holds the import set. Reason: one DER
   reader, stdlib only, rather than a second one in the model. Home:
   [../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file).
9. **The join is a module, `fundament.core.ipa_join`** (D1). It builds the
   argv from checked parameters, one `--server` per server, and masks the
   password in every returned string; `--hostname`, `--principal`,
   `--force-join` and `--mkhomedir` cannot be asked for. Reason: a
   variable number of `--server` flags is no literal argv, which the role
   surface requires. It also takes the host's model name, for the slot ref
   in its message. Home:
   [../identity/identity_client.md#modules](../identity/identity_client.md#modules).
10. **Trust anchors are a module, `fundament.core.ca_anchors`** (D3): one
    certificate per anchor file (`c_rehash` skips a bundle), PEM rebuilt
    at 64 columns, extra files removed, atomic, no link followed. Reason:
    a computed template `dest` is apt text under the role surface, and a
    variable number of certificates needs computed names. A change first
    creates the pending marker `/var/lib/fundament/ca-trust.pending`;
    `ca_trust` rebuilds the store and restarts its units, inline, while the
    marker exists and clears it last. Reason: a run interrupted between
    the anchors and the rebuild would otherwise leave unchanged anchors on
    an old store for good; handlers would not help, as an interrupted
    connection loses them too. Home:
    [../identity/ca_trust.md](../identity/ca_trust.md).
11. **Certificates are bound as one base64 string each** (D4, adjusted
    from the note's list of 64-column lines): `Site.realm_ca`
    holds each certificate's DER re-encoded as one canonical base64
    string, and `ca_anchors` and the client's CA template wrap it. Reason:
    the control-character refusal on bound strings rules out PEM text, and
    the model's list type holds strings, not lists. Home:
    [../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file).
12. **The CA file's place** (D5): `public/realm-ca.pem`, `.pem` so the
    store's walk of `.pub` halves never takes it for an orphan, top-level
    so it collides with no namespace directory; `layout_reads` admits it,
    so a git-ignored file is refused by the converge's ignored-file check
    rather than loading as missing. Home:
    [../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file).
13. **The keytab reader parses the keytab file** (D6), not `klist -k`
    output: no subprocess, no locale, testable on fixture bytes; it returns
    principals, never key material. Home:
    [../identity/identity_client.md#modules](../identity/identity_client.md#modules).
14. **Order of the rows** (D7). `identity_client` runs after `admin_keys`
    only; `login_gate` after `identity_client` and `host_kit`; `ticket_sync`
    in `service` after both. Reason: root's key source is final before the
    client changes how sshd authenticates; the ccache guard is a module, so
    the client consumes no kit program, and the gate does. Home:
    `catalogue/profiles.yml`, [../identity/index.md#order-and-why](../identity/index.md#order-and-why).
15. **`login_gate`'s effective check leaves `03-` to `admin_keys`** (D8)
    and adds `gssapiauthentication yes` and the keys command for root and
    the probe; the drop-in is written and checked in one `block`, and the
    `rescue` removes `05-` and the gate's PAM line. Reason: `03-` sorts
    before the `Match`, which cannot affect it, and its value is another
    role's variable. Home:
    [../identity/login_gate.md#order-of-a-converge](../identity/login_gate.md#order-of-a-converge).
16. **`login_gate` reloads sshd inline, after the check and before its PAM
    line, with no handler**, whenever the drop-in changed or the
    PAM line is still to come (asked first in check mode), not on every
    run. Reason: with password authentication on, the gate's success would
    stand for the password until a queued handler ran; and a run that
    wrote `05-` and stopped before its reload would let the next run put
    the gate in front of an sshd that never read `05-`. A converged run
    stays `changed=0`. A reload marker,
    `/var/lib/fundament/login-gate.reload-pending`, goes down before `05-`
    changes (enable and disable) and is cleared only after the test and
    reload; while it exists every run reloads. Reason: a run interrupted
    between the write and the reload would otherwise leave sshd on the old
    drop-in until the next change, a newly exempt account behind the
    second factor. Home:
    [../identity/login_gate.md#order-of-a-converge](../identity/login_gate.md#order-of-a-converge).
17. **Only `sssd.service` joins the monitored units** (D9), not the
    sync's timer. Reason: the contribution is per class, and a class may
    turn the sync off; a monitored timer off by design would alert. Home:
    `catalogue/classes.yml`.
18. **Sharing is two options** (D10): bound `ticket_sync_share` (a class
    of the host mounts a `krb5*` share at or under `/home`) and the class
    value `ticket_sync_share_enabled`. Reason: a bound option takes no
    level, and B15 makes sharing a site's choice. Home:
    [../identity/ticket_sync.md#what-the-binding-emits](../identity/ticket_sync.md#what-the-binding-emits).
19. **Timings are integer-second options** (D11); realm durations are
    converted once in the binding (`bindings._seconds`), so SSSD, the
    `20-` drop-in and the gate carry one number for the renewable
    lifetime. Reason: no conversion filter on the role side. Home:
    [../identity/identity_client.md#what-the-binding-emits](../identity/identity_client.md#what-the-binding-emits).
20. **Drift includes a half-failed install** (D12): a present
    `/etc/ipa/default.conf` without exactly the model's host principal is
    unenrolled before the join. Reason: with `--force-join` gone, an
    unenrol is the only local path to a clean join. Home:
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
21. **No loader rule for a person's `login` on a directory site** (D13,
    B13). `login` also drives person password slots, which the people
    theme owns. On a directory site the login gate decides how a person
    logs in. Home:
    [../identity/index.md#how-a-person-logs-in](../identity/index.md#how-a-person-logs-in).
22. **The InfoPipe field is `infopipe_readers` on a service type** (D14,
    B6), declared on no product type yet; the example fixture's site type
    tests the path. Home:
    [../model/catalogue.md#blocks-and-the-active-rule](../model/catalogue.md#blocks-and-the-active-rule).
23. **`realm_member` lives in `people`** (D15). Reason: `secret_slots`
    needs it for the join slot, and `profile_table` imports
    `secret_slots`. Home:
    [../model/inventory.md#realm-members](../model/inventory.md#realm-members).
24. **The join slot is a host-row condition** (`when: {realm_member:
    true}` in `slots.yml`, a new `WHEN_KEYS` entry), not a class `secrets`
    block. Reason: `directory-client` is implied by classes that exist on
    local sites, which must derive no join slot. It is the host's own ref,
    so `host_slots` admits it for that host alone; the directory's read is
    the server theme's consumer relation (decision 47 B). Home:
    [../model/secrets.md#entity-slots](../model/secrets.md#entity-slots).
25. **The enable path's rescue removes the PAM line too**, not
    only `05-`. Reason: an earlier run's gate line must not outlive a
    drop-in that failed its check. Home:
    [../identity/login_gate.md#order-of-a-converge](../identity/login_gate.md#order-of-a-converge).
26. **The session hook keeps the reference's name check** of the
    canonical and delegated ccaches (`tickets.CCACHE_RE`), not an `lstat`
    of the canonical ccache alone. Reason: an `ssh -K` hop
    brings only a delegated ccache, which the hook must not skip. Home:
    [../host/programs.md#the-session-hook](../host/programs.md#the-session-hook).
27. **The example fixture's site row `example.site.dir_client` stays**
   : a site row on a product predicate sorts after the product
    rows of its phase, and the fixture proves it.
28. **The gate reads the ticket cache itself**: the canonical
    ccache through the shared owned-file reader, one open that follows no
    link, a regular file the user owns and no other user may write; no
    `runuser`, no `klist`, no stamp parsing. The reader's group- and
    world-writable refusal holds for the sync too. Reason: `klist` read
    `/tmp/krb5cc_<uid>` whoever owned it, and `/tmp` is world-writable.
    Cost: a cache that fails the check is a password prompt. Home:
    [../host/programs.md#the-login-gate](../host/programs.md#the-login-gate).
29. **The gate's login time is the earlier of `authtime` and, for a
    renewable ticket, `renew_till` less the model's window**.
    Reason: a KDC granting a longer renewable life than the model's must
    never make an old authentication recent. Home:
    [../host/programs.md#the-login-gate](../host/programs.md#the-login-gate).
30. **The effective sshd checks run from loopback and from each of the
    host's own addresses**: bound inputs
    `identity_client_addresses` and `login_gate_addresses` from
    `bindings.own_addresses` (no BMC, none retired, IPv4 then IPv6, each
    once). Reason: a `Match Address` block of another drop-in (a
    bastion's `00-`) can differ by source. Home:
    [../identity/login_gate.md#order-of-a-converge](../identity/login_gate.md#order-of-a-converge),
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
31. **SSSD restarts only on a checked drop-in**: the drop-in is
    written without a notify and checked with `sssctl config-check`; only
    then is the restart queued, and a refused drop-in is removed in a
    `rescue`. Reason: under `force_handlers` a restart queued with the
    write would read a file the check refused. `/etc/sssd/conf.d` is the
    package's, with its mode: never created, and a missing one fails the
    role by name; `/etc/krb5.conf.d` is (0755
    root), since the krb5 drop-ins need it. Home:
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).
32. **Child output is bounded**: `fundament_host.process.run`
    takes `limit=` (bytes kept per stream, the rest read and dropped); the
    sync's children run as the user keep `sync.USER_OUTPUT_LIMIT`. Reason:
    output the user steers must cost root no memory for the whole
    timeout. Home: the `process.run` docstring,
    [../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync).
33. **The session hook pins `systemctl`'s environment** to `PATH` and
    `LC_ALL`. Reason: `pam_exec` hands the hook the session's
    environment. Home:
    [../host/programs.md#the-session-hook](../host/programs.md#the-session-hook).
34. **The gate's limit** (decision 57). The gate assures the user's own
    recent authentication. It is not a defence against a process already
    running as that user, and forging a cache needs exactly such a
    process. Validating the ticket against the host keytab is
    identity-backlog (Open). Home:
    [../identity/login_gate.md#the-gate](../identity/login_gate.md#the-gate).

### Spec against product

What the specifications say and the product does instead (the brief's
"Spec against product"):

- The client does not pin the hosts line: base's `hosts_line` owns
  `/etc/hosts`, and on the hypervisor class it maps the cluster address,
  not loopback (decision 51 D2). The client asserts `hostname -f`.
- No client step executes on the directory server (decision 49); the
  server's authoritative membership (decision 10) replaces it.
- No client reads the admin password: `host_slots` refuses a service slot
  on a host that is no provider (decision 47 B); the `identity` type's
  comment is corrected.
- The ccache guard is a module, not a kit program run by `script:`, which
  the role surface refuses.
- The ticket sync runs on the kit, not on the distribution's interpreter:
  `fundament_host.process.run` reaps and abandons, which meets decision
  2's condition (host-core entry 14).
- The key-only exemption is root, the host's command accounts and the
  active `unattended` accounts (decisions 12, 29), not "local admin and
  automation accounts".
- The directory's type is `identity` with a `directory` field, not a type
  `directory`.
- `people.hbac()` lists every host of an access rule's class, realm member
  or not; the hostgroup holds the class's joined hosts. The server theme
  must filter; the client does not read it.
- A person's `login` defaults to `key`, which on a directory site with the
  gate would mean key only (entry 21).

## Consequences

- A directory site commits `public/realm-ca.pem`, or every realm member and
  every realm CA consumer is refused as a target.
- Every realm member gains `host/<h>/join-password`, minted at phase 0 of
  the first converge that targets it.
- Until the server theme exists the operator arms each new member's entry
  by hand
  ([../identity/index.md#until-the-server-theme-exists](../identity/index.md#until-the-server-theme-exists)).
- On hosts the reference enrolled, its drop-ins (the MFA drop-in, the keys
  drop-in, its SSH client drop-ins) are the site port's to retire; the
  product writes its own under fixed names.
- A local site converges no identity row, derives no join slot and runs no
  `ca_trust`.
- A ticket cache that is not the user's own, or that another user may
  write, costs that user a password prompt at the gate.
- A leftover `/var/lib/fundament/ca-trust.pending` on a host means the
  last `ca_trust` run did not finish its rebuild; the next run does it.
- A leftover `/var/lib/fundament/login-gate.reload-pending` means the last
  `login_gate` run did not reload sshd; the next run does.

## Open

- **Known limits** (decision 56, accepted): the kick hook appended to
  `common-session` makes the file locally modified for `pam-auth-update`,
  so a package's run skips it and a `--force` drops the hook until the
  next converge (the hook is `optional`; no login is lost); a
  `/usr/share/pam-configs` profile is a later theme's call. An enrolled
  host's `/etc/ipa/ca.crt` is not compared with the site's file: a fresh
  join fails loud on a wrong file, an old enrolment does not; the server
  theme or a later check decides.
- **Owed by the server theme**: the armed host entry, membership on the
  pre-created entry, the re-arm after a lost keytab, the CA file written
  after install
  ([../identity/index.md#boundary-with-the-server-theme](../identity/index.md#boundary-with-the-server-theme)).
- **Backlog**: an RHEL path for the client (authselect), entry 2.
- **identity-backlog**: validation of the gate's ticket against the host
  keytab (entry 34).
- **Not verified**: `ansible-playbook` syntax checks and every role task on
  a host (the sandbox refuses the local port the RPC manager binds); the
  join, SSSD, `sshd -T` and PAM on a real host (entry 4); the `.pth` plant
  control under an interpreter with a user site (the test venv has none;
  skipped).
- **`ca_trust` on RedHat**: the role takes the Debian and the RedHat
  family (`update-ca-trust extract`, an anchor directory per family); the
  brief names only Debian. The RedHat path is tested on RedHat facts, not
  on a host ([../identity/ca_trust.md](../identity/ca_trust.md)).
- **Not verified on a host**: the gate's cache read, `sshd
  -T` from the host's addresses, `sssctl config-check` and the store
  rebuild.

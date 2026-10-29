# The identity_client role

`fundament.core.identity_client` joins a realm member to the realm and
puts SSSD, PAM, krb5 and sshd in place around the join. Phase `identity`,
predicate `realm_member`, Debian family only. Every step before the SSSD
plumbing is about the join: a host whose name, principal or join is wrong
stops there, before any change to how it authenticates.

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the packages, the patterns the guard
re-checks (the join slot's among them), the responder sockets, the probe
group, the CA file path, the enrolment configuration path, the keys
command, the probe login, the sshd unit, the ccache drop-in path. The
ccache template and path are constants, not options: the NFS GSS upcall
fixes them.

## What the binding emits

`bind_identity_client`:

| Option | From |
|---|---|
| `identity_client_realm`, `_domain` | `people.realm(site)` |
| `identity_client_servers` | the FQDN of each of `realm().servers`, order kept, each once; a `Refusal` naming a server without an FQDN |
| `identity_client_fqdn` | `query.fqdn(site, host)`; a `Refusal` without one: a realm principal is never guessed |
| `identity_client_join_slot` | the ref `host/<h>/join-password` as plain text, the host's own slot ([../model/secrets.md#entity-slots](../model/secrets.md#entity-slots)); the join block looks it up ([The join](#the-join)) |
| `identity_client_ca` | `people.realm_ca(site)`, one base64 string per certificate; a `Refusal` without the file ([../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file)) |
| `identity_client_renew_lifetime` | `realm().max_renew` in seconds (`bindings._seconds`) |
| `identity_client_canonical_domains` | `servers.search_list` of the FQDN attachment's segment, the base domain last; refused with the FQDN |
| `identity_client_ifp_uids` | `root`, then `people.infopipe_readers(site, host)` |
| `identity_client_mkhomedir` | false when `query.home_mounts(site, host)` holds a share |
| `identity_client_addresses` | `bindings.own_addresses(site, host)`: the host's own addresses (no BMC, none retired), IPv4 then IPv6 of each attachment, each once |

The renewable lifetime is one conversion of one realm attribute, the same
number in SSSD, the `20-` krb5 drop-in and the gate's settings
([login_gate.md#what-the-binding-emits](login_gate.md#what-the-binding-emits));
a test compares the rendered files. The SSSD timings
(`identity_client_cache_timeout`, `_refresh_interval`, `_renew_interval`,
integer seconds) are mechanism defaults a class may set.

## Order of a converge

1. **Guard**: the Debian family, else a failure naming the host's family;
   every bound string against the model's patterns (each own address
   and the join slot ref included); the canonical domains end with the
   domain; `root` first among the InfoPipe readers.
2. Packages.
3. **Name check**, read-only: `hostname -f` equals the FQDN, else "base's
   hosts line or static name is not in effect". The client never writes
   `/etc/hosts` or the name; base's hosts line owns both
   ([../base/base.md#name-and-hosts-line](../base/base.md#name-and-hosts-line)).
4. **State**: the keytab's host principals (`krb5_keytab`) and whether
   `/etc/ipa/default.conf` exists. Enrolled means the configuration exists
   and `host/<fqdn>@<REALM>` is among the host principals. Another host
   principal beside it is reported and left: an uninstall would unenrol a
   working host on the directory, and the rejoin would find its one-time
   password consumed. Any other trace (a configuration without the
   model's principal, a host principal without a configuration) is drift:
   a wrong principal or a half-failed install.
5. **Drift**: `ipa-client-install --uninstall --unattended`.
6. **The CA file** `/etc/fundament/realm-ca.pem` from
   `identity_client_ca`, on every converge (public, root-owned).
7. **Join**, when not enrolled ([The join](#the-join)).
8. **Keytab assertion**: the model's host principal is among the keytab's
   (not in check mode).
9. **Keytab proof**, on an enrolled host, every run, check mode too:
   `krb5_host_ticket` takes a ticket for the host principal from the
   keytab into a memory cache. A key the KDC stopped accepting (the entry
   re-keyed or disabled on the directory, a stale keytab) fails every
   converge with the way out: `ipa host-disable`, re-arm from the slot,
   `ipa-client-install --uninstall --unattended` on the host by hand, then
   converge, which joins. The role never unenrols a host whose principal
   is in its keytab. Two failures of their own name no re-arm: no KDC
   answering (the key was not put to the test), and a clock skew past the
   KDC's limit (`krb5_host.SKEW`; the key was refused for the time, never
   judged: fix the host's time source, then converge).
10. **The session stack**: `pam_mkhomedir` out of `common-session` when
    `/home` is a share; left as the distribution set it otherwise. Then
    the same jump as the account phase (step 12): the file stays
    `pam-auth-update`'s, so the role refuses a stack without the sss
    profile's `pam_sss` line (the message names `pam-auth-update --enable
    sss`), inserts `identity_client_localuser_session` directly before the
    first `pam_sss` line, and checks (not in check mode) that every
    `pam_sss` session line follows it directly. An insert leaves a
    `pam_localuser` line already elsewhere where it is, so the check is
    what refuses one.
11. SSSD's unit drop-in (after the network, restart on failure), daemon
    reload on change, enabled and started.
12. `common-account` written whole: `pam_localuser` first, which jumps a
    local account (root, the automation login, cron's) past `pam_sss`;
    then `pam_sss` with `user_unknown=ignore` for directory users, then
    `pam_unix`. The jump is what keeps local accounts off SSSD:
    a stopped or crash-looping SSSD leaves its socket file behind, and
    `pam_sss` then answers an error, never `user_unknown`, which
    `default=bad` turns into a refusal.
13. `sudoers: files sss` in nsswitch: a local rule decides first. Sudo
    rules come from the directory.
14. A login banner in `profile.d`, silent with a valid ticket.
15. The SSH client drop-in ([below](#the-ssh-client-drop-in)).
16. The SSSD drop-in `/etc/sssd/conf.d/50-fundament.conf`, mode 0600, the
    one writer of the tuning beside the installer's `sssd.conf`; its
    section is `domain/<domain>`, which the join wrote. Written and, on a
    change, checked with `sssctl config-check` in one `block`; a refused
    drop-in is removed in the `rescue` and the role fails, so SSSD keeps
    running on the installer's configuration. `/etc/sssd/conf.d` is the
    package's, with the package's mode: the role never creates it, and a
    missing one fails the role by name (an incomplete sssd install; not
    in check mode).
17. **SSSD restarted inline**, not by a handler: any `services =` line is
    removed from `sssd.conf` (the socket-activated responders refuse to
    start beside one), and SSSD restarts when that line or the checked
    drop-in changed. Then every responder socket a login, a key or a sudo
    rule reaches (`identity_client_sockets`: nss, pam, pam-priv, ssh,
    sudo) is enabled and started. `sssd-pam-priv.socket` is skipped, with
    a note, when its unit is not under `/usr/lib/systemd/system` (newer
    SSSD packages ship none; the pam responder's own socket then serves
    privileged callers); the other four are required. A refusal, a running SSSD that still has
    its services line after an interrupted run, restarts SSSD once and
    tries again. `sssd-ifp.service`, the one responder without a socket,
    enabled. Last a lookup through the nss responder alone, `getent -s sss
    group` of `identity_client_probe_group` (a group every realm has),
    retried while SSSD comes online (not in check mode): an answer proves
    the responder, its socket and the domain.
18. **The ccache contract**: `/etc/krb5.conf.d` created (0755 root), then
    `10-ccache-path` sets `default_ccache_name`
    to the product's FILE path; the KCM drop-in sssd ships is overwritten
    with an inert body (a removed conffile comes back); `20-renew-lifetime`
    the window; the installer's `default_ccache_name` stripped from
    `/etc/krb5.conf`. Then `krb5_ccache_guard` with `10-ccache-path` as
    the one admitted setter (not in check mode).
19. **The keys drop-ins**, after the join, since the keys come from SSSD;
    `/run/sshd` ensured first, each validated with `sshd -t -f`.
    `03-fundament-root-keys.conf` (a file, not a template): `Match User
    root`, `AuthorizedKeysCommand none`, so root's keys come from the file
    `admin_keys` writes and its login never waits on a hung SSSD responder
    past `LoginGraceTime`. Root alone: the model holds a command account's
    key only as a store slot whose delivery to the host (decision 29) is
    not built, so no file exists to point a command account at, and an
    unattended directory account's keys only SSSD serves. Both keep
    SSSD's command. `03-`, because the
    installer's `04-ipa.conf` sets SSSD's command for everyone and sshd
    keeps the first value it reads; it sorts after `admin_keys`'s
    `03-admin-keys.conf`. `50-fundament-keys.conf`: SSSD's command, as
    user `nobody`, for everyone else; `04-` names the same command, so
    which of the two wins does not matter. Then the effective check:
    `sshd -T -C` for root and the probe login, from loopback and from
    each of `identity_client_addresses`, reports `none` for root and
    SSSD's command for the probe, else the
    role fails. Every source, because a `Match Address` block of another
    drop-in (a bastion's `00-`) can differ by source.

Handlers: test the whole sshd configuration, then reload, never restart
([../base/admin_keys.md#order-of-a-converge](../base/admin_keys.md#order-of-a-converge)
states why).

## The join

The entry the host joins must exist and be armed on the directory
([index.md#boundary-with-the-server-theme](index.md#boundary-with-the-server-theme)).
The join task sits behind the pipelining assert (without pipelining,
Ansible writes module arguments to the host's temp directory,
[../base/disk_encryption.md](../base/disk_encryption.md)) and runs
`fundament.core.ipa_join` under `no_log`, with the realm, domain, servers,
FQDN, host name, password and the CA file. The password is looked up from
`identity_client_join_slot` with `fundament.core.secret` in the join task
and nowhere else: argument validation templates every option at role
entry, so a bound lookup would read the slot on every run of a joined host
too.

- one-time-password mode, `--ca-cert-file` the site's file, `--no-ntp`;
  no `--hostname`, `--principal`, `--force-join` or `--mkhomedir`;
- the password reaches the installer on its argv, the only channel it
  offers in this mode: visible in the process list for the install's
  seconds, never on disk except masked in the installer's log;
- refused while `/etc/ipa/default.conf` exists (step 5 unenrols first);
- run once, never retried; success is a ticket for the host principal
  from the new keytab (`kinit -k` into a memory cache), not the
  installer's exit code; no KDC answering that `kinit`, and a clock
  skew, are their own messages, as in step 9;
- a failure names the boundary: the entry is missing or unarmed, its
  password was consumed by an earlier or concurrent join, or it already
  holds a keytab; and the re-arm, by the server theme's hub step or by
  hand, with the slot ref.

The module masks the password in what it returns; the message is shown by
a task after it, outside `no_log`. Joined hosts take their CA trust from
the installer, pinned to the same file `ca_trust` installs elsewhere, so
both paths trust one certificate set.

## The SSH client drop-in

`/etc/ssh/ssh_config.d/50-fundament-identity.conf`, the only client
drop-in the product writes: GSSAPI with delegation and connection sharing
for `Host *.<domain>`, `CanonicalizeHostname always` over the canonical
domains, no fallback to the unqualified name, `localhost` reached by the
FQDN (the keytab's principal). `always`, not `yes`: the installer's
drop-in sets a `ProxyCommand`, under which `yes` skips canonicalisation.
No `ForwardAgent`, no host-key exception
([index.md#how-a-person-logs-in](index.md#how-a-person-logs-in)).

## Modules

Collection modules of `fundament.core`, stdlib, check-mode safe, no link
followed; arguments and returns in each module's `DOCUMENTATION`.

- **`krb5_keytab`**, read-only: parses the keytab's binary format itself
  and returns its principals and host principals, never key material. No
  `klist`, no locale, testable on fixture bytes. A malformed file fails
  with the byte offset.
- **`krb5_host_ticket`**, read-only: step 9 of
  [Order of a converge](#order-of-a-converge); returns `unreachable`.
  The `kinit -k` argv, the texts that mean no KDC answered
  (`krb5_host.UNREACHABLE`) and the clock-skew text (`krb5_host.SKEW`),
  MIT's under `LC_ALL=C`, are
  `module_utils/krb5_host.py`, shared with `ipa_join`.
- **`ipa_join`**: [The join](#the-join). A module because one `--server`
  per server is a variable-length argv, and the role surface admits only
  literal ones ([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface)).
- **`krb5_ccache_guard`**, read-only: MIT krb5 keeps the first value of a
  duplicated key across included files, so which setter wins depends on
  names. The guard reads `krb5.conf`, every `include` and the names krb5
  takes from every `includedir` (a `.dpkg-dist` is no rival) and returns
  `clean`, `rival` (fails, naming the setters), `missing` (fails) or
  `unchecked` (a warning, not a failure, naming an unreadable path or a
  link). A module because the role surface refuses `script`.

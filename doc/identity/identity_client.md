# The identity_client role

`fundament.core.identity_client` joins a realm member to the realm and
puts SSSD, PAM, krb5 and sshd in place around the join. Phase `identity`,
predicate `realm_member`, Debian family only. Every step before the SSSD
plumbing is about the join: a host whose name, principal or join is wrong
stops there, before any change to how it authenticates.

Inputs: `meta/argument_specs.yml`; the bound set: `meta/fundament.yml`.
Constants (`vars/main.yml`): the packages, the patterns the guard
re-checks, the CA file path, the enrolment configuration path, the keys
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
| `identity_client_join_password` | `Lookup("host/<h>/join-password")`, the host's own slot ([../model/secrets.md#entity-slots](../model/secrets.md#entity-slots)) |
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
   included); the canonical domains
   end with the domain; `root` first among the InfoPipe readers.
2. Packages.
3. **Name check**, read-only: `hostname -f` equals the FQDN, else "base's
   hosts line or static name is not in effect". The client never writes
   `/etc/hosts` or the name; base's hosts line owns both
   ([../base/base.md#name-and-hosts-line](../base/base.md#name-and-hosts-line)).
4. **State**: the keytab's host principals (`krb5_keytab`) and whether
   `/etc/ipa/default.conf` exists. Enrolled means the configuration exists
   and the host principals are exactly `host/<fqdn>@<REALM>`. Any other
   trace (a configuration, a host principal) is drift: a wrong principal or
   a half-failed install.
5. **Drift**: `ipa-client-install --uninstall --unattended`.
6. **The CA file** `/etc/fundament/realm-ca.pem` from
   `identity_client_ca`, on every converge (public, root-owned).
7. **Join**, when not enrolled ([The join](#the-join)).
8. **Keytab assertion**: the host principals are exactly the model's
   (not in check mode).
9. `pam_mkhomedir` out of `common-session` when `/home` is a share; left
   as the distribution set it otherwise.
10. SSSD's unit drop-in (after the network, restart on failure), daemon
    reload on change, enabled and started.
11. `common-account` written whole: `pam_sss` first with
    `user_unknown=ignore`, then `pam_unix`, so root and a local runner
    pass the account phase with SSSD down.
12. Any `services =` line removed from `sssd.conf`; `sudoers: files sss`
    in nsswitch; `sssd-sudo.socket` enabled. Sudo rules come from the
    directory.
13. A login banner in `profile.d`, silent with a valid ticket.
14. The SSH client drop-in ([below](#the-ssh-client-drop-in)).
15. The SSSD drop-in `/etc/sssd/conf.d/50-fundament.conf`, mode 0600, the
    one writer of the tuning beside the installer's `sssd.conf`; its
    section is `domain/<domain>`, which the join wrote. Written without a
    notify and, on a change, checked with `sssctl config-check` in one
    `block`; only a checked drop-in then queues the SSSD restart. A
    refused drop-in is removed in the `rescue` and the role fails, so SSSD
    keeps running on the installer's configuration: under
    `force_handlers` a restart queued with the write would read a file the
    check refused. `/etc/sssd/conf.d` is the package's, with the
    package's mode: the role never creates it, and a missing one fails the
    role by name (an incomplete sssd install; not in check mode).
    `sssd-ifp.service` enabled.
16. **The ccache contract**: `/etc/krb5.conf.d` created (0755 root), then
    `10-ccache-path` sets `default_ccache_name`
    to the product's FILE path; the KCM drop-in sssd ships is overwritten
    with an inert body (a removed conffile comes back); `20-renew-lifetime`
    the window; the installer's `default_ccache_name` stripped from
    `/etc/krb5.conf`. Then `krb5_ccache_guard` with `10-ccache-path` as
    the one admitted setter (not in check mode).
17. **The keys drop-in** `50-fundament-keys.conf`
    (`AuthorizedKeysCommand` SSSD's, as user `nobody`), after the join,
    since the keys come from SSSD; `/run/sshd` ensured first, validated
    with `sshd -t -f`. Then the effective check: `sshd -T -C` for root
    and the probe login, from loopback and from each of
    `identity_client_addresses`, reports the keys command, else the role
    fails. Every source, because a `Match Address` block of another
    drop-in (a bastion's `00-`) can differ by source.
    The installer's own `04-ipa.conf` sets the same command; which file
    wins does not matter to the check.

Handlers: test the whole sshd configuration, then reload, never restart
([../base/admin_keys.md#order-of-a-converge](../base/admin_keys.md#order-of-a-converge)
states why); restart SSSD.

## The join

The entry the host joins must exist and be armed on the directory
([index.md#boundary-with-the-server-theme](index.md#boundary-with-the-server-theme)).
The join task sits behind the pipelining assert (without pipelining,
Ansible writes module arguments to the host's temp directory,
[../base/disk_encryption.md](../base/disk_encryption.md)) and runs
`fundament.core.ipa_join` under `no_log`, with the realm, domain, servers,
FQDN, host name, password and the CA file:

- one-time-password mode, `--ca-cert-file` the site's file, `--no-ntp`;
  no `--hostname`, `--principal`, `--force-join` or `--mkhomedir`;
- the password reaches the installer on its argv, the only channel it
  offers in this mode: visible in the process list for the install's
  seconds, never on disk except masked in the installer's log;
- refused while `/etc/ipa/default.conf` exists (step 5 unenrols first);
- run once, never retried; success is a ticket for the host principal
  from the new keytab (`kinit -k` into a memory cache), not the
  installer's exit code;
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

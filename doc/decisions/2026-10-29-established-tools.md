# Established tools

Branch `agent/established-tools`. Layout and format:
`../conventions/index.md`.

## Change

Decisions 60 and 61: own code gives way to an established library or the
host's own tool where one does the job, and stays where none does or
where the library would weigh more than the code. `fundament-secrets`
0.4.0, `fundament-cli` 0.3.0, `fundament-model` 0.9.0, `fundament-host`
0.4.0, `fundament.core` 0.9.0.

## Decisions

1. **Decision 60, the operator's.** No self-written code where a widely
   used tool or package (apt, brew, mainstream PyPI, a standard system
   tool) does the job, for every function and library; tests of the
   replaced code go with it. A missing tool is a refusal naming its
   package, never a fallback to own code. The standard library used as
   intended stays.
2. **Decision 61, the operator's rulings on how decision 60 is met**,
   under one principle: keep the code simple; no code without a consumer;
   no library heavier than the code it replaces. Entries 3 to 20 are
   those rulings. Consequence for the host: the kit stays without a
   third-party dependency (`files/envs/core` keeps an empty lock), so no
   delivery of PyPI packages to hosts is designed, and the house-style
   rule "host-side programs are stdlib plus the host core library" stays
   true. The host-runtime rule no longer lists an HTTP client and server
   or x509 parsing in the core library.

Brief items, each done or kept:

3. **Key generation (item 1), done.** `cryptography` generates, derives
   and serialises WireGuard (X25519), ed25519 and RSA keys, in memory;
   the private OpenSSH file carries no comment, the public line keeps the
   slot's. Fingerprints through `cryptography` and stdlib base64 in the
   spelling `ssh-keygen -l` prints, not through a process. Keys the
   earlier generator wrote stay valid. Revises
   [2026-10-27-secret-store.md#decisions](2026-10-27-secret-store.md#decisions)
   entry 3 (all key material computed in Python). Home:
   [../secret-store/index.md#generators](../secret-store/index.md#generators).
4. **The pair check stays, in memory** (C-4). `cryptography` does not
   compare an ed25519 seed with the public key the OpenSSH file carries in
   its header. `ssh-key` therefore requires, on every path (`init`, `put`,
   `put --replace`, the import), the key derived from the private section
   to equal that embedded key and a signature of the private key to
   verify with it, ed25519 and rsa; a truncated or malformed file is
   refused. The embedded key is read by a dozen stdlib lines, because
   `cryptography` exposes no way to get it. The slot's public half already
   in `public/` is compared by the store, for every pair generator; a
   different one refuses the put naming `put --replace`. Reason: a
   mismatched pair must be refused at import, not found at the first
   signature, and a sign-and-verify through `ssh-keygen` would need a key
   temp file. Home:
   [../secret-store/index.md#the-pair-check](../secret-store/index.md#the-pair-check).
5. **SSH lines (item 2), done.** The runner reads public key lines and
   fingerprints through the store's `cryptography` exports; the seed
   file's lines are rebuilt from the loaded key, so its only text is the
   library's spelling and no key type filter is needed. The carried
   `known_hosts` is searched and edited by alias with `ssh-keygen -F` and
   `-R -f`, the `.old` file deleted. Revises
   [2026-10-28-converge-runner-fixes-2.md#decisions](2026-10-28-converge-runner-fixes-2.md#decisions)
   entry 2 (a seed line with an odd key type dropped). Home:
   [../converge/index.md#host-keys](../converge/index.md#host-keys).
6. **Certificates (item 3), done.** The model reads the realm CA through
   `cryptography.x509`; the whole-file refusal (certificate blocks and
   whitespace only) stays as the model's policy, since the library skips
   other text; a parse error no longer names its block. The host
   library's x509 reader is deleted with its CRL, OCSP and EKU readers
   (no caller), and `fundament-model` no longer depends on
   `fundament-host`. Decision 56 D5 lapses: revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entry 8, and
   [2026-10-26-host-core.md#decisions](2026-10-26-host-core.md#decisions)
   entry 19 lapses with the reader. Home:
   [../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file).
7. **Versions (item 4), done in the cli only.** The ansible-core floor
   compares through `packaging.version`. restic's version compare stays
   the host library's (the operator): `packaging` would be the kit's
   first dependency, for one comparison. Home:
   [../converge/index.md](../converge/index.md) (the pre-flight).
8. **Ticket cache (item 5, H1), kept: `ccache.py` is a recorded
   exception** (C-1). No Linux wheel of the MIT bindings (pykrb5) exists:
   the kit could get them only from a container build on every
   controller or a compiler on every host, and `klist` never prints
   `authtime`, which decides the fresher login. Home:
   [../host/programs.md#the-identity-domain](../host/programs.md#the-identity-domain).
9. **Keytab (item 5, H4), done with `klist`.** `krb5_keytab` keeps its
   owned open (no link, a regular file, size cap) and hands that
   descriptor to `klist -k FILE:/dev/fd/<n>` under `LC_ALL=C`; the format
   parser is gone; `krb5-user` joins the client's packages. Reason: the
   module runs on the system Python, where the bindings do not exist on
   the stable releases. Revises
   [2026-10-29-identity-client.md#decisions](2026-10-29-identity-client.md#decisions)
   entry 13 (D6, the keytab file parsed). Home:
   [../identity/identity_client.md#modules](../identity/identity_client.md#modules).
10. **apt sources (item 6), done** (D-5). One-line files through
    python3-apt's `SourceEntry`, deb822 files through python3-debian's
    round-trip parser, which refuses a repeated field (plain `Deb822`
    keeps the last); neither library covers both formats on every
    supported release. The conversion policy stays the module's. Base
    installs both packages before reading the sources (C-7, accepted); a
    check-mode run that would have to install them reads and renders no
    sources and says so.
    Home: [../base/base.md#reading-the-distributions-sources](../base/base.md#reading-the-distributions-sources).
11. **Metrics (item 7, H3), kept.** The textfile writer and reader stay
    the host library's (the operator): `prometheus_client` would be the
    kit's first dependency, loads TLS and an HTTP server on import, and
    writes with the process umask, so the mode handling would stay ours
    anyway. Home: [../host/index.md#conventions-the-library-fixes](../host/index.md#conventions-the-library-fixes).
12. **PAM (item 8), done** (C-5). The session jump of local accounts and
    the ticket sync's hook are `pam-auth-update` profiles under
    `/usr/share/pam-configs`, enabled with `--package --enable`; the hook
    is removed with `--remove` before its file goes; `pam_mkhomedir` goes
    with `--disable`. The hook an earlier release appended is taken out
    on enable and disable; enable requires the profile's line as the only
    sync hook, disable requires none left. The account phase needs no profile: the stock sss
    profile already puts `pam_localuser` before `pam_sss`. One check after
    `pam-auth-update` requires every session and account `pam_sss` line
    to follow its `pam_localuser` line and no `pam_mkhomedir` where homes
    are shared, and names `pam-auth-update --force` for a locally modified
    stack. Revises
    [2026-10-29-identity-client-fixes.md#decisions](2026-10-29-identity-client-fixes.md#decisions)
    entry 1 (`common-account` written whole, the session jump inserted by
    the role): what decision 58 ruling 1 achieves is unchanged, its
    realisation is the profile order. Closes the known limit of decision
    56 in
    [2026-10-29-identity-client.md#open](2026-10-29-identity-client.md#open)
    (the appended hook made `common-session` locally modified). Homes:
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge),
    [../identity/ticket_sync.md#order-of-a-converge](../identity/ticket_sync.md#order-of-a-converge).
13. **Mount type (item 9), done.** The ticket sync's step asks `findmnt
    -n -o FSTYPE -T` with a deadline; the mountinfo parser is gone. Home:
    [../host/programs.md#the-ticket-sync](../host/programs.md#the-ticket-sync).
14. **Kernel ordering (item 10), done with `linux-version sort`** (D-3),
    not `needrestart`, which base does not guarantee; the `/boot` glob
    stays (trap 21); without the tool the reboot gauge is `-1`. Home:
    [../host/programs.md#the-newest-kernel](../host/programs.md#the-newest-kernel).
15. **Settings schema (item 11, H8), kept** (the operator): `jsonschema`
    and its four dependencies, one compiled, against a short checker.
    Home: [../host/index.md#conventions-the-library-fixes](../host/index.md#conventions-the-library-fixes).
16. **sssd.conf (item 12), done as a whole-file template**, validated with
    `sssctl config-check -c` before it lands; no INI editing module, so no
    `community.general` dependency and no collection delivery into the
    hermetic run (C-3 moot). The tuning drop-in and the regex edit of the
    services line are gone; the earlier drop-in is removed on hosts that
    carry it. `krb5_realm` is always written from the model, since the
    realm may differ from the upper-case domain. Revises
    [2026-10-29-identity-client-fixes.md#decisions](2026-10-29-identity-client-fixes.md#decisions)
    entry 8 (the services line removed, SSSD restarted on it or the
    checked drop-in). Home:
    [../identity/identity_client.md#order-of-a-converge](../identity/identity_client.md#order-of-a-converge).

The brief's Open list, the operator's rulings:

17. **The HTTP client and the capped HTTP server are deleted**: no product
    program calls them (no code without a consumer). The
    process-group reaper (`process`) stays: every child of a host program
    runs through it. Entry 17 of
    [2026-10-26-host-core.md#decisions](2026-10-26-host-core.md#decisions)
    lapses with them.
18. **Kept as own code**: the `/etc/hosts` line editor and the crypttab
    edits, the krb5 include guard, the `/proc/*/environ` scan, the
    Keychain bridge, the git blob snapshot and `ca_anchors.pem()`. Each is
    small, and no tool does the job without a heavier dependency
    (augeas) or at all (no tool names the included file that sets a krb5
    key, or lists other processes' environment; `git archive` applies the
    tree's attributes; `keyring` cannot write a synchronisable item).
    The host library's `zfs`, `restic`, `backup` and `locks` modules stay
    although only the selftest calls them today: the storage and backup
    themes will use them (operator).

Class C, beyond entries 4, 8, 10, 12 and 16:

19. **C-2 moot**: with no kit dependency, hosts reach no package index
    for the core environment.
20. **C-6 done**: the host-runtime rule is narrowed (entry 2); house
    style unchanged.

## Consequences

- Controllers need `cryptography` 45.0.1 or later; it comes with the
  packages. `ssh-keygen` was already a requirement.
- Every host converged by the earlier release needs one
  `pam-auth-update --force` on its first converge with this release: the
  run fails naming it. That converge also removes the old session hook
  and `/etc/sssd/conf.d/50-fundament.conf`.
- Realm members get `krb5-user`.
- Debian-family hosts get `python3-apt` and `python3-debian` from base.
  A host without them that cannot reach its distribution's archive stops
  at that install; install both by hand, then converge.
- `/etc/sssd/sssd.conf` on a realm member is the product's file: a local
  edit is overwritten, and every write is checked by `sssctl` first.
- A locally modified `common-session` or `common-account` fails the
  identity converge; review the change, run `pam-auth-update --force`,
  converge again.
- The reboot gauge reads `-1` on a host with kernels in `/boot` but no
  `linux-base`.
- A dry run of a host without the apt libraries reports its sources
  unread.
- A realm CA file that fails to parse is reported without the block
  number.

## Open

- **Not verified**: `pam-auth-update --enable`, `--disable` and
  `--remove` and the priority placement on a real stack;
  `sssctl config-check -c` on the staged file under Ansible's `validate`;
  `klist -k FILE:/dev/fd/<n>` on MIT krb5; `findmnt -T` on stacked autofs
  and NFS; `linux-version sort` reading stdin; the deb822 round-trip
  parser and `SourceEntry` on the oldest supported release's
  python3-debian and python3-apt (the one-line tests skip on a controller
  without python3-apt); the whole `sssd.conf` against what the installer
  writes on each release; the tab after `session` in the line
  `pam-auth-update` writes, on which the removal of the earlier hook
  relies.

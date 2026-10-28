# Base roles

Branch `agent/base-roles`. Layout and format: `../conventions/index.md`.
Revises
[2026-10-28-converge-runner-fixes-3.md](2026-10-28-converge-runner-fixes-3.md).

## Change

The base profile: six roles of `fundament.core` (`base`, `admin_keys`,
`fail2ban`, `auditd`, `unattended_updates`, `disk_encryption`), the
model's bound options and five bindings that feed them, three predicates,
`query.fqdn`, the automation key's public half read at load, three host
programs, decision 51 (the cluster address, refused bindings, signed
http mirrors), decision 52 (its conditions accepted, the pipelining
guard), and the import of a pair secret writing its public half.
`fundament-model` 0.7.0, `fundament.core` 0.7.0,
`fundament-host` 0.2.0, `fundament-cli` 0.2.4, `fundament-secrets`
0.3.5.

## Decisions

1. **The base profile.** Seven rows in `catalogue/profiles.yml`: `base`
   and `host_kit` in `os`, `admin_keys` in `access`, `unattended_updates`,
   `fail2ban` (`ssh_beyond_segment`), `auditd` (`kernel_audit`) and
   `disk_encryption` (`encrypted_layout`) in `harden`; the `hypervisor`
   class values; the `managed` class's collector and rule ids. Reason: what
   every managed host needs, as roles the runner converges end to end.
   Home: [../base/index.md](../base/index.md).
2. **Bound options.** A role declares in `meta/fundament.yml` `bound:
   [option]` the options its row's binding alone sets; any level setting
   one is a load problem, and the binding returns exactly that set.
   Reason: one writer per option; with plain merging a class value and a
   binding could both set it, and the winner would be merge order. Home:
   [../model/roles.md#bound-options](../model/roles.md#bound-options).
3. **Bindings run.** `bind_<name>(site, host) -> {option: value | Lookup |
   Refusal}`; `profile_table.bound_values` runs the earliest row's
   binding, checks keys, types, the slot scope of each `Lookup` and
   refuses a control character in any string; level `binding` joins
   `LEVELS`; the projection writes a `Lookup` as a recorded lazy lookup
   and `fundament_params` carries `{secret, level}`. A binding reads no
   other bound option. Five ship: `bind_base`, `bind_admin_keys`,
   `bind_fail2ban`, `bind_unattended_updates`, `bind_disk_encryption`.
   No consumer relation is new: the only slot read on a host is its own
   `disk-passphrase`, which a `shared_slots` pointer keeps host-scoped.
   Home: [../model/roles.md#bindings](../model/roles.md#bindings),
   [../model/inventory.md#the-projection](../model/inventory.md#the-projection).
4. **A binding may refuse** (decision 51). `bindings.Refusal(why)` is a
   load finding (`Site.findings` through `inventory.refused_inputs`),
   never a load problem; the projection writes no value, the pre-flight
   refuses the host as a target, and the role refuses the missing or
   empty input. Reason: a host whose input would be wrong is stopped
   without blocking every other reader of the site. Home:
   [../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs).
5. **Predicates** `encrypted_layout`, `kernel_audit` (by kind),
   `ssh_beyond_segment` (by flows to the ssh port from outside the host's
   segments). Reason: a class flag would lie on a container, a segment
   role would ignore the flows. Home:
   [../model/roles.md#predicates](../model/roles.md#predicates).
6. **The FQDN** is the host's label on its first own attachment, in
   segment order, on a zoned segment (`query.fqdn`, `fqdn_attachment`);
   none: the name stays and the hosts line maps the short name. The share
   server, IdP federation and cluster peer formatters mean the name on a
   given segment and share `query.name_on`. Reason: declared order is
   stable; the controller's view would rename hosts when a flow moves.
   Home: [../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment).
7. **The automation key's public half is model data** (D5, decision 51).
   The loader reads `public/site/automation-key.pub` into
   `Site.automation_public`: a link at any component (`public/`,
   `public/site`, the leaf), a non-regular file or anything but one whole
   key line is a load problem; absent is `None`. Without it
   `bind_admin_keys` refuses `admin_keys_automation_key` naming the file,
   and a converge never writes root's key file without the automation
   key. Reason: the same snapshot file the runner checks its agent
   against, so the key a run uses is the key it installs; no role reads
   the site by path. Home:
   [../model/index.md#the-automation-keys-public-half](../model/index.md#the-automation-keys-public-half),
   [../base/admin_keys.md](../base/admin_keys.md).
8. **The cluster address** (D2, decision 51). On a class whose value
   `base_hosts_loopback` is false (the product sets it on `hypervisor`),
   the hosts line maps the FQDN and the short name to
   `base_hosts_address`: the host's attachment on its cluster's link
   segment, from the model, never from facts; outside a cluster, its
   FQDN's attachment. Every `127.0.1.1` line is removed first, since an
   installer's loopback line sorts first and wins the lookup. With
   neither attachment, a refusal; never a fallback to `127.0.1.1`. Reason: a cluster node needs its name on the address its
   cluster uses, and a loopback line breaks the cluster stack's lookup.
   The outside-a-cluster rule is accepted by decision 52; the live check
   on a node is the operator's. Home:
   [../base/base.md#name-and-hosts-line](../base/base.md#name-and-hosts-line).
9. **`disk_encryption` runs last, in `harden`** (D1), with `after:
   host_kit`. Reason: a failed probe stops a host otherwise converged, and
   its one initramfs rebuild follows every earlier kernel or hook change.
   Home: [../base/index.md#order-and-why](../base/index.md#order-and-why).
10. **The kit's paths are bound from `host_kit`'s resolved inputs** (D3),
    and **no role has a meta dependency on the kit** (D8): the consuming
    rows carry `after: host_kit` with their reason. Reason: a second
    default would be a second home; ordering is declared once, and
    `include_role` reruns meta dependencies. This replaces the kit page's
    earlier consumer contract (list the kit in `meta/main.yml`). Home:
    [../host/kit.md#for-a-consumer-role](../host/kit.md#for-a-consumer-role).
11. **The window check is the binding's** (D4): grammar, and on a weekly
    timeline no install start inside a refresh's run (start plus jitter),
    across midnight and the week's end, in `bindings.check_windows`.
    Reason: Python parses the times; Jinja would not; a per-day comparison
    missed a refresh crossing midnight. Home:
    [../base/unattended_updates.md#what-the-binding-emits](../base/unattended_updates.md#what-the-binding-emits).
12. **apt origins in a `#clear` drop-in** (D6),
    `52fundament-unattended-upgrades`; the vendor conffile stays. Reason:
    editing it hides the package's next defaults. Home:
    [../base/unattended_updates.md#order-of-a-converge](../base/unattended_updates.md#order-of-a-converge).
13. **`fundament-disk-unseal`** (D7, decisions 51 and 52). A kit program
    compares each tpm2 slot's unsealed key with its keyslot inside one process; the
    key reaches `cryptsetup` on stdin only and the report and stdout carry
    device, slot and state only. It takes no passphrase: probe and bind
    are the role's tasks, the passphrase on stdin under `no_log`. Reason:
    `clevis luks pass` prints a disk key, which in a task would reach the
    controller. Condition (decision 52): the passphrase tasks run only
    under pipelining, since without it Ansible writes the module
    arguments, stdin included, to the host's temp directory; the runner
    forces it, no site value can switch it off (the plugin refuses both
    pipelining variables per host, no role option may take an `ansible_*`
    name, the role-surface `connection` rule refuses setting one), and the
    bind asserts `ansible_ssh_pipelining` is exactly true for a direct
    caller. The variable is the authority under the runner: a task sees
    no connection object and the runner allows ssh only; the effective
    check would need an action plugin, as `secret_file` has. Decision 52
    accepts this narrowing: the program does not bind, so no role-surface
    exception is needed. A failed slot list is not "no slot": only a LUKS2
    header without a clevis token reads as unbound; any other failure
    writes `{error}` into the report, exits 1, and the role stops naming
    the device before any bind, since a failure read as "no slot" would
    add a keyslot on every converge. Home:
    [../host/programs.md#fundament-disk-unseal](../host/programs.md#fundament-disk-unseal).
14. **Signed http mirrors** (decision 51). `signed: [option]` beside `url`
    admits http for that option (`ParamSpec.signed`, `url_problem(value,
    signed)`); `base_mirror_debian` is signed. With a mirror, base
    converts the distribution's sources into one deb822 file: the main
    archive from the mirror with the components and pockets of the inputs
    `base_apt_components_debian`, `_ubuntu` and `base_apt_pockets_debian`,
    `_ubuntu` (defaults: the distribution's, a class may narrow them), the
    security archive from the distribution by architecture (Ubuntu's ports
    host off x86_64), both `Signed-By` the archive keyring, asserted
    present and followed through a link only inside the keyring
    directory. The product module `fundament.core.apt_sources` parses the
    distribution's sources (deb822 and one-line) in Python, no regular
    expression in a task: only the distribution's entries leave the
    vendor's one-line file, a deb822 file goes only whole and only when
    every URI of every stanza is the distribution's, and a foreign URI in
    it or a suite that is no pocket of the release stops the role naming
    it. `base_apt_sources.<distro>.archives` is the one archive set: every
    archive host stock installers and cloud images write, so stock hosts,
    the installer's country mirror included, convert without a stop. What
    the removed entries carried (pockets, `deb-src`) is kept: entry 22.
    Reason: a node's other repositories and the pockets it relies on must
    survive a mirror.
    Only the distribution's archive keyring is used; a site keyring entity
    is deferred (decision 52, Open). The role-surface rule `apt-insecure`
    refuses the switches that skip apt's signature check (`force-yes` and
    the apt module's `force` included) or turn `Check-Valid-Until` off,
    which would let old signed metadata be replayed from an http mirror,
    in role YAML, templates and `files/`; base's guard admits only a plain
    URL. Reason: apt verifies what it fetches, so https adds nothing
    for a signed archive, and the rule keeps that reason true. Revises
    `2026-10-28-converge-runner-fixes-3.md#decisions` entry 2 (every URL
    option https only) for signed options. Home:
    [../model/roles.md#url-options](../model/roles.md#url-options),
    [../base/base.md#mirror-and-sources](../base/base.md#mirror-and-sources).
15. **Host programs** in `fundament-host` 0.2.0: the domain namespaces
    `updates` (`fundament-updates-collect`, `fundament-restart-pass`) and
    `disks` (`fundament-disk-unseal`). Reason: host logic with traps
    (cache-only reads, `-1` for undetermined, the restart pass outside the
    updater's stop timeout) is tested Python on the kit. Home:
    [../host/programs.md](../host/programs.md).
16. **sshd reloads after `sshd -t`, never restarts** (D11), and **the
    effective key source is checked**: `sshd -T` for root and, with the
    home fallback, a probe login must report `admin_keys_source`, the one
    spelling the drop-in also uses; otherwise the role fails naming the
    drop-ins that set one. Reason: a restart under `force_handlers` with
    a broken configuration stops sshd for good; the drop-in wins only by
    sorting first. Home:
    [../base/admin_keys.md#order-of-a-converge](../base/admin_keys.md#order-of-a-converge).
17. **No `base_udev_rules`** (D10). Reason: an input that does nothing
    until file delivery exists is a unit without a reason; it arrives with
    the delivery.
18. **Versions** (D9): model 0.7.0, core 0.7.0, host 0.2.0, cli 0.2.4.
    The cli's code is unchanged but its wheel carries the core collection;
    its model floor rises to 0.7.0, whose catalogue reads `bound`.
19. **Departures of the build from the design note.**
    `unattended_updates` binds no apply window and no textfile directory
    (no task reads them; the binding still checks the apply grammar, the
    reboot actions bind it); `disk_encryption` binds the kit prefix too
    (its unit's `ExecStart=`); the operator CLI set, purge list, origins,
    kernel meta packages, PCR pin and `makestep` are role vars, not
    inputs; a dnf mirror and a dnf kernel hold fail the host by name (no
    rewrite or hold for dnf in this release); serial consoles are written
    on the Debian family only and reported on RedHat, whose
    `GRUB_CMDLINE_LINUX` carries `root=`; the kernel hold holds the
    installed meta packages matched by pattern (HWE metas included, no
    release literal), since the model's series is not in an HWE meta's
    name; a time zone link is followed only inside `/usr/share/zoneinfo`. Homes: the role pages under
    [../base/index.md](../base/index.md).
20. **C1-C3 as ruled.** C1: roles only; the rebind is the per-host
    `disk_encryption_force`; actions and passphrase and key rotation wait
    for a later actions theme after the model revision that gives a
    rotation its home. C2: no product mechanism for secrets of hosts
    already managed; the operator imports the existing automation key and
    the site-wide disk passphrase with `fundament secret put` before the
    first converge and commits the public file the key's import writes
    (entry 21); that import is the migration path; the gate
    generates only for fresh hosts, since a generated value opens nothing
    on an existing host. C3: the first live run is a plain-layout VM, then
    an encrypted machine with a console at hand, the rescue path for a
    stale binding. Home:
    [../base/index.md#hosts-the-site-already-manages](../base/index.md#hosts-the-site-already-manages),
    [../base/index.md#what-the-operator-still-verifies](../base/index.md#what-the-operator-still-verifies).

21. **An imported pair value writes its public half.**
    `Generator.public_of(value, params)` derives the public part of a
    stored value and the pair generators' `generate` returns it, so
    generated and imported values share one derivation. `Store.put` of a
    slot with a pair generator writes the half as `init` does, through
    the same helper (half first, undone when the put fails); an equal
    half in place stays, a different one stops the put unless
    `--replace` swaps both, through descriptors walked from `/` (a half
    that is no regular file, a FIFO included, is refused without
    blocking), putting
    the old half back on any failure after it was touched unless this
    put's value is verifiably the stored one; a value not of the
    generator's kind (a
    passphrase-protected or mismatched key) is refused, not stored.
    `secret put` prints the file to commit; `bind_admin_keys`' refusal
    names the import, then the commit. `fundament-secrets` 0.3.5, the
    cli's floor follows. Reason: C2's import of the automation key left
    the binding refusing while its message named the put as the fix.
    Home: [../secret-store/index.md#public-halves](../secret-store/index.md#public-halves).

22. **What removed entries carried is sticky.** The pockets (backports
    included) and `deb-src` that the host's enabled distribution entries
    carried join what base renders: the site's pockets, and `Types: deb
    deb-src` where any entry had `deb-src`. Base reads its own sources
    file for them too, so once rendered they stay on every later run. A
    site class value narrows a pocket or drops `deb-src` only after a
    hand edit of base's own file
    (`/etc/apt/sources.list.d/fundament.sources`) removes it. Reason: a
    conversion must never silently take away a pocket or the source
    packages a host fetched; base cannot tell a pocket the host relies on
    from one it no longer needs. Home:
    [../base/base.md#mirror-and-sources](../base/base.md#mirror-and-sources).

## Consequences

- A site's managed hosts converge the base profile; its obligations:
  [../base/index.md#what-a-site-provides](../base/index.md#what-a-site-provides).
- A converge refuses a host whose binding refuses an input: without
  `public/site/automation-key.pub` (run `fundament secret init`, or import
  the key, which writes the file, and commit it), or a host whose class keeps no
  loopback line and that holds no cluster (or FQDN) attachment.
- A site may declare an http apt mirror; base then converts the
  distribution's sources into `/etc/apt/sources.list.d/fundament.sources`
  and removes only the distribution's entries from the vendor's files. A
  mirror keeps the distribution's components and pockets, and any pocket
  or `deb-src` the host used stays (entry 22); narrow components with a
  class value, a used pocket or `deb-src` only after a hand edit of base's
  file. Stock
  Debian and Ubuntu cloud images convert without a stop; a vendor stanza
  inside the distribution's deb822 file, or a suite that is no pocket,
  stops the role naming it.
- A drop-in that wins over `03-admin-keys.conf` stops `admin_keys`,
  naming it.
- Any import into an ssh-key or wireguard slot (host keys, push keys)
  writes its public file; commit it.
- Before the first converge of hosts the site already manages, import the
  automation key and the disk passphrase.
- `disk_encryption_force` rebinds on every converge while set: remove it
  after one run.
- On the RedHat family the site enables EPEL for the jail. The controller's
  reach counts as beyond the segment: most hosts get the jail, and only an
  `admin-sources` group that includes the controller keeps it off the ban
  list.
- A value at any level for a bound option is a load problem; a site role
  holding an `apt-insecure` switch fails `fundament-catalogue-roles`.
- A consumer of the kit orders itself with `after` on its row, not with a
  meta dependency.

## Open

- `base-backlog`: a model entity for a keyring the site holds as a
  checked public file (decision 52); due before the virt theme ports a
  vendor repository over http.
- `model-backlog`: control characters in a site class value of type `str`
  or `list` are not refused by `check_value`; the roles' guards close the
  gap for these roles.
- `model-backlog`: a declared FQDN attachment (`fqdn_at`) for a
  multi-homed host whose first zoned attachment is not its name.
- Network theme: whether the controller's reach source joins the jail's
  ignore list by derivation.
- Enroll theme: the consumer relation for the install passphrase
  (`site/install/passphrase`) on a re-enrolment.
- Actions theme: `disk_encryption_force` as a runner flag.
- Not verified: no play ran against a host (the sandbox refuses the local
  port `ansible-playbook` binds), so the live syntax check of
  `converge.yml` with the six roles joins the skipped tests; the
  pre-flight refusal through a real converge; the rendered deb822
  sources on a real Debian, Ubuntu and Proxmox node; Ubuntu's
  socket-activated ssh reload, fail2ban's nftables action in an
  unprivileged container, RHEL's chrony `confdir` line, dnf5's
  `automatic.conf` path; locales other than `C.UTF-8` are written, not
  generated; ansible-lint not run; the pipelining guard in a real
  converge; `sshd -T` on a host (Ubuntu's socket-activated ssh, a probe
  login that does not exist); the deb822 conversion on real hosts; clevis
  exit codes on LUKS1; a put with a public half through the git-crypt
  provider (tests use the memory provider; the write is the
  provider-independent `_write_public`); `fundament.core.apt_sources` on
  real hosts' sources, and apt reading the rendered file after a
  conversion; apt on a host with the rendered `deb-src` stanzas. The operator's run:
  [../base/index.md#what-the-operator-still-verifies](../base/index.md#what-the-operator-still-verifies).

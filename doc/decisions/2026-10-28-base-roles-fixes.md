# Base roles fixes

Branch `agent/base-roles-fixes`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-28-base-roles.md](2026-10-28-base-roles.md).

## Change

Decision 53: ten rulings on the base roles, the role surface and the
secret store, as built. `fundament.core` 0.7.1, `fundament-model` 0.7.1,
`fundament-host` 0.2.1, `fundament-secrets` 0.3.6, `fundament-cli` 0.2.5
(floors model >= 0.7.1, secrets >= 0.3.6; model needs secrets >= 0.3.6).

## Decisions

1. **No variables file in a role** (ruling 1). The role-surface rule
   `vars-file` refuses `include_vars` in every spelling (`action:`
   included) and `vars_files`. Reason: a variables file outranks the
   inventory and the role's own vars and set `ansible_*` names the
   connection rule never saw; a role's variables are its `vars/` and
   `defaults/`. The same rule refuses `vars_from` (on `import_role`,
   `include_role` and a play's `roles:` entry), `vars_prompt`, and a
   role include whose `public` is not false in any spelling (`args:`,
   `action:`), in roles and collection playbooks; `converge.yml` sets
   none. Beside it the rule `args` closes the class: module or action
   arguments given as a template string, a task's `args:` or `vars:` that
   is not a mapping, a templated key in module arguments, `args:` or
   `vars:`, a templated top-level key in defaults, vars or meta, and
   `module_defaults` anywhere. Reason: Ansible resolves each into names
   and values (`ansible_*` included) that no other rule sees;
   `module_defaults` feeds any module's arguments, and no product role
   needs it. A task's keys are its keywords
   (`rolesurface.KEYWORDS`, ansible-core 2.21's task, block, play and
   include-role attributes); every other key is its module. Home:
   [../model/roles.md#the-role-surface](../model/roles.md#the-role-surface).
2. **`apt-insecure` reads apt's vocabulary, module calls and apt text by
   destination** (ruling 2). Text: apt's own boolean reading (both
   spellings of on and off, numbers as apt parses them) for `trusted`,
   `Check-Valid-Until` and `Check-Date`; `Dir::Etc::Trusted*`,
   `APT::Key::gpgvcommand`, `Min-ValidTime`; dpkg force flags other than
   the `conf*` ones in `apt.conf`, an argv and a `dpkg.cfg.d` line. Calls:
   the `apt` and `package` modules' `force`, `deb:` from a URL or
   templated, `dpkg_options` force flags; `deb822_repository` `trusted`,
   `check_valid_until` off or templated, and, beyond the ruling,
   `signed_by` from a URL or templated, since a key fetched at run time is
   trusted on its transport; `apt_key` from a URL. Free-form `k=v`
   arguments to an apt module are refused outright: Ansible's quoting and
   spacing are not the scan's. Apt text may template plain values only,
   and text is apt's unless proven otherwise: a template, or a writer's
   text (`template`, `copy`, `lineinfile`, `blockinfile`, `replace`,
   `ini_file`, every spelling), is apt text unless every write has a
   literal normalised destination outside `/etc/apt` and `/etc/dpkg`;
   `.sources` and `.list` templates and text that reads as apt
   configuration are apt text regardless. Proof of a safe destination,
   not detection of an apt one: a computed destination can name either,
   and a role variable a destination names can be overridden by task
   `vars:` or `set_fact`, so no role variable is resolved. `admin_keys`
   writes root's key file to a literal path for this reason, tied to
   `admin_keys_dir` by a test. Reason: the http mirror is admitted only
   because apt verifies what it fetches; matching named spellings left
   every unnamed one, so the rule refuses the class: any apt text built
   by templating. Revises
   `2026-10-28-base-roles.md#decisions` entry 14 (the rule's scope). Home:
   [../model/roles.md#apt-insecure](../model/roles.md#apt-insecure).
3. **One hosts line, through `fundament.core.hosts_line`** (ruling 3).
   The module takes the host's names off every line of another address
   (`127.0.0.1`, `::1`, `127.0.1.1`, an installer's or a stale address
   line), drops a line left without names, and makes the address's first
   line the model line, keeping the other names it carried (a vendor's
   alias) after the model's; it reports each line it took a host name off.
   Keeping was chosen over dropping and reporting: an alias another
   package resolves is not base's to remove. Beyond the ruling's hypervisor case, the loopback
   class uses it too (`base_loopback_address`), so a stale line cannot win
   there either. Reason: the resolver takes the first line naming the
   host, and the earlier tasks left any line but `127.0.1.1` ahead of the
   model's. Revises `2026-10-28-base-roles.md#decisions` entry 8 (only
   `127.0.1.1` lines were removed). Home:
   [../base/base.md#name-and-hosts-line](../base/base.md#name-and-hosts-line).
4. **Generic kernel hold** (ruling 4). `unattended_updates_kernel_image`
   matches every `linux-image-<flavour>` without an ABI version; its
   `linux-<flavour>` and `linux-headers-<flavour>` go with it, and
   `unattended_updates_kernel_extra` adds the hypervisor's meta. Both
   replace `unattended_updates_kernel_meta`. With a series set and nothing
   installed to hold, the role fails; the report names what is held.
   Reason: per-distribution patterns missed realtime, cloud, virtual,
   lowlatency, provider and edge kernels and still reported "held".
   Revises `2026-10-28-base-roles.md#decisions` entry 19 (the kernel hold
   by per-distribution pattern). Home:
   [../base/unattended_updates.md#the-kernel-hold](../base/unattended_updates.md#the-kernel-hold).
5. **A restart floor** (ruling 5). `unattended_updates_exclude_floor` in
   the role's vars and `restart.EXCLUDE_FLOOR` in the program hold the
   same units; `unattended_updates_exclude` defaults to `[]` and only
   adds. Reason: a site list replaced the default and could drop dbus or
   systemd's units, whose restart takes the host with it; the program
   holds the floor for a settings file without it. Homes:
   [../base/unattended_updates.md#what-the-binding-emits](../base/unattended_updates.md#what-the-binding-emits),
   [../host/programs.md#fundament-restart-pass](../host/programs.md#fundament-restart-pass).
6. **A removed mirror is undone** (ruling 6). The fact `base_apt_render`
   is true on the Debian family with a mirror, or with none and base's own
   sources file present; then base renders the distribution's main archive
   (`base_apt_sources.<distro>.main`, per architecture) into that file.
   Reason: skipping the file left every host on a decommissioned mirror
   with the distribution's entries already gone. Revises
   `2026-10-28-base-roles.md#decisions` entry 14 (sources only with a
   mirror). Home:
   [../base/base.md#mirror-and-sources](../base/base.md#mirror-and-sources).
7. **`apt_sources` refusals** (ruling 7). A field repeated in one deb822
   stanza fails the module; `deb-src` suites are judged and, beyond the
   ruling, carry their pockets into the rendered file; a stanza without
   `URIs` counts as foreign. Reason: apt reads one of two repeated fields
   and an entry is lost either way; a suite only a `deb-src` entry carried
   was lost in the conversion; a stanza without URIs is nothing base can
   name as the distribution's. Home:
   [../base/base.md#reading-the-distributions-sources](../base/base.md#reading-the-distributions-sources).
8. **A pinned slot** (ruling 8). The slot attribute `pinned` (boolean,
   shared by a pointer like every slot field) makes `put --replace` raise
   `SlotPinned` before the prompt (exit 2), naming the rotation procedure
   as commands that run, and that `rm` then `put` or `init` without its
   first step is the same lockout; the catalogue pins
   `site/automation-key`. An attribute, not a
   hard-coded ref, so the store knows no slot by name. Reason: every host
   trusts the stored public half, and a swap in one step leaves a key no
   host accepts and no login to deliver it with. Homes:
   [../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates),
   [../base/admin_keys.md#rotating-the-automation-key](../base/admin_keys.md#rotating-the-automation-key).
9. **Integer options** (ruling 9). Guarded by `(x | string) is
   match('^[0-9]+\Z')` and rendered through `int`: the fail2ban times and
   retries, the auditd sizes, `base_grub_timeout`, the updates timeouts,
   and, beyond the ruling, `host_kit_keep_builds`. Reason: `| int > 0`
   admitted `6_00`, a trailing newline and non-ASCII digits, which then
   rendered raw. Home:
   [../model/roles.md#integer-options](../model/roles.md#integer-options).
10. **No loopback hosts-line address** (ruling 10). The base guard admits
    a dotted quad outside `127/8` and `0/8`, or IPv6 other than `::` and
    `::1`; the module refuses loopback, unspecified and IPv4-mapped
    loopback by `ipaddress`. Reason: neither is the address a cluster
    reaches the host on; the model refuses them already, the guard serves
    a direct caller. Home:
    [../base/base.md#name-and-hosts-line](../base/base.md#name-and-hosts-line).

11. **No folded conditional.** A static test
    (`tests/core/test_base_roles.py`) walks every task file of every
    product role and playbook and refuses a `when`, `that`,
    `failed_when`, `changed_when` or `until` scalar holding a line break
    before `- ` or an `identifier - identifier` subtraction. Reason: YAML
    folds a list item written under a scalar into it; in base's keyring
    check the fold skipped the link's target, so every keyring that is a
    link was refused. The check is a test over the product's files, not a
    role-surface rule: site roles are not scanned for it.

## Consequences

- A site role with `include_vars`, `vars_files`, `vars_from`,
  `vars_prompt`, a public role include, `module_defaults`, templated
  module arguments or keys, a string `args:` or `vars:`, free-form
  arguments to an apt module, computed apt text or one of the apt
  switches and calls above fails `fundament-catalogue-roles`.
- A site role writing a template to a computed path keeps that template
  to plain values, or writes it to a literal path.
- A host whose class holds a kernel series and has no kernel meta package
  installed fails `unattended_updates`.
- A site that removes its apt mirror gets the distribution's archive back
  in base's file on the next converge.
- A class list of restart excludes adds to the floor; a list that repeats
  the floor still works.
- Hosts files lose the host's names on every line but the model's; other
  aliases on the address's own line stay.
- `fundament secret put --replace site/automation-key` is refused;
  rotation by hand, by the procedure the message names
  ([../base/admin_keys.md#rotating-the-automation-key](../base/admin_keys.md#rotating-the-automation-key)).

## Open

- `base-backlog`: the apt text rule judges direct writes only. A file
  placed into `/etc/apt` or `/etc/dpkg` in a second step (a link, `copy`
  `remote_src`, `mv`, `get_url`, `unarchive`), an `#include` in an
  `apt.conf` part, `Dir::` keys redirecting apt's directories and
  `APT_CONFIG` in a task's environment are not seen. Only release content
  can do this; the standing role-surface review item is the control.
  Home: [../model/roles.md#apt-insecure](../model/roles.md#apt-insecure).
- Accepted: `admin_keys` writes root's key file to a
  literal path, tied to `admin_keys_dir` by a test, not derived from it
  (entry 2).
- `base-backlog`: automation key rotation with an overlap slot (a
  previous key written into root's file during an overlap converge), as
  person keys have; until then the hand procedure.
- Beyond the role surface: a downloaded local `.deb`; an inline
  `signed_by` key. The control stays the standing review item
  ([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface)).
- Not verified: no play ran the roles (the sandbox refuses the port
  `ansible-playbook` binds); `hosts_line` ran as a child process only;
  ansible-lint not run; no host; the rotation procedure on a host; apt's
  boolean reading not checked against apt itself.

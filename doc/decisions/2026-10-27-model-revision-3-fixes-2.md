# Model revision 3 fixes, closing round

Branch `agent/model-rev3-fixes-2`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-model-revision-3.md](2026-10-27-model-revision-3.md) and
[2026-10-27-model-revision-3-fixes.md](2026-10-27-model-revision-3-fixes.md),
neither rewritten; each entry below names the entry it revises.

## Change

`fundament-model` 0.4.2: the second review of revision 3. The diag
agent's reach is a site value and `connection` ignores caller flows; a
mail receiver's optional SMTP AUTH record; the directory's id range
floored; the subset rule over rendered destinations and ICMP types; a
duplicate only with the derived flow's effect; the site layout closed;
diag identities bound; `sshd` a reserved group; the memory budget with
guest defaults and a reserve; `shared_slots` looks up the catalogue
first. Mechanism: [../model/index.md](../model/index.md); schema:
`model/README.md`.

## Decisions

1. **The diag agent's reach is a site value.** A catalogue command
   account's `from:` is `site` or `{type: <t>}`; the group form goes, and
   with it `people.no_callers`. `policy.yml` `command_callers` maps an
   account to a group or `{segment}` inside `admin-sources` (the
   controller's check, shared); a key naming no `from: site` account of an
   active entry is refused; `site` joins `any` as a reserved source group
   name. Until the site names callers the account is inactive: no host
   carries it, no caller flow, key slot or account entity derives. The
   name checks read the accounts as declared, so a product account's name
   stays taken whether or not the site activates it. `diag-agent` is
   `from: site`. Revises
   [2026-10-27-model-revision-3-fixes.md#9](2026-10-27-model-revision-3-fixes.md)
   (`diag-agent` called from `admin-sources`, the empty-group rule) and
   the reason of #12 (the caller flows no longer collide by default), and
   [2026-10-27-model-revision-3.md#24](2026-10-27-model-revision-3.md)
   ("the callers' flow derives": only once the callers are known). This
   replaces the shape the orchestrating session accepted on 2026-10-27.
   Reason: that product flow opened ssh from the admin sources to every
   managed host on every segment, and the firewall cannot scope it to the
   forced command, so it was tcp/22 to all of sshd with no site knob to
   narrow it; and `connection` answered ssh from it alone, so a refusal
   for the controller could never fire. Home:
   [../model/people.md#command-accounts](../model/people.md#command-accounts),
   [../model/policy.md#command-callers](../model/policy.md#command-callers).
2. **`connection` never counts a command account's caller flow** as the
   controller's ssh path: it judges by declared flows and derived flows
   whose origin is not `derived.COMMAND_ORIGIN`; `flows_to`,
   `flows_between_segments` and `servers.verdict` take an optional flow
   subset. Removing every declared admin flow leaves `connection`
   refused. For the same reason the duplicate check never compares a
   declared flow against a caller flow, so a declared ssh flow equal to
   one loads; coverage in rendering is unchanged. Revises
   [2026-10-27-model-revision-3-fixes.md#14](2026-10-27-model-revision-3-fixes.md).
   Reason: a forced command is no session; a declared admin flow refused
   as the caller flow's duplicate, and dropped as told, would leave
   `connection` refused. Home:
   [../model/virt.md#connection](../model/virt.md#connection),
   [../model/policy.md#duplicates-and-coverage](../model/policy.md#duplicates-and-coverage).
3. **A mail receiver declares an optional SMTP AUTH record**,
   `site/alerting/<receiver>/smtp` (kind `record`, gate `stop`,
   `required: false`), fields user and password named in the row's
   comment as for the wireless and BMC records; absent, the receiver
   sends without AUTH. Structure, no value. Revises the `receiver` row
   (`mail`: none) of
   [2026-10-27-model-revision-3-fixes.md#6](2026-10-27-model-revision-3-fixes.md)
   and closes its Open item on the relay credential. Reason: a site whose
   relay needs SMTP AUTH had nowhere to keep the credential. Home:
   [../model/secrets.md#entity-slots](../model/secrets.md#entity-slots).
4. **A directory's `id_range.first` is floored at `entities.FIRST_ID`**,
   one floor for both backends. Revises
   [2026-10-27-model-revision-3-fixes.md#19](2026-10-27-model-revision-3-fixes.md).
   Reason: a range starting below it admitted a pinned gid on a
   distribution's system group, the collision #19 closed. Home:
   [../model/people.md#persons](../model/people.md#persons).
5. **The subset rule compares the rendered rules, ICMP types included.**
   The destination expansion the rule layer renders moves to
   `fundament_model.destinations`, read by the renderer and the subset
   rule alike; an atom is (source prefix, destination kind and prefix,
   protocol, ports, ICMP types) per family, compared by containment. A
   derived flow is covered only when each of its per-family atoms lies
   inside the declared flow's. Revises the atoms of
   [2026-10-27-model-revision-3-fixes.md#12](2026-10-27-model-revision-3-fixes.md).
   Reason: a segment, interface or internet target was an opaque string
   that never held a provider address, so the common segment-targeted
   admin flow covered nothing and #12's stated reason did not hold; and an
   atom without ICMP types let a flow narrowed to some types cover an
   all-types flow and narrow it silently. Home:
   [../model/policy.md#duplicates-and-coverage](../model/policy.md#duplicates-and-coverage).
6. **A declared allow is a duplicate only with the derived flow's
   effect**: order class `normal` (`derived.DERIVED_ORDER`) and no `log`.
   A narrower allow with `log: true` or in `early` or `late` loads and
   renders beside the derived flow; an explicit `order: normal` is the
   derived effect and stays refused. An `early` deny against `egress:
   allow` loads by design: a site carves exceptions, and order decides.
   Revises the duplicate rule of
   [2026-10-27-model-revision-3-fixes.md#12](2026-10-27-model-revision-3-fixes.md)
   and the duplicate half of #17. Reason: a site could not log one host's
   egress or one segment's DNS without turning the derived flow off.
   Home:
   [../model/policy.md#duplicates-and-coverage](../model/policy.md#duplicates-and-coverage),
   [../model/policy.md#egress](../model/policy.md#egress).
7. **The site layout is closed**: `loader.LAYOUT` names every directory
   the loader reads with its files and subdirectories; in each, a YAML
   suffix other than `.yml` in any case, a `.yml` a fixed directory does
   not name and a directory the layout does not name, nested ones
   included, are refused by name. Dot files are skipped; a file without a
   YAML suffix is left alone. The top level names the secret store's
   `public/` (`fundament_secrets.store.PUBLIC_DIR`, imported, one home),
   which the loader never reads: it is the one directory the product
   writes into a site directory, and refusing it stopped a site from
   loading after its first `init`. Revises
   [2026-10-27-model-revision-3-fixes.md#18](2026-10-27-model-revision-3-fixes.md)
   and extends
   [2026-10-27-model-revision-3.md#5](2026-10-27-model-revision-3.md).
   Reason: the guard covered `*.yaml` in three directories; a
   `catalogue/classes.yaml`, a nested host file or an upper-case suffix
   loaded silently ignored. Home:
   [../model/index.md#loading](../model/index.md#loading).
8. **A diag identity names a person of the site or `diag-agent`**
   (`entities.DIAG_AGENT`, the account the dispatcher's agent runs as)
   while that account is active, its callers named in `policy.yml`
   `command_callers`; an inactive `diag-agent` names nothing and is
   refused, the message pointing there; anything else is refused. The noun vocabulary `check_ops` uses is every
   catalogue `observability` block's verbs, active or not, plus
   `entities.DIAG_CORE_NOUNS`; `diag_nouns(site)` is the active blocks'
   verbs only, and the pages now say so. Narrows
   [2026-10-27-model-revision-3-fixes.md#8](2026-10-27-model-revision-3-fixes.md)
   and the diag identity half of #1. Reason: a slug check let `root`,
   `sshd`, a group or nobody at all through. Home:
   [../model/operations.md#observability](../model/operations.md#observability).
9. **`sshd` joins the reserved groups**; the product owns its reserved
   logins and groups, with no override: a site renames. Extends
   [2026-10-27-model-revision-3-fixes.md#15](2026-10-27-model-revision-3-fixes.md).
   Reason: RHEL-family hosts carry a group `sshd` for the privilege
   separation user, the same collision the reserved login closes. Home:
   [../model/people.md#logins](../model/people.md#logins).
10. **The memory budget counts guest defaults and keeps a reserve.** A
    guest without `memory` counts its kind's `guests.GUEST_MEMORY_DEFAULT`,
    the hypervisor's config default (Proxmox `pct.conf` and `qm.conf`
    `memory`), in `memory_budget` only; `guest()` keeps `memory` unset. A
    hardware profile declaring `memory` declares `memory_reserve`, below
    it (0 loads; `null` counts as absent and is refused; refused without
    `memory`); `MemoryBudget` gains `reserve`, `free` is total less
    reserve less guests, and the loader refuses a node below 0. A
    placement on a non-guest kind counts nothing rather than raising, the
    host check refusing it. Revises
    [2026-10-27-model-revision-3-fixes.md#16](2026-10-27-model-revision-3-fixes.md).
    Reason: an unsized guest counted 0 while the hypervisor gives it
    memory, and a sum equal to the total loaded with nothing left for the
    host's OS and the ARC. Home:
    [../model/virt.md#queries](../model/virt.md#queries),
    [../model/hosts.md#hardware-profiles-and-bios-policy](../model/hosts.md#hardware-profiles-and-bios-policy).
11. **`shared_slots` looks up the catalogue first**; the `slots.yml` row
    refusal applies only to a key no catalogue type or class declares.
    Revises the order of
    [2026-10-27-model-revision-3-fixes.md#2](2026-10-27-model-revision-3-fixes.md).
    Reason: a site catalogue slot keyed like an entity row (a host
    `keytab`) could not be shared, and the message named the wrong row.
    Home: [../model/secrets.md#pointers](../model/secrets.md#pointers).

## Consequences

- A site that wants the diag agent names its callers in `policy.yml`
  `command_callers`, inside `admin-sources`; without it no host carries
  `diag-agent` and no ssh opens for it. A site catalogue command account
  with a group `from:` moves to `from: site` plus a `command_callers`
  entry. No source group may be named `site`.
- A host reached by `connection` only through a caller flow needs a
  declared admin flow from the controller.
- A site whose relay needs SMTP AUTH stores user and password under
  `site/alerting/<receiver>/smtp`; the observability role consumes it once
  built.
- A directory site whose `id_range` starts below `entities.FIRST_ID` moves
  it up.
- A declared allow to a segment now covers the derived client flows to
  providers inside it in rendering; the rules admit the same. Site
  tooling that names rendered terms sees those terms gone.
- A site may log a host's egress or a segment's DNS with a narrower
  declared allow that sets `log: true` or another order class.
- Move or rename every stray YAML file or directory under the site
  directory, the catalogue included: the site fails to load until then.
- A diag identity that is not a person or `diag-agent`, and a group
  `sshd`, are renamed; a site naming `diag-agent` as an identity names
  its callers in `command_callers` too.
- A declared ssh flow equal to a command account's caller flow loads.
- Every hardware profile that declares `memory` adds `memory_reserve` as
  a number; a
  node whose `onboot` guests no longer fit after the reserve and the
  guest defaults fails to load.

## Open

- Not verified: `aclgen` on the regenerated policies; the guest memory
  defaults against a running hypervisor; the layout check on a
  case-sensitive file system (the tests ran on a case-insensitive one);
  a real store `init` followed by a load (the test writes the public half
  by hand);
  no consumer reads the SMTP AUTH slot yet; no dispatcher exists to run
  as `diag-agent`.
- The fix brief names the site value `diag_sources` as an example; the
  diff and the design note call it `command_callers` and make it serve
  every `from: site` account, not the diag agent only. The record follows
  the diff.
- Handoff against diff: no disagreement found.

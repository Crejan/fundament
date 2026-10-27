# Model revision 3 fixes

Branch `agent/model-rev3-fixes`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-model-revision-3.md](2026-10-27-model-revision-3.md), which is
not rewritten; each entry below names the entry it revises.

## Change

`fundament-model` 0.4.1: the revision 3 review fixes. One login grammar;
pointers checked like derived slots; account auth, name clashes, `.yaml`
files, forward ports, memory budget and the directory's id range checked
at load; derived client flows named per provider, the DHCP broadcast
rules, egress derived, duplicates judged by effective rules; `site.yml controller` and `connection` from it; the
product's credential slots and command accounts. Mechanism:
[../model/index.md](../model/index.md); schema: `model/README.md`.

## What three revision 3 entries revise

The revision 3 record does not say what these replace:

- [2026-10-27-model-revision-3.md#27](2026-10-27-model-revision-3.md):
  scrape targets carry `classes`, revising the revision 3 design note's
  single `class` label (R3.10).
- [2026-10-27-model-revision-3.md#38](2026-10-27-model-revision-3.md):
  mount rows in containers only narrows entry 10, the one mount row for
  dataset mounts and share binds (collision storage 5 / virt 4), to
  containers.
- [2026-10-27-model-revision-3.md#39](2026-10-27-model-revision-3.md):
  its rule that a `zfspool` storage lives on its pool's host only is
  lifted in revision 4; the backing check itself stays.

## Decisions

1. **One login grammar: the slug a ref segment is**, for persons, identity
   accounts, command accounts and diag identities; any other login is a
   model problem naming the entity, and `derive` turns a `RefError` into a
   problem line. A login is also not all digits and at most 32 characters
   (`load_identity.MAX_LOGIN`, the shadow-utils limit); a leading digit
   stays allowed, since shadow-utils accepts it and a stricter default name
   pattern is a distribution's setting. Reason: a login names its entity's
   refs; a separate Unix login pattern admitted `_` and a trailing hyphen,
   which loaded and then broke every query and `fundament secret` with a
   traceback, and an all-digit or overlong login loaded and would fail at
   converge. Home:
   [../model/people.md#logins](../model/people.md#logins).
2. **`shared_slots` shares catalogue slots only**; a key naming a
   `slots.yml` entity row is refused naming the row. An owner the model
   creates is a `site/` ref only; one in an entity namespace must be a slot
   the site derives. Revises
   [2026-10-27-model-revision-3.md#33](2026-10-27-model-revision-3.md).
   Reason: one line gave every local person one password and every command
   account one key, and a created owner under a person made a fleet value
   that person's, removed with the person. Home:
   [../model/secrets.md#pointers](../model/secrets.md#pointers).
3. **A pointer's owner is checked like a derived slot**, on both pointer
   paths: not the pointer, no pointer itself, on an entity the view knows
   (or `site`), derived or the `shared_slots` owner, and equal to the
   pointer's slot but for the key (`secret_slots.SLOT_FIELDS`). This
   applies [2026-10-27-model-revision-3.md#31](2026-10-27-model-revision-3.md)
   ("a ref two entries derive differently is refused") to owners and
   replaces #33's kind-only check. Reason: an entity pointer had no check;
   a passphrase could point at a key blob, at nothing or at itself and drop
   out of the view. Home:
   [../model/secrets.md#pointers](../model/secrets.md#pointers).
4. **No derived ref lies above another on whole segments**, owners
   included; refused at load. Reason: the store's write-time collision
   check made such a view impossible to initialise. Home:
   [../model/secrets.md#derived-refs](../model/secrets.md#derived-refs).
5. **Only a secret-backed auth (`password`, `keytab`) needs its kind's
   `slots.yml` row; a keytab needs a directory.** A service or shared
   account with `pubkey` or no auth loads on both backends and derives no
   slot; a bind account must name `auth: password`. Reason: an account
   whose credential no slot derives loaded, and the store refused every
   write of it; requiring a row for every auth refused pubkey-only service
   accounts, and every service account on a site without a directory;
   nothing on a local site can mint a keytab; a bind account exists to
   authenticate by password. Home:
   [../model/people.md#accounts](../model/people.md#accounts).
6. **The product declares exactly the credentials the area specifications
   name**, nothing they do not. Reason: a product mechanism whose secret
   has no slot cannot be stored until a site invents one. Each row cites
   its specification in the catalogue:

   | Entry | Slots | Specification |
   |---|---|---|
   | type `identity` | `admin-password`, `directory-manager-password` (service) | `identity/directory-server.md` 2 |
   | type `dashboards` | `admin-password` (service) | `observability/dashboards.md` 2 |
   | type `pxe` | `install/passphrase`, `install/root-hash` (site) | `enroll/pxe-and-autoinstall.md` 2, `enroll/media.md` 2 |
   | class `managed` | `automation-key` (site) | `base/baseline.md` 2 |
   | class `firewall` | `api-key`, `api-secret`, `root-password-hash`, `config-push-key`, `firmware-subscription` (optional) | `network/firewall.md` 2 |
   | `slots.yml` `provider.offsite-backup` | `probe-key` | `storage/backup.md` 2 |
   | `slots.yml` `receiver` | `chat`: `bot`; `issues`: `token`; `mail`: none | `observability/alerts.md` 2 |
   | `slots.yml` `wireless` | `wifi-<interface>` (host) | `network/renderers/interfaces.md` 2 |
   | `slots.yml` `bmc` | `bmc-login` (host), `bmc/admin-password`, `bmc/factory` (optional, site) | `enroll/bmc.md` 2, `enroll/intake.md` 2 |

   A `slots.yml` entity may derive in more than one namespace. Home:
   [../model/secrets.md#product-credentials](../model/secrets.md#product-credentials),
   [../model/secrets.md#entity-slots](../model/secrets.md#entity-slots).
7. **A rotation's replica pool points at its source pool's file key**, a
   derived pointer, no new slot; source and replica state `key: file`, and
   an entry's roots name one source pool. Reason: the replica receives the
   source's encrypted datasets (storage question 13). Home:
   [../model/storage.md#backups](../model/storage.md#backups).
8. **Diag identities are validated: `<login> -> {nouns}`**, the nouns from
   every catalogue entry's `verbs` plus the core nouns `sys`, `net`, `fs`
   (`observability/diag.md` 2). Reason: the identities were stored raw, so
   any noun and any key loaded. Home:
   [../model/operations.md#observability](../model/operations.md#observability).
9. **Two command accounts, one shape.** `diag-agent` on class `managed`
   (the diag dispatcher's agent entrance, `observability/diag.md` 3,
   called from `admin-sources`; its key is the diag agent key) and
   `log-pull` on type `log-source` (the sink's pull over rrsync read-only,
   `observability/logs.md` 3.4, called from the `syslog` providers), each
   with a key expiry of a year, a product default no specification names.
   A `command` is a kit program's name, resolved against the kit prefix at
   converge, or a distribution binary's absolute path. A class's account
   lands only on the class's hosts that provide an `ssh` endpoint; a type's
   is still refused on a provider without one. An account `from:
   admin-sources` on a site where that group is absent or empty has no
   callers and no caller flow; an account no host carries derives no slot
   and no entity.
   Revises [2026-10-27-model-revision-3.md#24](2026-10-27-model-revision-3.md)
   ("the account's host must provide a service with an `ssh` endpoint").
   Reason: the kit prefix is a role input, so no product path belongs in
   the catalogue; a class spans hosts the site never meant to run sshd on,
   and `admin-sources` is site data, so neither may be made a site
   requirement by a product account. Home:
   [../model/people.md#command-accounts](../model/people.md#command-accounts).
10. **The DHCP flow states the protocol**: beside the unicast renewal, per
    server interface on the segment an `init` broadcast (unspecified
    source) and a `rebind` broadcast (the segment's prefix), both to the
    broadcast address on the same ports, matched on the interface;
    `Rule.broadcast` names the phase. No IPv6 rule, the `dhcp` type being
    DHCPv4. PXE needs no broadcast term: TFTP after the offer is unicast to
    the boot provider. Revises
    [2026-10-27-model-revision-3.md#11](2026-10-27-model-revision-3.md)
    for DHCP. Reason: a client without a lease (RFC 2131 4.1) and a
    rebinding client (4.4.5) matched no term. Home:
    [../model/policy.md#the-dhcp-flow](../model/policy.md#the-dhcp-flow).
11. **Derived client flows are named per provider host**
    (`<origin>-<segment>-<provider>`, the service appended only where one
    host serves two of a kind on the segment). Revises the flow names of
    [2026-10-27-model-revision-3.md#11](2026-10-27-model-revision-3.md) and
    #35. Reason: two providers on one segment merged into one export set,
    which with different ports per binding admits the cross product. Home:
    [../model/policy.md#derived-flows](../model/policy.md#derived-flows).
12. **The derived-flow duplicate check compares effective rules**, which
    closes the review's ruling 13 instead of leaving it to a later theme.
    A declared allow is a duplicate only when all its effective rules
    (source prefix, destination, protocol, ports; a group expanded to its
    members) fall within one derived flow's. A broader declared allow in
    `early` or `normal` loads and covers the derived flows it holds whole
    (`derived.covered`), except DHCP, whose broadcast rules are more than
    its atoms; a `late` declared flow covers nothing. Covering is a
    rendering choice: `all_flows` keeps every declared and derived flow,
    and `rendered_flows`, which the rule layer and the Aerleon export read,
    omits the covered ones. Revises
    [2026-10-27-model-revision-3.md#11](2026-10-27-model-revision-3.md)
    ("a declared duplicate is refused", source and target only), and the
    revision 3 Consequences line "a site writes no flow to a segment's own
    resolver or time server": a flow from a segment to its `dns` or `ntp`
    service as a whole, broader than the derived per-segment flow, loads
    and covers it in rendering. Reasons: the derived `diag-agent` caller
    flows collided with every site's broader admin ssh flow by default, so
    leaving the subset rule open would have shipped a regression; and
    dropping a covered flow from `all_flows` also dropped what other
    consumers read from it (a covered caller flow lost its reboot
    dependency), while the renderers are the one place a covered rule
    would be written twice. Accepted upstream; the guiding session may
    veto. Home:
    [../model/policy.md#duplicates-and-coverage](../model/policy.md#duplicates-and-coverage).
13. **A forward never takes a port in use on its via address**: not inside
    an endpoint the via host provides on the segment, not the port of
    another forward there; per protocol. Extends
    [2026-10-27-model-revision-3.md#16](2026-10-27-model-revision-3.md).
    Reason: such a forward loaded while `connection` still answered ssh on
    the same port. Home:
    [../model/services.md#forwards](../model/services.md#forwards).
14. **`site.yml controller` is declared once** (a source group or
    `{segment}`, required while `admin-sources` has members, inside them,
    refused otherwise); `connection` answers ssh where the first matching
    rules admit every controller prefix of a family on the endpoint's port,
    both families, IPv4 first, and otherwise names the denying flow per
    address. Revises
    [2026-10-27-model-revision-3.md#18](2026-10-27-model-revision-3.md).
    Reason: answering ssh when any admin source was admitted left a host on
    ssh after a deny for the controller's own segment; the model cannot
    know which prefix the controller sits in, so it asks for all. Home:
    [../model/policy.md#the-controller](../model/policy.md#the-controller),
    [../model/virt.md#connection](../model/virt.md#connection).
15. **Persons, groups and command accounts never share a name**, on both
    backends; `sshd` and `rlm` join the reserved logins, `rlm` the reserved
    groups. Extends
    [2026-10-27-model-revision-3.md#36](2026-10-27-model-revision-3.md).
    Reason: a person named like a group collides with its user-private
    group on either backend. The reserved names are the product roles' own
    system accounts, not a distribution's list. Home:
    [../model/people.md#logins](../model/people.md#logins).
16. **The memory budget is a loader check wherever the node's profile
    declares `memory`** (the `onboot` guests' sum within it), a query where
    the profile is silent. Revises the revision 3 design note's R3.6, which
    made `memory_budget` a query only. Reason: the budget is a derived
    check; an overcommitted node loaded. Home:
    [../model/virt.md#queries](../model/virt.md#queries).
17. **`egress: allow` derives the segment's internet flow**
    `egress-<segment>`, after every other flow; `deny` derives none; a
    declared flow saying the same is a duplicate or covers it (entry 12).
    Revises
    [2026-10-27-model-revision-3.md#7](2026-10-27-model-revision-3.md)
    ("the query adds no rule") and the design note's R3.5 "output
    unchanged". Reason: `egress` is required and safety-relevant, yet
    nothing consumed it; as a derived flow every renderer of the forward
    set gets it, not only the Aerleon export. Home:
    [../model/policy.md#egress](../model/policy.md#egress).
18. **A `*.yaml` file is refused** at the top level and in `hosts/` and
    `attachments/`. Extends
    [2026-10-27-model-revision-3.md#5](2026-10-27-model-revision-3.md).
    Reason: such a file was silently ignored. Home:
    [../model/index.md#loading](../model/index.md#loading).
19. **A directory site's realm declares `id_range`** (a site value, no
    product default); a pinned group gid or person uid outside it is
    refused; a site without a directory may not state it. Revises the
    unchecked "pins a number in the directory's range" of
    [2026-10-27-model-revision-3.md#36](2026-10-27-model-revision-3.md).
    Reason: a low pinned gid collides with a distribution group on every
    host; the range is the directory's, and a local site's floor is
    `entities.FIRST_ID` already. Home:
    [../model/people.md#persons](../model/people.md#persons).
20. **The question whether every managed host must run sshd is answered
    no.** The diag agent follows sshd (entry 9) instead of requiring it.

## Consequences

- Rename a login with `_`, upper case or a leading or trailing hyphen,
  one of digits only or one over 32 characters; a person sharing a
  group's name; a group sharing a command account's name;
  any person, account or group called `sshd` or `rlm`.
- Point `shared_slots` at catalogue slot keys only, with an owner under
  `site/` or an existing slot, and an entity pointer at a derived slot of
  the same shape.
- Fix an account whose password or keytab no slot backs and a bind
  account that does not name `auth: password`; drop keytab accounts on a
  site without a directory.
- Rename `.yaml` model files to `.yml`.
- Update site tooling that names derived flows or their export sets
  (`dns-<segment>` is now `dns-<segment>-<provider>`).
- Move a forward off a port its via host already serves.
- Shrink `onboot` guests that overcommit a node's declared memory, or set
  `onboot: false`.
- A directory site adds `realm.id_range` and moves pinned ids into it.
- Drop a declared allow that says no more than a derived flow (an
  `egress: allow` segment to `internet`, the diag agent's callers to
  sshd), also through a group alias: it is refused as a duplicate. A
  broader declared allow, such as an admin ssh flow to every host or a
  segment's flow to its `dns` or `ntp` service as a whole, loads and
  covers the derived flows it contains; a site that dropped such a flow
  for revision 3 may declare it again. Site tooling that renders rules
  reads `rendered_flows`, not `all_flows`.
- A site with `admin-sources` members adds `site.yml controller`.
- Replica pools take `key: file`; diag identities use the vocabulary's
  nouns.
- The store gate asks for the new `stop` slots (receiver bot or token,
  wireless records, BMC logins, the installer's and the appliance's root
  hashes) and generates the rest
  ([../model/secrets.md#what-a-site-provides](../model/secrets.md#what-a-site-provides)).
- DHCP servers' host firewalls admit clients without a lease and
  rebinding clients.

## Open

- Ruling 13 is closed by entry 12 against the review, which left it to a
  later theme; the guiding session may veto. The example fixture's
  `admin-bastion` flow is declared again and covers the derived caller
  flows to the bastion.
- Not verified: no `aclgen` run on the regenerated policies; no DHCP
  exchange through a rendered filter; no real controller connected; no
  directory consulted for its actual range; no replica pool imported with
  the shared key; no store run against a real provider; the backend
  collisions (directory, `useradd`) not run; the rrsync path on every
  distribution; no dispatcher exists to resolve the kit program name.
- Brief against diff, the diff followed:
  - the review paragraph of the design note checks an account's pinned
    `uid` against `id_range`; accounts carry no uid in the model, so only
    groups and persons are checked;
  - the same paragraph has the frozen revision 2 export change for egress;
    the frozen export is unchanged, the regenerated current export carries
    the egress terms;
  - the same paragraph names the pointer equality fields kind, gate,
    generator, params; the code compares `required` and `replace` as well;
  - the fix brief's ruling 6 names a mail-relay credential; the catalogue
    declares none (a mail receiver sends through the relay, an endpoint
    with no credential of its own), and the relay's own credential has no
    slot.
- Superseded within the branch: the commit that put `diag-agent` on every
  managed host made sshd and `admin-sources` a site requirement; the head
  lands it where sshd runs. The record follows the head.
- Decision 41 of the brief's inputs (HBAC enforcement declared by the
  site) is revision 4's; nothing of this branch implements it.

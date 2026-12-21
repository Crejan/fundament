# Build or change a site's structure

*Explanation.*

**Look in the catalogue first. A thing not found there is a question to the operator, not a
design.** Its index says how many classes, service types, profiles and roles the release ships;
a site that writes its own beside one of them converges twice or not at all.

**A site has its own additions too: look at the site's before designing a class, a service type,
a profile or a site role.** `fundament doc` writes them as the handbook's "Site catalogue"
page (`site-catalogue.md`): the site's classes, class values, service types, profiles, hardware
rows, entitlements and site roles, each with the product entry it builds on, its inputs and the
hosts that carry it. A host page links its classes and roles there.

## Where what exists is listed

The generated catalogue reference: `fundament doc` writes it from the installed release
under `.cache/doc/docs/reference/catalogue/`, `make docs` in a product checkout to
`doc/generated/reference/catalogue/index.md`. A site that does not load yet still gets it:
`fundament doc --reference-only --out DIR` writes the release's reference alone under
`DIR/docs/reference/`. Its index has one table per kind with what each
entry is for; each role page under `reference/roles/` names the profiles and classes that run
the role.

| What | Page of the reference |
|---|---|
| Classes (`description`, `implies` and what it implies in turn, `kinds`, `profiles`, blocks) | `catalogue/classes.md` |
| Service types (`description`, `endpoints`, `params`, `secrets`, `grants`, `deliveries`, `tier`) | `catalogue/service-types.md` |
| Profiles (rows: role, phase, `when` predicate, `bind`) and the classes that select each | `catalogue/profiles.md` |
| Predicates, bindings, implicit flow kinds | `catalogue/predicates.md`, `catalogue/bindings.md`, `catalogue/flow-kinds.md` |
| Slots, entitlements, the grants and accounts the catalogue ships | `catalogue/slots.md`, `catalogue/entitlements.md`, `catalogue/grants.md` |
| Roles: one line each, their inputs, the profiles that run them | `roles/index.md` |
| Operating systems, kernels, system accounts | `os.yml`, `kernels.yml`, `system-accounts.yml` of the catalogue files |
| Rights a group gets from a role input | [../model/groups.md#a-right-from-a-role-input](../model/groups.md#a-right-from-a-role-input) |
| Grants in force on one site, with their origin | `fundament doc`, `people.md`, column "From" |
| How derived flows apply | [../model/policy.md#implicit-flows](../model/policy.md#implicit-flows) |

The catalogue files lie in `python/model/src/fundament_model/catalogue/` of the product, and in
an installed release under `fundament_model/catalogue/` of the tool environment that
`uv tool dir` names. Each collection page (`doc/<collection>.md`) has a role table with the
profile, predicate and phase of each role and a "What a site provides" list. A site's own rows are
its `catalogue/` ([../model/catalogue.md#two-layers](../model/catalogue.md#two-layers)).

## Which to use

**A host param, a class value, `implies`, or a new class.**

- One host differs from its classes in a role option: `params` in `hosts/<host>.yml`,
  `<role>.<option>: value`, above every other level
  ([../model/roles.md#parameter-values](../model/roles.md#parameter-values)).
- Every host of a class takes a value: the site's `catalogue/profiles.yml` `classes:
  <class>: {params: {<role>.<option>: value}}`, for a product class too.
- A kind of host is a product class plus more: a site class in `catalogue/classes.yml` that
  `implies` the product class and names the extra profiles.
- A new class only where no class and no `implies` gives the set of profiles; it names product
  profiles where they fit. A site row named like a product row is refused.

**A grant, a role input naming a group, or a site role.**

- A group may run commands as root on some classes: a `grants` entry in `identity.yml`
  ([../model/groups.md#a-sudo-rule-a-grant](../model/groups.md#a-sudo-rule-a-grant)).
- A product role already takes a group's name (a seat, a certificate, a dashboard role, a VPN
  segment): set that input ([../model/groups.md#a-right-from-a-role-input](../model/groups.md#a-right-from-a-role-input)).
- A site role only for what no product role does; it runs on its host with `ansible.builtin`
  only, takes values through params and no lookup
  ([../model/site-roles.md#what-a-site-role-is](../model/site-roles.md#what-a-site-role-is)). A
  site role writing a sudoers file duplicates a grant.

**A service binding, or a declared flow.**

- Binding the service derives its flows (scrape, proxy, dns, ntp, share, command and the
  others): `services.yml` ([add-service.md](add-service.md)).
- A client's reach to it, or a reach no service states: a declared row in `policy.yml`
  ([open-flow.md](open-flow.md)). A row that repeats a derived flow takes its place.
- A host runs DCV (a `desktop`, the booked nodes' class `cloud-node`): state the `dcv` service its
  class provides, `license` naming the `dcv-license` service it reaches, empty only where the
  provider licenses DCV itself. The binding refuses a host that runs the server without one
  ([../model/cloud.md#dcv-on-booked-nodes](../model/cloud.md#dcv-on-booked-nodes)).
- People are to reserve those desktops and start theirs from a browser: a `place` service, which
  needs no realm ([../workstation.md#how-a-site-models-it](../workstation.md#how-a-site-models-it)).

**A product role with inputs, or a site role.** If the role reference has a role for the job,
set its inputs by the levels above, never copy it into `collections/`. A product role's input
the model binds (`bound`) takes no value at any level.

**A note, or a page under `doc/`.**

- What an entry is for, why it is there, whom to ask, in a sentence or two: `note:` on the
  host, segment, service, source group, flow or person. The handbook shows it on the entry's
  page or in its row.
- Longer: a page under the site's `doc/`, linked from the note as written from the site
  directory (`note: Cabled as [the rack plan](doc/racks.md) shows.`). The load refuses a link
  out of `doc/` or to a page that is not there
  ([../model/index.md#notes-on-entries](../model/index.md#notes-on-entries)).
- Not a flow's `description`: that is the comment its rules carry on the firewall.

**A second site for what travels.** A setup that travels from a site, with twins of its
guests and its machines of some classes, is no site of its own and restates nothing: it is a
part of the site, one file `parts/<part>.yml` that names its node, twins, travelling classes
and ranges; the site's settings, catalogue and identity are its own
([describe-part.md](describe-part.md)).

**A site catalogue row, or a question to the operator.** A site adds types, classes, hardware
profiles, CPU rows, profiles, class values and operating systems under its own names
([../model/catalogue.md#two-layers](../model/catalogue.md#two-layers)). A new slot row, phase,
predicate, binding, derived flow kind, account kind or delivery is product code: ask the operator.
So is a product row that would have to change.

## Commands

| Command | Expect |
|---|---|
| `fundament check` | loads; a `role:` line for a site role that fails its checks |
| `fundament check --roles-out <file>` | the site roles' catalogue, written when they pass |
| `fundament doc` | each host's roles in converge order with their phase; no page shows the level a value comes from |

A new site starts with its `README.md` in the form [site-pages.md#readmemd](site-pages.md#readmemd)
gives: what the site is, the basic commands above, where things are; its `Makefile`, the
release's text (`fundament check --makefile-template`,
[site-pages.md#the-site-makefile](site-pages.md#the-site-makefile)); and the four pages under
`doc/` ([site-pages.md#the-fixed-layout](site-pages.md#the-fixed-layout)).

## Who does what

- **Agent:** looks up, then writes or asks; never a new mechanism without the operator's answer.
- **Operator:** answers the question, and converges as in [index.md](index.md).

## Concept page

[../model/catalogue.md](../model/catalogue.md), [../model/roles.md#the-profile-table](../model/roles.md#the-profile-table).

---
id: a-change-of-base-domain-moves-the-store-by-one-product-command
title: A site's store keeps its name and base domain, and a change of the base domain is moved by one product command
date: 2026-12-17
status: accepted
---

# A site's store keeps its name and base domain, and a change of the base domain is moved by one product command

Amends [store-goes-by-name-and-base-domain.md](store-goes-by-name-and-base-domain.md) by one
command and leaves its decision as it is. Accepted by the mayor on 2026-12-17 on the operator's
direction of 2026-12-08: "Judge whether the store should be named by the site alone; if it
stays, the rename is a product command, not a site script."

## Context

What a controller keeps for a site goes by one key, `<site>.<base domain>` (`site.site_key`):
the store's settings file `SECRETS/KEY.toml` and default checkout `SECRETS/KEY`, the keychain
service `fundament/KEY`, the converge's settings `SECRETS/converge/KEY.toml` and the run state
`STATE/KEY` with its run lock and carried `known_hosts`. A part adds `+<part>` for its converge
settings and state. The sentinel inside the store names the site only, so the store's content
never carries the domain: a change of the base domain moves names on a controller and nothing
in the store.

The operator's direction of 2026-12-08: the path carries the domain, so a rename of the domain
is a migration of the store; judge whether the store should be named by the site alone, and if
it stays, the rename is a product command, not a site script. Today a site that changed its
base domain moved the store, the converge's settings and the state on its controller by a
script of its own; one controller (the operator's own clone) still carries the old name. The
repin's printed `mv` lines are for the one move from the bare name; nothing prints or does this
one.

The reason for the domain in the key (the accepted record): two repositories may each hold a
site of an ordinary name, and on one controller they met in one settings file, one store and
one state. The record of the repository's root commit (`owner.belongs`) now refuses the second
one, but it refuses, it does not separate.

Measured on the workspace's three sites: three different names, three different domains, so
none meets another on its controller today; the names are of the ordinary kind (one word), and
a controller that runs sites of several customers is what the product is for.

### Options

| | Key | Two sites of one name on a controller | A domain change costs | The three sites |
|---|---|---|---|---|
| A | `<site>` | not told apart: the second is refused by the root commit record, and the only way out is another site name, which renames the site (the sentinel, hosts, certificates) | nothing on the controller | each moves its store, settings and state back to the bare name, once per controller: the reverse of the last repin, with the mix-up it fixed returning for every future customer site |
| B | `<site>.<base domain>` (today) | told apart by the domain; refused only where name and domain are both equal (the root commit record) | one move per controller: store (or keychain service), converge settings, run state, per part | nothing now; the site that changed its domain moves the controllers that still carry the old name, by the command below |
| C | a name the site states in `site.yml` (`store`) | told apart only if the authors keep the names unique by hand, and nobody coordinates two customers' repositories; the root commit record refuses a clash after the fact | nothing while the stated name stays; a name that still says the old domain is a lie, and correcting it is the same move as in B | each adds a field with the value it has now: no move, one more field in every site |

## Decision

Recommended: B, with the command. The domain is the only name of a site that nobody on the
operator's side has to keep unique, and a change of it is the rarer event by far: it changes
every host's name, every certificate, the zones, and in a directory the realm, so the store's
move is the smallest part of it. Making that part one command removes the cost A and C would
buy by giving up what B separates.

`fundament controller [--site DIR] rename-site [--from-domain OLD] [--check]`, run in the site
after its `site.yml` carries the new `base_domain`:

- **It finds what to move.** Without `--from-domain` it looks for a settings file on the
  controller that records this repository's root commit under a key of this site's name and
  another domain. One found is the old key; none or several are named and the command stops
  with `--from-domain` to give. `controller check` and the refusal a site gets before the move
  print this command with the old domain filled in, so the operator types nothing that the
  product can find.
- **`--check` changes nothing.** It names every item it would copy, from where to where, and
  every refusal it would give. The real run does the same checks first, again.
- **It refuses** where: the new key's settings file, checkout, keychain service, converge
  settings or state exist (nothing is merged into a name that is already taken); the old
  settings record another repository or none (it moves only this repository's store); the site
  name differs between old and new (a changed name is another site: the sentinel names it);
  a run, a session or its agent is open on the old state (the check `controller check` makes
  already); the old checkout is locked or does not open.
- **It copies, then proves, then switches.** Each root (`SECRETS`, `STATE`) gets one staging
  directory of mode 700 next to its items, named by the new key; the store's checkout, the
  converge settings and the state of the site and of each part are copied into it, the keychain
  service item by item. A checkout named by `checkout` in the settings stays where the file says
  and only the file moves. The store is then opened under the new key by the code a run uses
  (`open_store`: path rule, sentinel, repository record) and its refs are compared with the old
  store's, the keychain items byte for byte. Only then the items are renamed into place, the
  store's settings file last, since that is what makes a store exist under the new key.
- **Then the old is put out of reach, and never deleted.** A file or directory under the old
  key is renamed to `<old name>.moved`, so a run of an older commit of the site finds no store
  and says so instead of writing to a second copy; keychain items under the old service stay,
  which an older commit still reads, and the command says so. The removal of what stays is
  printed, one command per line, and `controller check` keeps listing it until the operator
  has run it. An exported key `KEY.key` is the operator's: named in a line, as the repin does.
- **A run broken off leaves the old store as it was.** A staging directory is the command's
  and the next run removes it by its full name; a break between the renames is a window of
  moments, and the next run refuses naming what stands already.
- **It reads the old key from the controller and the new from the load,** so no script of a
  site names a key. The one `site_key` function stays the only maker of a key.

Where it lives: the store's part in `fundament_secrets` (the providers know their layout, the
keychain transport lists a service's accounts), the converge's part beside
`converge/settings.py`, the verb in `controller.py`, which orchestrates. The site-side scripts
that did this by hand are deleted with the site's next move to the release that has the command;
the product keeps no compatibility for them.

Not chosen:

- **A (the site alone).** It buys no migration at a domain change and pays for it with a
  migration for every site now and the mix-up for every controller of more than one customer.
  The root commit record refuses the clash and the way out is to rename a site.
- **C (a stated name), alone.** The same by-hand uniqueness as the field the accepted record
  declined, now at the operator's cost. Where a site must not move its store at all, C may be
  added later as an optional field that defaults to B's key; nothing here prevents it.
- **Site name and a short root commit, `<site>-<root>`.** Unique without a field and
  independent of the domain, but a rewritten history changes the name, and the name is not one
  an operator can read on the disk.
- **The product moving the store at the next run.** A run would take over what may be another
  site's store, the mix-up itself; the move is the operator's command, once, with `--check`.

## Consequences

- A change of the base domain is a commit of the site and one command per controller; until
  the command ran, every run and `secret` of the site is refused with exit 4 and the command
  printed, as after the repin.
- Two sites of one name and one base domain stay what they are: not told apart, refused by the
  root commit record.
- The keychain move is the one place where the old copy stays readable to an older commit.
- Build after the decision, in one piece: the verb, the store's move, the converge's move, the
  refusal's and `controller check`'s line, `doc/operate/` page for the change of a domain, the
  update of `doc/secret-store/index.md` ("Whose store it is") and `doc/converge/index.md`
  ("Controller settings"). One test, named as the property,
  `rename_site_leaves_the_old_store_until_the_new_one_opens`, on a throwaway store under a
  hidden home, with the root commit record and a taken target as its two cases.

Not verified: the move on a real controller, a real keychain, a store of a second controller
(its clone has its own settings file and needs the command on its own), a run open at the move,
and a checkout on another filesystem than its settings.

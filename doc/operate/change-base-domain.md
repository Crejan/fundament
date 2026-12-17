# Change a site's base domain

*Task.*

A site's `base_domain` is part of the key its store, its converge settings and its run state go by
on a controller (`<site>.<base domain>`,
[../secret-store/index.md#whose-store-it-is](../secret-store/index.md#whose-store-it-is)). After
the domain changed, nothing under the old key is read: a run, a session and every `secret`
command are refused with exit 4 and the command below, until the operator has run it once on
each controller of the site. The decision:
[../adr/a-change-of-base-domain-moves-the-store-by-one-product-command.md](../adr/a-change-of-base-domain-moves-the-store-by-one-product-command.md).
The change of the domain itself (every host name, certificate and zone) is the site's own work and
not described here.

## Files

- `site.yml` `base_domain`, committed on the branch like any change, and merged. The command runs
  in the site checkout whose `site.yml` already carries the new domain.
- Nothing else in the site. On the controller it moves the store's settings file and checkout
  (a keychain store: its service), `converge/<key>.toml`, and the run state, for the site and for
  each of its parts; a checkout that the store's settings name stays where they say.

## Commands

The operator's, on each controller, in the site directory (from elsewhere add `--site SITE`).
`OLD` is the previous base domain; the refusal prints the command with it filled in, and without
`--from-domain` the command finds it by the repository the old settings file records.

| Command | Expect |
|---|---|
| `fundament controller rename-site --check` | exit 0 and the plan: one `copy:` line per item, from where to where; or `refused:` lines, each a reason the run would stop. Nothing is changed |
| `fundament controller rename-site` | `placed:` and `put aside:` lines, then one `rm -r` line per old item. Exit 2 where something under the new key exists already (the lines say which, and what to run); exit 4 where a run, a session or an agent of the site is open on the old state: wait for it |
| `fundament controller check` | `ok:` lines for the store under the new key; one `finding: moved store:` per old item still there, with its `rm -r` |
| the printed `rm -r` lines, once the new store is the one in use | the old items are gone; `fundament controller check` names none |

What the command does: it copies the items into a staging directory of its own beside them, opens
the copy as the store of the new key by the code a run uses and compares the refs with the old
store's (no value is read or shown), renames the copies into place with the store's settings
file last, and renames each old item to `<name>.moved`. It deletes nothing. A run of an older
commit of the site finds no store under the old key and says so, where it would otherwise have
written to a second copy.

- **A run broken off before the renames** leaves the old store as it was; the next run removes the
  staging directories and starts again. **A break between the renames** is a window of moments:
  the next run refuses and prints what to remove or what to put aside to finish it.
- **A keychain store**: the items of the old service are copied item by item and read back byte
  for byte; those under the old service stay, and an older commit still reads them. They are
  deleted in the Passwords app, by the service name, once no older commit of the site is run.
- **An exported key** `<key>.key` is the operator's: the plan names it with its `mv` line.
- **A second controller** has its own settings file and needs the command on its own.
- **Dead runs and sessions** (`<state>/run`, `<state>/ssh`) are not copied: with none open they are
  garbage the next converge sweeps.
- **A converge setting** (`state`, `output`) that names a path inside the default state of the old
  key is refused: correct it first. A `state` elsewhere stays where it is.

---
id: store-goes-by-name-and-base-domain
title: A site's store goes by name and base domain on a controller, and belongs to one repository
date: 2026-11-30
status: proposed
---

# A site's store goes by name and base domain on a controller, and belongs to one repository

## Context

A controller kept a site's store settings, its default git-crypt checkout and the keychain service
under the bare site name, and beside them the converge's settings and the run state: the run lock,
the run outputs and the carried `known_hosts`, which is what a run trusts. A site is its own
repository and takes its name from its directory, so two repositories may each hold a site of an
ordinary name; on one controller the two met in one settings file, one store and one state, and
nothing said so. The sentinel in the store names the site only, so it accepted both. Home texts:
`doc/secret-store/index.md`, "Whose store it is", and `doc/converge/index.md`, "Controller
settings".

## Decision

The store goes by `<site>.<base domain>`: the settings file, the default checkout, the keychain
service. So do the converge's settings, in the directory the operator named, and the default run
state. One function makes the key, and nothing takes one apart. Both parts are required fields of
`site.yml`, so nothing is declared for it. A site name is one label without a dot, so two different
pairs never read as one name. A site and its origin may share the base domain and lie in one
repository, so the load refuses an origin of the site's name.

The settings file records the repository the store belongs to, by its root commit, and opening the
store compares it: a clone or a worktree of that repository opens it, anything else is refused by
name. `init-store` records it. A store on the controller that records none is refused until the
operator appends it, by a command the refusal prints. A run opens the store from a snapshot, which
lies in no repository, and names the checkout it was taken from. The converge's settings and the
run state ask the same record before anything of them is read.

What lies under the bare name is never used. The refusal names the old paths and prints the
operator's commands; no code moves or removes a store, a settings file or a state. Before any of
the converge's commands is printed, a run or session that may be open on the old state is refused,
found by its lock and by its agent's socket. The settings file's place before fundament-secrets
0.3.0 is no longer looked for, and the `known_hosts` of the state's place before it left `secrets`
is no longer copied: the operator's commands carry it.

Not chosen:

- A field in `site.yml` naming the store: one more name to keep unique by hand, where the two there
  already are.
- The repository's path, remote or directory name: each changes on a move, differs between
  clones and worktrees, or is one name for two repositories.
- The root commit as the name itself: unique and unreadable, and one repository holds several sites.
- The state moved by the first run after the repin: a run would take over what may be another
  site's host keys, which is the mix-up itself.
- The repository in the sentinel: a keychain store has none, and every existing store would need a
  write through its remote before it could be opened.
- Passing a store that records no repository: the mix-up this is about would pass with it.

## Consequences

- At the repin every existing site is refused until the operator has moved its store, its
  converge settings and its run state, once per site and controller and in one procedure
  (`doc/operate/repin.md`). A second controller records the repository once after its clone.
- A site named `secrets` needs no `state` of its own any more.
- Two settings files that name one `state` share it: where the settings say, nothing looks.
- A keychain store reads another service from then on; items under the old one are not read.
- A guard against a mix-up, not a boundary: whoever writes the settings file writes the line. A
  fork shares the root commit. Two sites of one name and one base domain in one repository, neither
  the other's origin, are not told apart.
- A rewritten history has another root commit: the operator corrects the line.
- The site directory lies in a full clone with a commit, or its store does not open.
- A run compares the pin before the settings, so it tells no site at another release to move.

Not verified: a store and a state on a real controller; a run or a session open at the move; a
keychain store.

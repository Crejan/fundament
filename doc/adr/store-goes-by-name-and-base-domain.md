---
id: store-goes-by-name-and-base-domain
title: A site's store goes by name and base domain on a controller, and belongs to one repository
date: 2026-11-30
status: proposed
---

# A site's store goes by name and base domain on a controller, and belongs to one repository

## Context

A controller kept a site's store settings, its default git-crypt checkout and the keychain service
under the bare site name. A site is its own repository and takes its name from its directory, so
two repositories may each hold a site of an ordinary name; on one controller the two met in one
settings file and one store, and nothing said so. The sentinel in the store names the site only,
so it accepted both. Home text: `doc/secret-store/index.md`, "Whose store it is".

## Decision

The store goes by `<site>.<base domain>`: the settings file, the default checkout, the keychain
service. Both parts are required fields of `site.yml`, so nothing is declared for it. A site name
is one label without a dot, so two different pairs never read as one name. A site and its origin
may share the base domain and lie in one repository, so the load refuses an origin of the site's
name.

The settings file records the repository the store belongs to, by its root commit, and opening the
store compares it: a clone or a worktree of that repository opens it, anything else is refused by
name. `init-store` records it. A store on the controller that records none is refused until the
operator appends it, by a command the refusal prints. A run opens the store from a snapshot, which
lies in no repository, and names the checkout it was taken from.

A store under the bare name is never read. The refusal names the old paths and prints the
operator's commands; no code moves or removes a store. The settings file's place before
fundament-secrets 0.3.0 is no longer looked for.

Not chosen:

- A field in `site.yml` naming the store: one more name to keep unique by hand, where the two there
  already are.
- The repository's path, remote or directory name: each changes on a move, differs between
  clones and worktrees, or is one name for two repositories.
- The root commit as the name itself: unique and unreadable, and one repository holds several sites.
- The repository in the sentinel: a keychain store has none, and every existing store would need a
  write through its remote before it could be opened.
- Passing a store that records no repository: the mix-up this is about would pass with it.

## Consequences

- At the repin every existing store is refused until the operator has moved it, once per site and
  controller (`doc/operate/repin.md`). A second controller records the repository once after its
  clone.
- A keychain store reads another service from then on; items under the old one are not read.
- A guard against a mix-up, not a boundary: whoever writes the settings file writes the line. A
  fork shares the root commit. Two sites of one name and one base domain in one repository, neither
  the other's origin, are not told apart.
- A rewritten history has another root commit: the operator corrects the line.
- The site directory lies in a full clone with a commit, or its store does not open.
- The converge's settings and the run state keep the bare site name.

Not verified: a store on a real controller; a keychain store.

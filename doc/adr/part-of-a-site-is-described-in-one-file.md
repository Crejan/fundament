---
id: part-of-a-site-is-described-in-one-file
title: A part of a site is described in one file
date: 2026-12-01
status: accepted
---

# A part of a site is described in one file

Supersedes
[site-takes-hosts-and-identity-from-an-origin.md](site-takes-hosts-and-identity-from-an-origin.md).

## Context

A setup that travels (a node, copies of some of a site's guests on it, the site's machines of
some classes) was a site of its own that named the site it comes from as its origin. It took
hosts, catalogue and identity from there and wrote everything else itself: `site.yml`,
segments, services, storage, virt rows, persons, policy, with a store, a CA, pages and an
acknowledged file of its own. Measured on the one site that has such a setup, about half of
the values it stated were the same value at the same place in the site it comes from, restated
and free to drift; and the rows that keep it from reaching that site were rows a person wrote
and could delete.

The operator sees one site with a part that travels, not two sites, and the tree said
otherwise. The operator decided on 2026-11-30: the part is described in one file of its
site, the model first and the commands after; it has no CA at all; its policy rows stay rows in
that file. Home text: `doc/model/part.md`.

## Decision

A part of a site is one file in the site's directory, `parts/<name>.yml`, and loads as a load
of its own, addressed `<site>/<name>`. From outside it is one site with a part; inside it is
two loads: the site's leaves out the host files that name a part and reads no file of
`parts/`, and the part's holds no host or address of the site's own.

The file says what makes the part: the node that carries it, the guests of the site it runs a
twin of and their storage, the classes whose machines travel and the offset of their index,
its address ranges, the homes and shares that travel, and the services of the site it lacks on
purpose, each with the reason. It states its own rows in the form of the site file they would
stand in: the addresses of its own machines, segments, services, storage and virt rows that
differ, class values, and its policy.

Everything else follows from the site: its settings under the part's name, catalogue,
identity, persons and people, how it is maintained and observed, its segments with the part's
prefixes, its images, and every service whose provider is in the part. A twin is the site's
guest whole on the part's node, with slots of the part's own; a travelling machine is a device
of the part at its index plus the offset, never converged from the part. Both keep their FQDN.
The part's own machines stay host files and say which part they belong to.

Three things are derived and cannot be written otherwise:

- the rows that keep the part from its site: from every segment of the part to every prefix
  of the site and its public addresses, deny, logged, ahead of every pass. No row of the file
  takes their names or removes them;
- no CA: a part derives no CA slot, runs no SSH host certificate role, writes no trust area
  and reads no public half of a CA, and what would take a certificate of a site CA is refused
  ([every-site-has-its-own-ca.md](every-site-has-its-own-ca.md));
- a finding for every service of the site that a travelling machine reaches there and the
  part neither holds nor names as not needed.

The policy of the site is not inherited: a row that opens something at the part is a row of
the part's file, read in one place.

Not chosen: keeping the travelling setup a site with an origin (two stores, two CAs, the
restated half, deny rows a person keeps); a directory of files per part (the file is short
once the rest follows); deriving the part's policy from the site's (a derivation could open at
the part what a written row closed); rules of the product for the part's own decisions (the
operator could no longer read them in one place).

## Consequences

- `site.yml` `origin`, `origin.yml` with `visitors`, `stand_ins` and `identity`, the origin's
  catalogue layer and the level `origin-class` are deleted. A site that used them moves its
  files in a step of its own: the travelling site's `site.yml`, catalogue, identity, persons
  and people go, its host files move into the site with `part:`, and what it stated beyond
  the site becomes the part's file.
- The part's class values are the level `part-class`, above the site's.
- A part cannot run what needs a site CA: an approval service, an `xprtsec` share, a host
  certificate. Its hosts are reached by their pinned host keys.
- The site's load neither reserves nor names an address the part's node holds in the site's
  network at home; the part states it on a segment of its own.
- The commands follow in a second step: `check`, `flows`, `doc` and `secret slots` answering
  for a site and its parts, `converge`, `play` and `ssh` taking a part, the part's slots in the
  site's store under a prefix of their own with a key made of the site's and the part's name.
  Until then a part loads and projects, and is not converged.
- Implemented in `fundament_model.part` and `loader._load_part`.

Not verified: anything on a host; a part of the size of the real one (the fixture's has one
segment, one twin and two travelling machines); that every row the real setup states has a
place in the file.

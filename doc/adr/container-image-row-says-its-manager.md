---
id: container-image-row-says-its-manager
title: A container image row says which container manager boots it
date: 2026-12-06
status: accepted
---

# A container image row says which container manager boots it

## Context

The product creates containers with two managers: `virt.lxc_container` on a Proxmox node (profile
`hypervisor`) and `virt.incus_container` on a host of class `incus-host`. An image row of
`virt.yml` ([../model/virt.md](../model/virt.md)) cannot say which of them takes it. A container
gets the image its placement names, else, if managed, the one `template` row of its `os`
(`guests.image_candidates`), whatever its parent runs. The two managers read different sources:

| Manager | `source` it can use | What the role does with it |
|---|---|---|
| Proxmox | a `pveam` file name, its prefix, or a URL ([../virt.md#lxc_container](../virt.md#lxc_container)) | fetches the template, then `pct create` |
| Incus | an Incus image reference, like `images:<distro>/<version>` | hands it to `incus init` as it stands |

So an Incus container whose `os` has only a Proxmox row resolves to that row, and the role would
run `incus init` with a Proxmox file name. The load says nothing, and a dry run of a guest that
does not exist yet only prints the command. The other way round, an Incus reference on a Proxmox
container loads too and would fail on the node. A guest that exists is not touched: both roles
read the image only when they create.

A site that has both managers on one OS release can say it today in two ways:

- a second `template` row of that `os`. Every container of the `os` then fits two rows and is
  refused until its placement names one (`placement.image`);
- an OS key of its own for the Incus guests (`catalogue/os.yml`, with a `variant` of its own) and
  a row of that `os`.

The context describes the product as read on 2026-12-04; "today" means that state.

### How the facts were read

On 2026-12-04: the model package and both container roles at commit 965fcfff, and copies of
three sites' models, loaded with the model package of commit a00f7e22 (965fcfff changes only
`nfs_scratch` and its page). No host was touched, and neither `incus` nor `pct` was run.

| Site | Containers on Proxmox | on Incus, same `os` | Loaded copy |
|---|---|---|---|
| first | 11 | 1 | loads; a second `template` row refuses 12 containers |
| second | 11, and one of another `os` | 2 | refused for three items unrelated to images, mended in the copy for these loads; then a second `template` row refuses 13 containers |
| third | 10, of one `os` | none | not loaded; one `template` row with a `pveam` prefix |

On a copy of the first site, an Incus reference named on one Proxmox container and the Proxmox
file left on the Incus container load together.

Incus documents a reference as remote and alias or fingerprint, "separated with a colon", and
says that without a remote "the default image server is used"
([remote images](https://linuxcontainers.org/incus/docs/main/howto/images_remote/)). That a real
`incus` refuses a Proxmox file name was not tried.

### Two releases

[ubuntu-26-04-server-joins-the-catalogue-beside-24-04](ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md),
proposed, lets a site run 24.04 and 26.04 side by side. Candidates are chosen by `os` first, so
the rows of two releases never compete. What competes is the two managers on one release: a site
that carries both releases on both managers has four combinations, each needing a row of its own.
That record leaves `incus_container` on 26.04 as not known, and nothing here changes that.

## Decision

Accepted by the operator on 2026-12-06, option A. In their words: "Q1 a, a new kind incus-image; the
criterion a_container_takes_an_image_its_parent_boots is durable [...]. Q2: 1 yes, durable, and a
site's own family without like is refused at load; 2 no."

### The options

| | A: the row says its manager | B: the manager is read from the source's form | C: nothing in the product; the site's own OS key is the documented way |
|---|---|---|---|
| The Incus row | `kind: incus-image` | `kind: template`; a `source` with a colon and without `://` is Incus's, every other one Proxmox's | `kind: template`, `os` a key of the site's own |
| A site states, per release carried on both managers | two rows | two rows | two rows, an OS definition, and that key as `os` of every Incus container |
| A site with Proxmox only | nothing | nothing | nothing |
| The first and second site at their repin | one row added | one row added | nothing asked; to create their Incus containers: an OS file, one row, the `os` line of 1 and 2 containers |
| A container with an image of the other manager | refused at load | refused at load | loads, as today |
| What goes wrong | a row declared with the wrong kind reaches the node | an Incus reference without a remote reads as a `pveam` prefix; a mistyped source changes which manager takes the row | nothing ties the key to Incus; `os` names a manager, and the OS name a host is given at converge is that key |
| New in the product | an image kind, the matching, the refusals | the matching, the refusals, and a rule that parses a third party's reference | a paragraph in the docs |

For A and B, "one row added" was tried with a throwaway patch that matches candidates to the
parent's manager (by the source's form, which for these rows gives what a declared kind would):
without the new row the first site is refused for its 1 Incus container and the second for its 2;
with the row both load, each Incus container resolves to it and every Proxmox container keeps its
row, with no `placement.image` and no OS key. C was loaded as it stands: both sites load, their
Incus containers on the site's own row.

Writing `placement.image` on every container of the `os` is no option of its own: it works today,
but it asks 12 and 13 placements of the two sites, and every new container again.

A is recommended. The row states which manager its source belongs to, nothing is guessed from
punctuation, and a site without Incus changes nothing.

### What A is

- `images.<name>.kind` gains `incus-image`, an image reference Incus creates a container from.
  `template` stays what it is on Proxmox. A key `manager` beside `kind` was weighed: required, it
  asks every site with a container row for an edit; optional, it hides a default.
- A parent's manager is that of the product container role its profiles list
  (`fundament.virt.lxc_container`: `template`; `fundament.virt.incus_container`: `incus-image`),
  whatever the class is called, and for a parked parent too.
- `image_candidates` gives a container the rows of its `os` whose kind is its parent's. A VM's
  choice is unchanged: `cloud`, `appliance`, `iso`.
- A parent whose profiles list neither role (a site's class with `guests`, whose own role creates
  the containers) takes either container kind, as nothing says which; none of the three sites
  read has one.

### What the load refuses under A

| The site | Result |
|---|---|
| a container whose placement names an image of the other manager's kind, managed or not | refused, naming the guest, the parent, the image and the kind the parent takes |
| a managed container without `placement.image` whose `os` has no row of its parent's kind | refused, naming that kind, also where a row of the other kind exists |
| two rows of the `os` and the parent's kind, none named | refused, as today |
| a VM naming an `incus-image` row | refused, as a VM naming a `template` is today |
| `sha256`, `ostype` or `secure_boot` on an `incus-image` row | refused: `incus_container` reads the `source` only |
| a container on a parent whose profiles list both container roles | refused: both would create it |

The `source` string itself is not judged.

## Consequences

Under A:

- At its repin a site with an Incus container adds, per release carried on Incus, a row like:

  ```yaml
  # virt.yml
  images:
    ubuntu-incus: {kind: incus-image, os: ubuntu-24.04-server, arch: amd64, source: "images:ubuntu/24.04", cloud_init: none}
  ```

  A site whose Incus row is a `template` today (Incus only, or told apart by `placement.image` or
  an OS key of its own) changes that row's kind, and may then drop either aid.
- No existing guest is recreated or changed.
- Built: the kind; the manager of a parent, read from the one map of container roles
  (`fundament_model.guests.CONTAINER_MANAGERS`, which the inventory's run-state reads too); the candidates and the refusals; `model/README.md`,
  [../model/virt.md](../model/virt.md), [../virt.md](../virt.md) and the repin page.

Durable criteria, confirmed by the operator on 2026-12-06:

- `a_container_takes_an_image_its_parent_boots`: no site loads in which a container resolves to,
  or names, an image of a kind its parent's container manager does not take.
- `a_container_reaches_only_an_os_family_its_role_has_a_row_for`: every OS family the catalogue
  lets a container carry to `lxc_container` or `incus_container` has its row in that role's family
  table (`every_os_family_with_a_collection_has_a_row_in_both_container_roles` reads both tables),
  and a container of a site's own family that states no `like` is refused at load. Without it
  every Ubuntu container stopped at the role before the table had an `ubuntu` row. The same
  refusal holds for a product family without a collection (FreeBSD): no container role has a row
  for it.

Not durable, by the operator's answer: a scratch directory for an account that resolves only by
name; no check is written for it.

This does not give a VM on an Incus host: the product creates none.

Measured at the build: the tests of `tests/model/test_model_container_image.py` on the fixture site,
and the two sites' models at their `agent/main` as scratch copies, read only. Without an Incus row
they refuse exactly the containers on an Incus host (the first site's one, the second site's two) and
nothing else about images; with one row of kind `incus-image` for the OS those refusals go and every
Proxmox container is unaffected.

Not verified: no container was created by either manager; whether `images:ubuntu/24.04` is the
image the existing Incus containers of the sites were made from (nobody knows); that a real `incus`
takes the reference a site writes.

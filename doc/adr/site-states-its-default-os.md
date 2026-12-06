---
id: site-states-its-default-os
title: A site states its default OS once; a host without its own takes it
date: 2026-12-06
status: accepted
---

# A site states its default OS once; a host without its own takes it

Supersedes the sentence of [os-is-a-declared-model-fact.md](os-is-a-declared-model-fact.md) that
makes every managed host state `os` itself. The rest of that record stands.

## Context

The OS is a declared fact of the model, and every managed host stated its own `os`. A site whose
hosts run one OS but for a few wrote the same line in nearly every host file. A site-wide default
had been left out, since changing it moves the fact of every host that takes it at once.

## Decision

The operator, 2026-12-06:

> a site should state its default OS (Ubuntu or Debian) once, and a host without its own os takes
> it; a host may still name its own (seats here, DCV desktops on Ubuntu). Today os is required on
> every managed host and there is no site default; that is work for fundament.

### What is built

- `site.yml` may state `default_os`, the key of an OS definition, the product's or the site's.
- A host with `managed` and no `os` takes it, whatever its kind, a parked one too; a stated `os`
  wins. Without both the load refuses the host and names both places.
- The load writes the default into the host's `os` before anything reads it
  (`load_net.with_default_os`), so every reader sees the resolved key. The host page and the
  load's refusals over that key say that it is the site's default.
- A host without `managed` takes none.
- A managed guest's image must carry the resolved OS, as before: a named image of another is
  refused, and the image never decides the guest's OS.

### Considered

- **A default per class or per kind** (servers one, desktops another): not taken. One default per
  site, and hosts name the exceptions.
- **A default of a part's own**: not taken. A part takes its site's `site.yml` whole.
- **The default resolved at each reader**, the host's `os` left empty: every reader would have to
  remember it, and one that forgot would see a managed host without an OS.

## Consequences

- One line in `site.yml` changes the OS of every host that takes the default. The converge's OS
  gate refuses each one that still runs the old release, and a guest created after the change
  takes the new key's image. A host that is to stay states its `os` first.
- A site may delete `os` from the hosts that take the default; nothing forces it.
- The gate and the selection of rows by family are unchanged.

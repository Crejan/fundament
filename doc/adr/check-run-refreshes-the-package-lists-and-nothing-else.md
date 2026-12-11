---
id: check-run-refreshes-the-package-lists-and-nothing-else
title: A check run refreshes the host's package lists first, and changes nothing else on the host
date: 2026-12-11
status: accepted
---

# A check run refreshes the host's package lists first, and changes nothing else on the host

## Context

Ansible's check mode never runs `apt-get update`: the `apt` module skips the refresh and
answers an install from the lists the host holds. On a host whose lists are empty or old that
is `No package matching '<name>' is available`, so the check run fails at the first install and
cannot say what a real run would change. A site's first converge of a cloud VM starts with a
check run on the image as the provider ships it, and Debian's cloud image recipe empties
`/var/lib/apt/lists` (`config_space/*/scripts/LAST/10-cleanup` of its build repository), leaving
the directory in place and new.

Decided by the mayor on 2026-12-11, as the answer a competent administrator gives, and named to
the operator, who can object.

## Decision

A check run refreshes the package lists of an apt host before it asks what an install would
change, says so, and that is the one thing it does to a host: it installs, removes and configures
nothing. Files a read needs for its own length (a role's stage, a signing request) are made and
removed again within the run and are not a change of the host.

- Where: once per host and run, after the OS gate and before the first role of every tier play of
  `converge.yml`, whatever `--tags` selects; and at the start of the plays of `fundament play`
  that install on a managed host. A host that runs no role (`hub_only`) and a host of another
  family are left alone.
- When: the lists are asked where the host holds none or its last successful refresh is older than
  an hour, the bound the product's other `apt` tasks use (`cache_valid_time`), so a real run asks
  the same lists. A refresh that fails leaves no record of success: the next run asks again.
- How it shows: the task's name says it changes only the lists, and a check run adds a line that
  the lists were refreshed. A check run does not count it among the changes a real run would make,
  since it made it; a real run counts it where a list differs.
- A host that cannot reach its package source fails this task by its name, in a check run and in a
  real run. The one exception is Proxmox's enterprise archive, which refuses a node without a
  subscription and which `fundament.virt.proxmox` disables later in the same run; it is a warning.
- dnf hosts: nothing. `dnf` fetches expired metadata itself when it resolves a transaction, a check
  run's included.
- The vendor sources a run adds itself (the roles with `apt_source`) are as the last mend made
  them: a check run writes none, so their install is announced and nothing asks for the package.

"A dry run changes nothing" held nowhere in the documents as a rule (a check run already writes
the public halves of missing secrets into the working tree); the converge guide's "a dry run on a
fresh host only announces an install" is corrected to say the lists come first.

## Consequences

- The first check run of a fresh Debian or Ubuntu image resolves its installs against lists it has
  just fetched.
- A fresh host whose image names a source it cannot reach fails here, also where the site declares
  a mirror that `base` would write later. The image's source has to be reachable once.
- `fundament.linux.base` no longer refreshes the cache on its own; the play's refresh replaces it.
- A host without `python3-apt` still stops a check run at its first `apt` task: the module refuses
  check mode there rather than install it, and a check run installs nothing.
- Implemented by `fundament.linux.apt_lists` (the module) and `fundament.linux.package_lists` (the
  role the plays include).

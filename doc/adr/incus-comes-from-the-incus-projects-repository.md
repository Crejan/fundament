---
id: incus-comes-from-the-incus-projects-repository
title: Incus is installed from the Incus project's package repository, never the distribution's
date: 2026-12-15
status: proposed
---

# Incus is installed from the Incus project's package repository, never the distribution's

## Context

Incus stays in the product as an option for a container host (the operator's direction of
2026-12-15; the cloud hub moves to a Proxmox node, which carries its guests in LXC). The role
`virt.incus_host` installed the distribution's `incus` and `incus-client`: Ubuntu 24.04 and later
and Debian 13 carry their own builds, of different age and with different package splits. The
Ubuntu 26.04 record lists them as `universe` ([ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md](ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md)).

The project's install page (linuxcontainers.org, "Installing Incus") names one repository as
providing "up to date and supported Incus packages" for Debian 11 to 13 and Ubuntu LTS 22.04,
24.04 and 26.04: the packager's `pkgs.zabbly.com/incus/<line>`, with the LTS lines `lts-6.0` and
`lts-7.0`, the feature line `stable` and `daily`. Read on 2026-12-15: each line serves `trixie` and
`noble`, its `InRelease` verifies with the key the page names (fingerprint `4EFC 5906 96CB 15B8
7C73 A3AD 82CC 8797 C838 DCFD`), the `Packages` index of `lts-6.0` and `lts-7.0` for `trixie` matches
the sha256 in the `InRelease`, and the `incus-base` and `incus-client` packages of `lts-6.0` carry
`incus.service` and `/usr/bin/incus`, as the role relies on.

## Decision

`incus_host` installs from that repository: `fundament.linux.apt_source` writes
`zabbly-incus.sources` for the host's `distribution_release` and the line `incus_host_line`, an LTS
line (`lts-6.0` by default, `lts-7.0` offered). The signing key is fetched from the project and
refused unless its text has the sha256 the role pins (`apt_source_key_sha256`, a new input of the
source role); a rotated key is a change of the product, compared with the fingerprint above first.
The distribution's package is no longer used. The feature line and the daily builds are not offered.

## Consequences

- A host that has the distribution's Incus keeps it: the install asks for presence, not a version.
  What a site does at its repin: `apt install incus incus-client` (the project's versions carry an
  epoch, so they win), then the run. No migration code: no site runs Incus today.
- A dry run of a host without the source announces the install, as for any vendor source;
  `incus_container` asks for the client binary, not apt, since a dry run writes no source.
- The first real install on a Debian 13 or Ubuntu host is not verified in the guest; the first run
  on one is the operator's.

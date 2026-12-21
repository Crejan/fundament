# base

What every managed host gets first: package prerequisites, on Ubuntu from 26.04 classic sudo, its
name and hosts line, time zone and locale, chrony on the model's time sources, the journal cap,
and on a machine masked sleep targets and e2scrub. Reboots nothing.

Inputs, bound by `bind_base`: the name, FQDN, realm, mirrors, zone, locale, the time sources
(`base_time_servers`, `_upstream`, `_allow`), `base_machine`, `base_names_by_node`,
`base_container_guest`. Class values: hostname and hosts line, journal cap, extra packages, apt
components and pockets (`doc/linux.md#base`).

Traps: a container guest (`base_container_guest`, LXC or Incus) shares its node's kernel clock
and cannot set it; the node is the host that disciplines it. Debian's unit starts chronyd in an
unprivileged container (its `ConditionCapability=CAP_SYS_TIME` sees the namespaced capability),
and chronyd then exits on the clock it may not set. So a container guest that serves time
(`base_time_allow`) runs chrony with `-x`, added to the distribution's options file, and serves
the node's clock; any other has no chrony, and base purges the one an earlier run installed,
with the product's drop-ins.

Where cloud-init is on the host, base places `/etc/cloud/cloud.cfg.d/zz-fundament-names.cfg` before
it writes the names, so a boot does not put the provider's metadata name back; a file of the image
sorting after it or the instance's user-data that still manages the name is a `WARNING:` naming
the files. The locale file is written only where its `LANG` line differs from the model's.

On Ubuntu base pins every package of its purge list out (`/etc/apt/preferences.d/fundament-purged`,
priority -1) before its first install, then purges them. A package that Depends on one of them
fails to install, by name; so the list never holds a package that a package of a product role
Depends on (`whoopsie-preferences` is not on it).

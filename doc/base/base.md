# The base role

`fundament.core.base` gives a managed host its package prerequisites, its
name, time zone and locale, its time sources, a journal cap and, on a
machine, its consoles, GRUB settings, masked sleep targets and e2scrub.
It reboots nothing. First row of the base profile
([index.md#order-and-why](index.md#order-and-why)).

Inputs: `meta/argument_specs.yml` (defaults in `defaults/main.yml`);
URL options and the bound set: `meta/fundament.yml`. Product constants:
`vars/main.yml` (package lists per family, the Ubuntu purge list, the
apt sources per distribution, chrony's paths, `base_chrony_makestep`, the
console speed, the sleep targets).

## What the binding emits

`bind_base` sets every bound option:

| Option | From |
|---|---|
| `base_host_name` | the model host name |
| `base_fqdn` | `query.fqdn` ([../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment)), `""` where none derives |
| `base_hosts_address` | `bindings.hosts_address`, only where `base_hosts_loopback` is false, else `""` ([below](#name-and-hosts-line)) |
| `base_mirror_debian`, `base_mirror_rhel` | `site.mirrors` per family, `""` when absent |
| `base_timezone`, `base_locale` | `site.timezone`, `site.locale`, each checked against the binding's pattern |
| `base_time_servers` | `servers.time_servers(site, host)` without the host's own addresses: a provider follows its upstream, never itself |
| `base_time_upstream` | on an `ntp` provider, the `upstream` of the `ntp` services it provides, in service order, each a DNS name or an IP address; else empty |
| `base_time_allow` | on an `ntp` provider, the prefixes of the segments of its `ntp` endpoints; else empty |
| `base_machine` | kind `machine` |
| `base_consoles` | on a machine, the hardware row's `consoles`, each checked as a tty with an optional speed |

The binding reads `base_hosts_loopback` as a resolved level value, the one
non-bound option it reads.

Plain options, set by class values: `base_set_hostname`,
`base_hosts_loopback`, `base_journal_cap`, `base_packages_extra`,
`base_grub_gfxmode`, `base_grub_timeout`, and for a mirror
`base_apt_components_debian`, `base_apt_components_ubuntu`,
`base_apt_pockets_debian`, `base_apt_pockets_ubuntu` (defaults: the
distribution's; [Mirror and sources](#mirror-and-sources)).

## Order of a converge

1. **Guard.** Every input is asserted to its grammar (one line, no leading
   `-`, the model's patterns for the bound ones), the mirror to a plain
   URL with no space, bracket, `=` or quote, so no apt source option can
   ride in with it, and, where `base_hosts_loopback` is false, an address
   that is a dotted quad outside `127/8` and `0/8` or an IPv6 address
   other than `::` and `::1` (the model refuses these already; the guard
   serves a direct caller), `base_grub_timeout` digits only
   ([../model/roles.md#integer-options](../model/roles.md#integer-options)).
   Then an OS family without a package list is refused.
2. **needrestart policy** (Debian family), before the first package task:
   list-only. The first install that pulls needrestart in would otherwise
   restart sshd under the run.
3. **Mirror and sources**, with a declared mirror or base's own sources
   file left from one ([below](#mirror-and-sources)).
4. **Packages.** Cache refresh after the sources changed, else when older
   than an hour; the operator CLI set per family plus
   `base_packages_extra`; on Ubuntu the purge list, both halves of every
   pair. `postfix` is never on it: the hypervisor's manager needs an MTA.
5. **Name and hosts line** ([below](#name-and-hosts-line)), time zone (the
   zone file must exist and be a regular file, or a link that resolves to
   one inside `/usr/share/zoneinfo`, as tzdata ships some names; then
   `/etc/localtime` links to it; `/etc/timezone` on Debian), locale file
   per family.
6. **Time.** chrony installed, its main file includes a drop-in directory
   (`confdir`), the drop-in carries the servers (`iburst prefer`), the
   upstream (`iburst`), `allow` lines and `makestep`; a unit drop-in
   restarts chrony whenever it stops, since a clock past Kerberos
   tolerance takes identity and shares down. No model source: the
   distribution's stay, reported.
7. **Journal cap**, one drop-in; no other role writes a journald size.
8. **Machine** (`base_machine`): GRUB graphics mode, `keep` payload and
   timeout; on the Debian family, with serial consoles, the GRUB serial
   terminal and the kernel `console=` list (`tty0` first, the hardware
   row's order after it: the last becomes `/dev/console` and shows the
   disk passphrase prompt). On RedHat, whose `GRUB_CMDLINE_LINUX` carries
   `root=`, serial consoles are reported, not written. A getty per serial
   console pinned to its speed; sleep targets masked; e2scrub masked
   where the root volume group has no free extent, read from the facts
   and `lvs`/`vgs`, since its reap then hangs every boot.

Handlers: chrony and journald restart, one GRUB regeneration per play
(`update-grub` or `grub2-mkconfig`), a systemd reload. No reboot handler
exists in the product.

## Name and hosts line

With an FQDN and `base_set_hostname`, `/etc/hostname` holds the FQDN and
`hostname` sets the running name only when the file changed. Never
`hostnamectl`: it hangs where `systemd-hostnamed` is masked. Without an
FQDN the static name stays and the role reports it.

The hosts line lists the FQDN first, then the short name, so `hostname -f`
answers the FQDN and GSSAPI finds its keytab entry. The resolver takes the
first line naming the host, so the names must be on one line only. The
core module `fundament.core.hosts_line` (`plugins/modules/hosts_line.py`)
writes it:

- it takes the names off every line whose address is another (a
  cloud-init or installer `127.0.0.1` line, `::1`, `127.0.1.1`, an
  installer's or a stale address line) and drops a line left with an
  address and no name;
- the first line of the address becomes the address, the names, then the
  other names it carried (an alias a vendor package resolves stays: not
  base's to remove); a later line of the same address keeps only its
  other names; with no such line the model line is appended;
- comments, blank lines and every name that is not the host's stay; it
  returns `removed`, one `{line, names}` per line it took a host name
  off (the line as it was, the names taken), the address's own line
  included when it carried a host name out of the model's order;
- the address must be an IP address; with `loopback: false` a loopback
  or unspecified one is refused, IPv4-mapped loopback included
  (`ipaddress`); a hosts file that is a link and a name that is not one
  word are refused.

Which address:

- `base_hosts_loopback` true (the default): `base_loopback_address`
  (`vars/main.yml`), with `loopback: true`.
- false (the product sets it on `hypervisor`, any class may):
  `base_hosts_address`, the model's address of the host, never a fact's.
  A cluster node needs its name on the address its cluster uses; a
  loopback line for it breaks the cluster stack's own lookup.
  `bindings.hosts_address` takes the host's attachment on its cluster's
  link segment; a host in no cluster takes its FQDN's attachment, since a
  single node also needs a non-loopback address. Neither: a `Refusal`
  ([index.md#refusals](index.md#refusals)), and the guard refuses an
  empty address; there is no fallback to the loopback line.

`hypervisor` also sets `base_set_hostname: false`: a node keeps its short
installer name.

## Mirror and sources

A mirror is a site's routing workaround, never a product default: without
`site.mirrors` the role leaves the distribution's sources alone, unless
base's own file (`base_apt_sources_file`) is left from an earlier mirror.
The fact `base_apt_render` decides: the Debian family, and a mirror or
that file present. With the file and no mirror base renders it again with
the distribution's main archive (`base_apt_sources.<distro>.main`, per
architecture) in place of the mirror, everything else as below. Why: the
distribution's entries left the vendor's files with the conversion, so
skipping the file would keep every host on a mirror the site removed.

- **RedHat family**: a declared mirror fails the host by name; this
  release rewrites no dnf repository.
- **Debian family** (`base_apt_render`): the distribution must be among
  `base_apt_sources` and the architecture among its security archives
  (x86_64, aarch64);
  the components and pockets must be names, `release` among the pockets.
  The distribution's archive keyring must exist as a regular file, or a
  link resolving to one inside `base_keyring_dir`. The role installs the
  libraries the sources module reads with (`base_apt_sources_libraries`,
  no cache refresh); a check-mode run that would have to install them
  reads and renders no sources and says so, since a dry run installs
  nothing. The role then reads
  the distribution's sources ([below](#reading-the-distributions-sources))
  and stops, naming the file and URI or the suite, when a deb822 vendor
  file names an archive besides the distribution's (move that entry to
  its own file) or a distribution entry carries a suite that is no pocket
  of the release (it would be lost). Then base converts the
  distribution's sources into one deb822 file (`base_apt_sources_file`):
  the main archive from the mirror (or the distribution's `main`) with
  the components and the pockets
  (`base_apt_pocket_suffix` maps a pocket to its suite), and the security
  archive from the distribution for the host's architecture (Ubuntu's
  ports host off x86_64), both `Signed-By` the archive keyring. Only the
  distribution's entries leave the vendor's one-line file; every other
  line stays. The vendor's deb822 file is removed only whole, and only
  when every URI of every stanza is the distribution's. Other files under
  `sources.list.d` (a node's vendor repositories) stay.

The pockets rendered are the role's inputs plus every pocket the host's
enabled distribution entries carried (security aside, which base always
renders), backports included. Both stanzas carry `Types: deb deb-src`
where any such entry had `deb-src` (`base_apt_types`), else `deb`. Base
reads its own file for both too, so a pocket or `deb-src` once rendered
stays on every later run. A site class value narrows one away only after
a hand edit removes it from `base_apt_sources_file`
([../decisions/2026-10-28-base-roles.md#decisions](../decisions/2026-10-28-base-roles.md#decisions),
entry 22).

### Reading the distribution's sources

`base_apt_sources.<distro>.archives` is the one home of "the
distribution's own archive": regular expressions a whole URI must match,
covering every archive host the stock installers and cloud images write
(the distribution's CDN and its fronts, the security host in its forms,
the installer's country mirrors, the cloud images' mirror lists, the
provider-regional subdomains). Why a set and not one URI: a stock host
whose entries name a country mirror or a cloud front must convert
without a stop, and the installer's country mirror is such an entry.

The core collection's module `fundament.core.apt_sources`
(`plugins/modules/apt_sources.py`) reads through the distribution's own
libraries, no regular expression over a file in a task: one-line files
with python3-apt's `SourceEntry` (`deb` and `deb-src`; a commented-out or
invalid line is no entry) and deb822 files with python3-debian's
round-trip parser (every URI of every stanza, `Types`, `Suites`,
`Components`, `Enabled`). The judgement and the conversion are the
module's own. A path that is a link is refused, and so is a field
repeated in one deb822 stanza: the round-trip parser refuses it, where
python3-debian's plain `Deb822` would keep the last silently, and apt
reads one of the two, so an entry is lost either way. Without either
library the module fails naming its package. The module runs on the
host's system Python, so both are apt packages, not part of the kit. The
dev environment's python-debian floor is therefore the python3-debian of
the oldest supported release (the root `pyproject.toml` names it); the
repeated-field refusal and the reads the module relies on were checked
on that version.

The libraries come through the sources the module is about to convert.
A host that lacks them and cannot reach its distribution's archive (the
case a mirror works around) stops at their install, apt naming the
package it cannot fetch, before any mirror is rendered: install
`python3-apt` and `python3-debian` by hand there, then converge. A stanza without `URIs` is an
entry with no URI, never the distribution's, so it is foreign and stops
the role. `deb` and `deb-src` entries alike are judged: their suites must
name pockets, and a pocket only a `deb-src` entry carried is rendered
too, since the conversion would lose it as well.

- `state: inspect` changes nothing and returns the entries, the pockets
  the enabled distribution entries carry and whether one carries
  `deb-src` (`deb_src`) (from `list_files`,
  `deb822_files` and base's own `own_files`, which are read for pockets
  only, never judged or removed), the suites that name no pocket
  (`unknown_suites`) and each deb822 file with a foreign URI (`foreign`:
  file and URI).
- `state: convert` removes the distribution's entries from the one-line
  files and a deb822 file only when all of it is the distribution's, else
  fails naming the file and the URI.

Because every source is `Signed-By` the distribution's keyring, an http
mirror is admitted (`signed`,
[../model/roles.md#url-options](../model/roles.md#url-options)); the
`apt-insecure` rule keeps the signature check from being switched off
anywhere in a role
([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface)).
Only the distribution's archive keyring is used; a keyring the site holds
as a checked file waits for a model entity, due before a vendor
repository is fetched over http
([../decisions/2026-10-28-base-roles.md#open](../decisions/2026-10-28-base-roles.md#open)).

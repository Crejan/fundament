---
id: hosted-directory-group-numbers-are-the-providers
title: On a hosted directory a group's POSIX number is the provider's, and the product sets none
date: 2026-12-08
status: accepted
---

# On a hosted directory a group's POSIX number is the provider's, and the product sets none

## Context

A hosted-ldap site's `identity.yml` may pin a group's `gid`, "as the provider holds it", inside the
provider entry's `id_range` ([../model/people.md](../model/people.md#a-hosted-directory)). A new
Google Workspace has no documented way to give a group a chosen number: no product play writes one
(`identity.onboard` writes users and their memberships) and the provider offers no field (below).
`ldap_client` renders `id_range` as SSSD's `min_id` and `max_id`, and SSSD ignores a group outside
them. If the provider's number lies outside, the group does not exist on a host, by name either,
and an access rule over it admits nobody.

### What the product does with a group's number today

Read in the sources on 2026-12-08.

| Use | What it needs |
|---|---|
| load: a pinned `gid` lies in `id_range`, the range onboarding also allocates uids from | the number |
| `ldap_client`: `min_id`, `max_id`, one range for users and groups | the number |
| login access, sudo grants, resource limits, polkit rules, seat helpers, the approval broker's `SupplementaryGroups`, the booking host's reading of the estate's group | the name, of a group SSSD accepts |
| VPN issuance and web gates | nothing on a host: they ask the provider's API or read a claim |
| a share's `group`, an SMB `force_group` | the name at converge; the files keep the number the serving host resolves, so server and clients need the same one, for as long as the files live |
| homes and scratch directories | the person's own group (gid = uid), no directory group |
| booked nodes (no directory client): the estate group's line in `extrausers` | the model's number, on the node only; the load requires it on every backend |
| the people page | shows it |

### What the provider documents (read on 2026-12-08)

- [Secure LDAP schema](https://knowledge.workspace.google.com/admin/apps/secure-ldap-schema): a
  group is `objectClass: top, groupOfNames, posixGroup`; its `gidNumber` is "The POSIX GID number
  for the group. This is a stable unique ID, but the group cannot be efficiently looked up by it."
  The page states no derivation, no range and no way to set it; what it says about numbers an
  administrator set through the Admin SDK is about users. A group also carries `objectSid`.
- [Directory API, Group](https://developers.google.com/workspace/admin/directory/reference/rest/v1/groups):
  no gid and no POSIX field.
- [POSIX groups deprecation](https://docs.cloud.google.com/identity/docs/deprecations/posix-groups):
  "you can no longer create new POSIX groups", "existing POSIX groups will be removed on or after
  September 26, 2025". It does not mention Secure LDAP.
- No range is published. One number seen elsewhere, in an error of
  [SSSD issue 7668](https://github.com/SSSD/sssd/issues/7668): "cannot find name for group ID
  706618022" (a user's primary or a group's, it does not say). The same issue reports searches by
  `uidNumber` that Google answered with nothing; one commenter wrote in November 2025 that it
  worked again.

Not verified: that a group carries a `gidNumber` today, how large it is, that it stays.

### What SSSD offers

Read in the manual pages of sssd 2.10.1 (Debian 13); nothing was run.

- `min_id`, `max_id`: an entry outside "is ignored", and the limits "affect even saving entries to
  cache". There is no separate range for groups; `max_id = 0`, the default, is no upper limit.
- `ldap_id_mapping` computes numbers from `objectSid`, "supports only ActiveDirectory objectSID
  mapping", and then ignores `uidNumber` and `gidNumber` for users too.
- `auto_private_groups`, which `ldap_client` sets, allows no uid and gid of the same number.
- A search base takes an LDAP filter.
- `sss_override group-add NAME --gid N` makes a local view for the `ldap` provider. "Overrides data
  are stored in the SSSD cache. If the cache is deleted, all local overrides are lost." The first
  one needs a restart. `override_gid` changes users' primary group only.

### Containers

A user namespace accepts "only the mapped values" in the calls that set group ids
(`user_namespaces(7)`). A container is unprivileged unless the model says otherwise, and the whole
map in the [Proxmox wiki's example](https://pve.proxmox.com/wiki/Unprivileged_LXC_containers)
covers the ids 0 to 65535. A number like the one above lies outside, so a login whose groups
include it is expected to fail there. Not tested. What another hypervisor's default maps was not
read.

### Options

| Option | Costs | Leaves open |
|---|---|---|
| **1. SSSD computes the numbers** (`ldap_id_mapping`) | every uid changes too: onboarded uids and file owners are ignored; documented for Active Directory only | whether it works against Google at all |
| **2. The model's numbers, written on each host** (`sss_override` by `ldap_client`) | state in each host's SSSD cache that is lost with it, silently; every file server and client must carry the same rows, so converge order matters; SSSD must still accept the provider's number first (inferred from the limits above), so the range is widened anyway; unmodelled groups keep theirs unless the group search is filtered to the model's | whether memberships at login show the overridden number |
| **3. The provider's numbers, as they are** | the site chooses no number; an unprivileged container with logins needs a map that covers them; a group deleted and made again has a new number, and its files must be re-owned | the numbers' size; lookups by number |
| **4. A group store of the site's own beside the provider** | SSSD domains are not expected to give one domain's user a group of another (not verified), so it takes a second NSS source and a copy of the memberships; a second place to administer people; against "one user store", which the load enforces | how memberships would stay live |

## Decision

Accepted by the operator on 2026-12-13: "(a), the product takes Google's numbers as they are, once
B12's probe shows each group carries one above 20999; otherwise you come back." Option 3. The
condition held for the one group read (below, "The reading").

On a hosted directory a group's number is the provider's. The product states, sets and overrides
none.

- A group in `identity.yml` takes no `gid` on a hosted-ldap site and the load refuses one. The
  exception is a booking estate's group: its `gid` stays required, is the number on the booked
  nodes only, and lies outside `id_range`.
- `id_range` keeps one meaning: the uids onboarding allocates and pins. `ldap_client` takes its
  `first` as `min_id`, so system ids stay out, and sets no `max_id`. A site states nothing new.
- `fundament check` reports an unprivileged container that runs the directory client on such a
  site: make it a VM or privileged, take its client away, or state an `idmap` that covers the
  numbers.

Why: the only use found that wants a number the model chose is the booked nodes', which stays. All
others want a name, or one number that is the same on every host, which the provider's is without
anything written per host. It is mostly removal.

Option 2 is the one to take instead if people must log in on unprivileged containers whose map the
site will not widen, or if files already owned by chosen numbers must keep them. For the containers
it also needs the group search filtered to the model's groups, and neither was tried.

## Consequences

- Without an upper limit, an account at the provider that onboarding never wrote resolves on the
  hosts under the provider's own uid. It logs in only if it is in an admitted group, as the
  provider's administrator decides; today the range is expected to hide it.
- Every group a person is in at the provider appears on the hosts, named in the model or not.
- A file's group may show as a number where the provider does not answer a lookup by number.
- Leaving the provider means re-owning the files its groups own.
- A site removes the `gid` of its groups. The pages that say a group is made at the provider with
  a POSIX gid, or pinned to one, change with the code: the model's people, group and cloud pages,
  `doc/cloud.md`, `doc/linux.md`, the repin guide and the broker's README.
- Directory and local sites are unchanged.

### The reading

Read on 2026-12-21, from a converge of a host that runs `ldap_client` against the provider (the
trial tool built from commit 915b1757): the report listed one group, an admitting role group, and
gave its `gidNumber` as a ten-digit number far above `max_id` and the site's whole `id_range`; the
host did not know the group (the number lay outside the range then in force, so SSSD ignored it),
and a search of the directory by that number was answered with one entry. So a group read there
carries a number above the range and the provider answers a lookup by it. Only that one group was
read: the others are shown by the group report of each later converge, which says where a number
lies (below `min_id`: ignored; inside the uid range: taken; above: admitted). What stays for a
person is the next converge's lines showing SSSD resolving a group by the provider's number, and
one login by group.

What shows it: the guest cannot show the real Secure LDAP, but the first converge of a host that runs
`ldap_client` with a real client certificate ("read group information" on for its LDAP client at
the provider) does: after the online probe the role reports one line per group the host admits
or a grant names, each starting `ldap_client group:`, and one line for a search by the first
number found. They give the host's `getent group` answer, the directory's `gidNumber` (read the
way the provider's
[testing page](https://knowledge.workspace.google.com/admin/apps/secure-ldap-connectivity-testing)
reads, with the certificate and no `-x`), where the number lies (below `min_id`, inside the uid range, above),
and whether a lookup by number is answered: one entry, or none. The lines are grepped from the
converge's output; nothing is run by hand.

A number below `id_range`'s `first` is ignored, and one inside `id_range` could be a uid's too:
either sends the decision back to the operator. A number above is the case the option rests on.
What stays for a person is comparing a later converge's numbers with the first (do they stay),
and `getent group <name>` with one login for what SSSD does with a number.

### The trial on a Proxmox node

Run on 2026-12-23 at product commit e1790f6fead388581fe7ed5ee3ae612a0607d284, on the trial machine
([../../tools/trial-host/README.md](../../tools/trial-host/README.md)): QEMU system emulation
without KVM, Debian 13 from a cloud image, then Proxmox VE 9.3.1 (kernel 7.0.14-36-pve) installed
by the product's `proxmox_install` on a model of a cloud hub. The site is the hosted-directory
fixture with the hub and four containers added; their template is Proxmox's `debian-13-standard`
by its `pveam` prefix, the storage a `dir`. Two containers (vmid 351, 352) state the three rows,
two (353, 354) are privileged. The product converged all of it (`fundament converge --limit
<hub> --at <hub>=...`, then `--tags fundament.virt.lxc_container` for the steps below).

Result: an unprivileged container with the three rows starts on a Proxmox node, and a person
whose primary group is 3000000001 and whose other group is 4294967294 logs in by sshd there, `id`
showing both numbers. Without the wide row the same login ends with an error. The hosted
directory itself was not asked (below).

1. The node's delegation. After the first converge (a model with the wide gid row and no uid row
   beyond the default block):

   ```
   $ cat /etc/subuid /etc/subgid
   debian:100000:65536
   root:100000:65536
   debian:100000:65536
   root:100000:65536
   # BEGIN MANAGED BLOCK: container id maps (fundament.virt.lxc_container)
   root:165536:4294801759
   # END MANAGED BLOCK: container id maps (fundament.virt.lxc_container)
   ```

   `/etc/subuid` holds no block (no uid row reaches beyond the default block) and `/etc/subgid` the
   one. The second converge changed nothing of the map: the delegation, the read of the lines, the
   base check and the write of the lines are all `ok` (`changed=3` of the run: the trial machine's
   own ssh door in the hub firewall, the rules' save after it, and the directory client's report of
   a directory it cannot reach). With the wide row dropped from both containers the next converge
   removed the block and left the two files as the first four lines above. In the run order the
   delegation stands before the lines are written and before the first start.

2. `pct create` and `pct start`. `pct config 351` prints the lines, so the removal of stale lines
   and the base check read real ones:

   ```
   net0: name=net0,bridge=vmbr1,gw=198.51.100.1,hwaddr=02:00:00:00:0c:01,ip=198.51.100.43/26,type=veth
   unprivileged: 1
   lxc.idmap: u 0 100000 65536
   lxc.idmap: g 0 100000 65536
   lxc.idmap: g 165536 165536 4294801759
   $ pct exec 351 -- cat /proc/self/gid_map
            0     100000      65536
       165536     165536 4294801759
   ```

   Both containers are `running`. A file the container's person owns shows as owner 101000 on the
   node, and the group number is the same on both sides (`ls -ln` through the container's init).

3. A person of a ten-digit group. The directory stand-in is a local group of that number in the
   container, not a served one: the kernel's map, `initgroups` and sshd's login are the same
   whoever serves the group, and a stand-in directory (a second server, its certificate, the
   client's) would show nothing more of the map. Inside the container:

   ```
   # groupadd -g 3000000001 provgrp; groupadd -g 4294967294 topgrp
   # useradd -m -g provgrp -G topgrp person1
   $ su -l person1 -c id
   uid=1000(person1) gid=3000000001(provgrp) groups=3000000001(provgrp),4294967294(topgrp)
   $ ls -ln /srv/prov        # written and read by person1
   -rw-r--r-- 1 1000 3000000001 6 Dec 23 05:40 note
   -rw-r--r-- 1 1000 4294967294 0 Dec 23 05:40 top
   $ ssh person1@127.0.0.1 'id; grep -E "^(Uid|Gid|Groups)" /proc/self/status'
   uid=1000(person1) gid=3000000001(provgrp) groups=3000000001(provgrp),4294967294(topgrp)
   Gid:  3000000001  3000000001  3000000001  3000000001
   Groups:  3000000001 4294967294
   ```

   The key lay in `/etc/ssh/admin_keys/person1`, where the product's sshd reads keys. A group
   outside every row (100000) is refused where it is used: `chgrp: changing group of
   '/srv/prov/note': Invalid argument`, `su: cannot set groups: Invalid argument`, and sshd logs
   `fatal: initgroups: person2: Invalid argument`. With the two base rows only, the same person's
   `su` and ssh fail the same way and the file's group shows as 65534. The second container holds
   the same map and gives the same `id`.

4. A changed map on an existing container.

   - A base moved to a node range that overlaps the wide row is refused at load: `host ct2
     placement: idmap gid rows 2 and 1 overlap on the node from 200000 to 265535; the kernel
     refuses a map whose ranges overlap, state each id once`.
   - A base moved to 70000, which overlaps nothing, loads and the converge refuses: `The id map
     of ct2 maps the ids 0-65535 by g 0 100000 65536, u 0 100000 65536 on this node, and the model
     says g 0 70000 65536, u 0 70000 65536. That base is set at creation, when the template is
     unpacked under it: state the base it has, or rebuild it (pct destroy 352, then converge); its
     state is on its datasets.` The delegation for 70000 was written before the refusal and stayed
     in both files until the next converge, which removed it.
   - A line `lxc.idmap: g 99999 99999 1` added by hand to `/etc/pve/lxc/352.conf` was removed by the
     next converge, which rebooted the container; the three lines of the model remained.

5. The finding on an unprivileged directory client. With the containers managed and the two base
   rows only, `fundament check` lists `host ct1: the directory client runs in an unprivileged
   container, and the hosted directory's group numbers are the provider's, which the container's
   id map does not hold, ...` (and the same for ct2), with the three rows in its text. With the
   three rows stated it lists nothing for either.

6. The same as privileged (`unprivileged: false`, no `idmap`). The model loads, `pct create` and
   `pct start` succeed, and `pct config 353` prints no `unprivileged` line and no `lxc.idmap`. Inside,
   `/proc/self/uid_map` and `gid_map` are `0 0 4294967295`, no delegation is written and a group of
   any number resolves without a map. What differs for the choice: the unprivileged container
   needs the three rows and the node's delegation (a block in `/etc/subgid`), its files carry the
   node's ids shifted by 100000 for the ids below 65536, and root there holds CAP_SETGID over
   every group on the node ([../virt.md#an-id-map](../virt.md#an-id-map)); the privileged one
   needs none of this and its root is the node's root.

Not shown: a real directory's answer through SSSD in the container (the ten-digit number came
from `/etc/group`; SSSD's own handling of it, `min_id` and the cache, is what the operator's login
shows at the first converge); a hardware node with ZFS-backed storage (the rootfs here is a raw
file on a `dir` storage, so the template's unpack under the base map on a subvolume is not shown);
speed. Two things the trial met outside the map and left as they are: a container with no `image`
loads and then fails the template task with a templating error, and a start of a container could be
followed by an attach before its init existed (`lxc-attach: Failed to get init pid`, once in four
starts, gone at the next run).

## Corrections

- 2026-12-22: the decision's "or state an `idmap` that covers the numbers" reads as if a site had to know the numbers. It does not: one identity row for the gids above the node's default block covers every number the provider can give (`{type: gid, inside: 165536, outside: 165536, count: 4294801759}`), beside the two base rows, because a site that states any row states the whole map. The decision stands.

- 2026-12-23: the context's "Not tested" on a login whose groups include a number outside a
  container's map is tested: on a Proxmox node it ends with `initgroups: Invalid argument`
  (the trial above). The decision stands.

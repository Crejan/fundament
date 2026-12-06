---
id: workstation-uplink-is-not-networkmanagers
title: A workstation's uplink is not NetworkManager's
date: 2026-12-06
status: accepted
---

# A workstation's uplink is not NetworkManager's

## Context

The context describes the product before this decision, as read on 2026-12-04 at commit 8175136d;
"today" means that state.

- `fundament.network.workstation_network` answers yes to every `org.freedesktop.NetworkManager.*`
  action for one group, that of the entitlement `network-admin`
  ([../model/groups.md#entitlements](../model/groups.md#entitlements)). Under
  [roles-and-entitlements-follow-one-naming](roles-and-entitlements-follow-one-naming.md),
  proposed, the rule names role groups beside it.
- The netplan renders every port with `renderer: NetworkManager`, the uplink included
  (`netconfig.netplan`), and `fundament.network.network_interfaces` writes a root-owned profile
  for a plain uplink with an empty `permissions=`. The product's one entry that keeps
  NetworkManager off a device is a BMC's USB gadget.
- So a holder can disconnect the uplink and change its addresses, routes and DNS servers.
- Not only a holder. NetworkManager's own polkit policy lets a user of a local session, in no
  group, disconnect a device or reapply changed settings to it (`network-control`), and in an
  active session switch networking off (`enable-disable-network`) [1]. By reading, neither the
  product's profile of the uplink nor NetworkManager asks for more [2].

### How the facts were read

For the draft, on 2026-12-04, by reading only: the product; the sources of NetworkManager 1.46.0 and
netplan 1.1.2 (upstream tags); the polkit rule and actions in Debian's `network-manager` 1.52.1; the
manual and the polkit actions of systemd 257; the pages named below. The earlier repository of
[one site] was not available: how it kept its uplink out of NetworkManager was not read, and the
operator's sentence is all that is known of it.

For the build, on 2026-12-06: the sources of Ubuntu 24.04's `network-manager` 1.46.0-1ubuntu2.9,
`netplan.io` 1.1.2-8ubuntu1~24.04.3 and `systemd` 255.4-1ubuntu8.19, and of Debian 13's
`network-manager` 1.52.1-1, `netplan.io` 1.1.2-7 and `systemd` 257.13-1~deb13u1, each from its
distribution's signed archive. "Measured" below is a run in a user and network namespace of a Debian
13 machine: both NetworkManagers, each with its netplan, from the unpacked packages, with polkit
switched off, on virtual Ethernet pairs; networkd and `systemd-resolved` 257.13. Nothing ran on a
workstation. Ubuntu 22.04, Ubuntu 26.04 and Debian 12 were not read.

## Decision

### The operator's decision

On 2026-12-04, asking for the draft; what stands in brackets replaces a name:

> Q1: write the short draft that keeps the uplink out of what ent-network-admin may change through
> NetworkManager, as at [one site] where lan0 was not managed by NetworkManager.

On 2026-12-06, answering it:

> the uplink is fixed; network-admin may change only the lab interfaces. So a, the uplink leaves
> NetworkManager. Take those words as the requirement of the right: what the draft lists as still
> open (a VLAN or other virtual device on the uplink, a route or name server that takes over the
> host's default path through a lab port) is measured against them. Close what goes beyond the lab
> interfaces where the product's configuration can; where it cannot, the docs state it as a limit.
> Bring a question only if closing it costs something the operator should weigh. Q2 a, durable.

**The requirement of the right.** A holder of `network-admin` changes the lab interfaces, every
port but the uplink and a bond uplink's members, and nothing else.

### 1. The way

| | A: the uplink is not NetworkManager's | B: a narrower polkit rule | C: a profile the holder cannot modify |
|---|---|---|---|
| Changes on the host | networkd brings the uplink up; NetworkManager is told never to manage it | the rule grants fewer actions, or fewer devices | the uplink's profile lists who may use it, or lies in a read-only directory |
| The uplink afterwards | no change through NetworkManager by anyone but root | no device or connection can be told apart | can still be taken down, and may not come up |
| Judgement | taken | not possible | does not hold |

**B.** A polkit rule sees the action, the subject, and the variables the asking program passes
(`action.lookup`) [3]. NetworkManager passes none: it calls polkit with empty details [4]. A rule
can only withhold a whole action. The actions that change the uplink are `network-control`,
`settings.modify.system` and `enable-disable-network`; without them nothing of the right is
left, and the first and the last are NetworkManager's own default for a local session, so the
rule would have to refuse them to everyone, for every port.

**C.** With `permissions=` NetworkManager refuses a user outside the list to edit, delete,
deactivate or reapply the profile, and to activate another over it while it runs [2][5]. It does
not hold:

- setting the device unmanaged is checked by polkit alone, not by the list, and so is switching
  networking off [2];
- a profile with a list is visible, and activated by itself, only while a listed user has a
  session [5]: an uplink listed for root would not come up at boot, and a holder's own profile for
  the port could;
- a profile in a read-only directory protects a file. The device actions and a second profile for
  the port are untouched by it.

**What is built.**

1. The netplan gives the uplink, and the member ports of a bond uplink, `renderer: networkd`. The
   network as a whole stays `NetworkManager`, so every other port is as before [6].
2. A file of the role names them in `[keyfile] unmanaged-devices+=interface-name:=<port>`, with the
   device types of 2.2. Netplan's
   own mark is not enough: for a networkd port it writes a udev rule `NM_UNMANAGED=1` [7], which
   NetworkManager lets a client overrule by setting the device managed or activating a profile on
   it. A device on the keyfile list cannot be made managed [8][9]. The BMC file sets the same key
   and appends too: set with `=` and read later, it would replace the list.
3. No NetworkManager profile for the uplink. A file an earlier converge left names an unmanaged port
   and does nothing.
4. DNS: networkd hands the uplink's servers to `systemd-resolved`, which the role installs and
   enables (on Ubuntu 22.04 it is part of the `systemd` package), and which NetworkManager is told to
   use for its ports too.
5. The uplink's stanza states what must not change with the renderer:
   - `dhcp-identifier: mac`. Reservations go by MAC; networkd's default identifier is built from a
     DUID [6].
   - `accept-ra: true`. networkd's default ignores advertisements on a host that forwards IPv6 [10].
   - in both DHCP override blocks, `use-domains: true`, so the search domain of the lease keeps
     applying, and a route metric of 90; for advertisements the same two by a drop-in on netplan's
     networkd unit, since netplan has no keys for them. No longer seeing the uplink, NetworkManager
     gives a wired port the metric 100 [11], which netplan's networkd default for DHCP equals and
     networkd's for advertisements, 1024 [10], loses against. With 90 the uplink stays ahead of
     another wired port and of Wi-Fi (600), and behind a VPN and WireGuard (50) [11].
6. The same drop-in gives the uplink every lookup that no other port's search domain claims
   (`Domains=~.`). NetworkManager, seeing no default route of its own, has `systemd-resolved` ask
   every other port's name servers for all names as well: measured, the server of a lab port with
   no default route was asked for every lookup; with the line, only for its search domain. A VPN or
   another port with a default route gets its search domains likewise, unless its profile asks for
   more (2.4).
7. networkd's units of the uplink are pinned: the role has netplan render the product's file alone
   in a scratch root and installs the uplink's units in `/etc/systemd/network`, where they win over
   netplan's of the same name under `/run`. netplan merges every file into one definition, and
   Ubuntu's NetworkManager writes and deletes netplan files for its clients [14], the product's
   definitions among them (2.8).
8. networkd keeps the routing rules it did not make: restarted with its default, it removed the rule
   of a NetworkManager profile on another port (measured).

A saved connection that puts a device on the uplink or on a bond member goes at the next converge,
where netplan states it: a file of Ubuntu's NetworkManager with such a `link`, `peer` or port list.
One netplan only carries through to NetworkManager, a macvlan for one, stays.

### 2. What the requirement reaches

Measured against "the lab interfaces and nothing else". **Closed** means the product's
configuration refuses it or undoes it; a **limit** is what a holder can still do, in plain words on
[../network.md#what-network-admin-reaches](../network.md#what-network-admin-reaches).

| Item | Verdict |
|---|---|
| 2.1 a device on top of the uplink: VLAN, macvlan | limit; closing by NetworkManager costs the lab ports |
| 2.2 a virtual device of its own with routes or name servers | WireGuard, dummy, loopback closed; the rest limit |
| 2.3 routes and routing rules through a lab port | limit |
| 2.4 name servers that ask for every lookup | they share them with the uplink, no more: limit; closing costs the lab ports |
| 2.5 the host name and NetworkManager's global DNS | closed |
| 2.6 a user in no group | closed by the product's rule; the distribution's own grant to `sudo` and `netdev` is a limit |
| 2.7 removing a bond uplink | undone within moments; the interruption is a limit |
| 2.8 NetworkManager's netplan files reaching the uplink's definition | closed for what brings the uplink up |

**2.1 A device on top of the uplink. Limit.** NetworkManager creates a child on a parent it does not
manage [2]; no setting refuses a profile by its parent. Measured: a VLAN and a macvlan on the
unmanaged uplink activate, the VLAN with a default route of metric 1. So a holder can put further
addresses on the uplink's wire, reach the VLANs the switch port carries, and send the host's traffic
through such a device. Listing the types `vlan` and `macvlan` as unmanaged would refuse it and every
VLAN and macvlan on a lab port with it. A filter of the product's own on what leaves the uplink
would be a new mechanism (an nftables egress rule on the parent dropped both children's frames,
measured on kernel 6.17; the hook needs kernel 5.16). Neither is built.

**2.2 A virtual device of its own.** WireGuard, dummy and loopback sit on no port and are **closed**:
their types stand on the unmanaged list, and a profile of them does not come up (measured on both
releases). The price lies outside the lab ports: no WireGuard connection through NetworkManager on
such a host for anyone; a tunnel `wg-quick` brings up for root is none of NetworkManager's.
**Limit:** a bridge is how lab ports are bridged, and with no port it still comes up with its
addresses and routes (measured on 1.52.1: the routes enter the table marked `linkdown`, which the
kernel uses unless told otherwise); so does a veth pair, which listing would not help while the
bridge stays. A VPN that is a NetworkManager plugin runs over a lab port with the routes it brings.

**2.3 Routes and routing rules through a lab port. Limit.** A profile states a default route with a
metric below the uplink's, a route for any prefix, the uplink's subnet and the controller's among
them, and routing rules with a priority of their own [12] (measured: metric 1 and priority 0 enter
the kernel). A default in NetworkManager's configuration applies only where a profile says nothing
[8]. A rule or table pinned outside NetworkManager can prefer the uplink for destinations the product
knows, but a more specific route beats a default, and which prefixes lie behind a lab port the model
does not say: no configuration tells a route a lab device needs from one that takes the host's
traffic. The metric of 90 keeps a lab port's own default route behind the uplink's: it guards against
accident, not intent.

**2.4 Name servers that take every lookup. Limit.** With the uplink claiming every lookup (item 6
of the way above) no profile takes them from it. A profile with a negative DNS priority or the search
domain `~.` still has `systemd-resolved` ask its servers for every lookup as well [12] (measured),
and an answer of theirs counts. A profile's own value beats NetworkManager's defaults. Closing it
means NetworkManager never configuring the resolver, so that no name server of a lab port or a VPN
is used at all. Not built. The uplink's claim has the same effect the other way round: a resolver
meant to take every lookup alone, a mesh client's or a VPN's, now shares them with the uplink's.

**2.5 The host name and the global DNS settings. Closed.** The polkit rule grants every action of
NetworkManager but `settings.modify.hostname` and `settings.modify.global-dns`, which stay with
NetworkManager's default, an administrator's authentication [1] (not measured: polkit was off).

**2.6 A user in no group. Closed** (Corrections, 2026-12-06). By NetworkManager's own polkit policy a
user of a local session keeps connections of their own (`settings.modify.own`), which can do what 2.1 to
2.4 describe, may connect, disconnect and reapply devices (`network-control`) and switch networking off
(`enable-disable-network`) [1]. The uplink is closed to them as to a holder. The product's rule now
demands an administrator's authentication for those three actions from everyone without the right: no
connection of one's own, no joining a Wi-Fi, no connecting, disconnecting or removing a device, no
networking off, without it. **Limit:** the distribution's own rule gives a member of `sudo` or `netdev`
at the seat `settings.modify.system` without authentication.

**2.7 Removing a bond uplink.** A bond is a software device, and NetworkManager's request to delete
one asks for `network-control` alone, not whether the device is managed [9] (measured on both
releases: `nmcli device delete` removed an unmanaged bond). Nothing in NetworkManager's
configuration refuses it. A udev rule of the role has networkd reload and take the members again
when the bond uplink goes (measured: those two commands rebuild it with networkd 257; the udev rule
itself has not run). **Limit:** the uplink is down until then, and again as often as it is asked for.
A plain uplink is a physical port and cannot be deleted.

**2.8 NetworkManager's netplan files. Closed** for what brings the uplink up. Ubuntu 24.04's
NetworkManager takes a connection file named `netplan-<id>` for netplan's definition `<id>` and
deletes that definition with it, and it imports a virtual device under its interface name. Measured
with 1.46.0: adding an unsaved connection named `netplan-<uplink>` and deleting it removed the
uplink's definition from the product's file, and a bond connection on a bond uplink's name hands the
definition to NetworkManager at the next `netplan generate`. With the units pinned in `/etc` networkd brings the uplink up regardless
(measured for the removed definition), and NetworkManager's list still names it; the next converge
restores the file. Once item 2.6 is closed, a user without the right cannot add or delete a connection
without an administrator, so what is left of this finding is a holder, who may do it for a lab port (the next
converge restores the file), and a member of `sudo` or `netdev` at the seat. A saved connection that makes `netplan generate` fail by taking the uplink's name
does not stop the boot, and the converge removes it. A saved connection with an MTU or wake-on-LAN
for the uplink's name makes netplan write a `.link` under `/run`, which udev would read only for a
port whose kernel name is already that name; not tried on a host.

### 3. Which hosts, and what a site states

- Every host whose netplan the product writes (`network_interfaces`, profile `network-endpoint`:
  class `workstation` and the classes that imply it), whether or not anyone holds the right. No
  parameter and no switch.
- A site states nothing new.
- A host with `network_managed: false` keeps the network its installer made; the grant reaches
  whatever carries its uplink there. Not covered.
- The netplan the product renders has no `wifis` key: an uplink that is a radio is not covered.

### 4. At a site's repin

Nothing to edit. The next converge rewrites the netplan and applies it, the SSH session surviving as
at any netplan change. What a site sees from then on:
[../operate/repin.md#a-workstations-uplink-leaves-networkmanager](../operate/repin.md#a-workstations-uplink-leaves-networkmanager).

## Consequences

- The check `a_workstations_uplink_is_not_networkmanagers` (`tests/network/test_host_network.py`)
  holds the derived files: the netplan gives the uplink and a bond's members to networkd, the
  unmanaged list names each and is only ever appended to, and the role writes no NetworkManager
  profile. That a real host refuses a holder is a check by hand
  ([../network.md#hand-check-the-uplink-of-a-workstation](../network.md#hand-check-the-uplink-of-a-workstation)).
- The sentence of [roles-and-entitlements-follow-one-naming](roles-and-entitlements-follow-one-naming.md)
  that nothing keeps the uplink out of NetworkManager describes the past.
- The right is still not safe to give to someone who must not be trusted with the host's traffic:
  2.1 and 2.3 redirect it or cut it off from the controller, across a reboot, after which no converge
  reaches the host and it is mended at the console; 2.4 answers its lookups.

### Not verified

No workstation ran this. Open until tried on one: that the uplink comes up under networkd with the
same lease and routes, alone and as a bond (the DHCP lease was not obtained in the runs; the
advertised IPv6 address and route were); that the switch on a running host keeps it reachable; that
both daemons share `systemd-resolved` on Debian; what the desktop and its programs do with a
disconnected NetworkManager; every refusal and permission as a user at the seat and as a holder,
polkit having been off; the udev rule of 2.7; Ubuntu 22.04, Ubuntu 26.04 and Debian 12 altogether.

1. NetworkManager, the polkit actions:
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/data/org.freedesktop.NetworkManager.policy.in.in>
2. NetworkManager, `nm-manager.c` (checks of device requests, activation, property writes, VPN base
   connection, parent devices, global state):
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/core/nm-manager.c>
3. polkit, the rules' `Action` and `Subject`: <https://polkit.pages.freedesktop.org/polkit/polkit.8.html>
4. NetworkManager, `nm_auth_manager_check_authorization`:
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/core/nm-auth-manager.c>
5. NetworkManager, `nm_settings_connection_check_visibility`:
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/core/settings/nm-settings-connection.c>
6. netplan, the YAML reference (`renderer`, `dhcp-identifier`, `accept-ra`, the DHCP overrides):
   <https://github.com/canonical/netplan/blob/1.1.2/doc/netplan-yaml.md>
7. netplan, `netplan_state_finish_nm_write`: <https://github.com/canonical/netplan/blob/1.1.2/src/nm.c>
8. NetworkManager.conf, `unmanaged-devices`, `managed` and `+=`:
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/man/NetworkManager.conf.xml>
9. NetworkManager, `_get_managed_by_flags` and `impl_device_delete`:
   <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/core/devices/nm-device.c>
10. systemd 257, `systemd.network(5)`, `IPv6AcceptRA=` and `[IPv6AcceptRA] RouteMetric=`:
    <https://www.freedesktop.org/software/systemd/man/257/systemd.network.html>
11. NetworkManager, `nm_device_get_route_metric_default`, in the file of [9]; netplan's default in
    <https://github.com/canonical/netplan/blob/1.1.2/src/networkd.c>
12. NetworkManager, `dns-priority`, `dns-search` and `routing-rules`:
    <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/libnm-core-impl/nm-setting-ip-config.c>
13. NetworkManager, the resolved plugin's `update`:
    <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.46.0/src/core/dns/nm-dns-systemd-resolved.c>
14. netplan, desktop integration:
    <https://github.com/canonical/netplan/blob/1.1.2/doc/netplan-everywhere.md>

## Corrections

- 2026-12-06: item 2.6 and its row in the table of section 2 were "limit; not built". They are
  **closed**. The requirement of the right stands as decided; what changes is the verdict. The mayor chose
  to close it on the operator's words quoted under "The operator's decision" ("Close what goes beyond the
  lab interfaces where the product's configuration can"): a user without the right who changes a lab
  port goes beyond them, and the product's polkit rule can close it. The rule of
  `fundament.network.workstation_network` returns `auth_admin_keep` for these actions to everyone who does
  not hold the right, and what a holder is granted is unchanged:

  | Action | Verdict for a user without the right |
  |---|---|
  | `settings.modify.own` | an administrator (was: yes, at the seat) |
  | `network-control` | an administrator (was: yes, at the seat) |
  | `enable-disable-network` | an administrator (was: yes, at the seat); it takes down the lab ports `network-control` now guards |
  | `settings.modify.system`, `reload`, `checkpoint-rollback`, `settings.modify.hostname`, `settings.modify.global-dns` | as NetworkManager's policy has them: an administrator; but the distribution's rule gives `settings.modify.system` to a member of `sudo` or `netdev` at the seat |
  | `enable-disable-wifi`, `-wwan`, `-wimax`, `wifi.scan`, `wifi.share.*`, `enable-disable-statistics`, `enable-disable-connectivity-check` | left as they are: a radio, a scan and a setting of NetworkManager's own touch no port of the lab, and no device of the lab's changes through them |

  Measured on 2026-12-06 with polkit on: `polkitd` 126-2 of Debian 13 in a user and mount namespace, with the
  policy of `network-manager` 1.52.1-1, the product's rule rendered for the fixture workstation, and the
  distribution's two rules. The sessions were files under `/run/systemd` (a seat and a user state each),
  not `systemd-logind`; polkit was asked by `CheckAuthorization` for a process of each user. Subjects: at the
  seat a user in no group, a holder, a member of `netdev`, a member of `sudo`; a user whose session is not
  the active one; over SSH a user in no group and a holder; a process in no session. Every column of a
  holder equals the one of the rule before; every user without the right gets an administrator for the three
  actions, at the seat and over SSH. The same run measures 2.5: a holder is asked for an administrator for
  `settings.modify.hostname` and `settings.modify.global-dns`. The policy and the rule of Ubuntu 24.04's
  `network-manager` 1.46.0-1ubuntu2.9 equal Debian 13's, action by action (package from the signed archive).
  Not run: NetworkManager itself under this polkit (the namespace has one user id, and NetworkManager lets
  root through without asking polkit [15]); which action a command asks for is read from the source of
  1.52.1: a connection with the caller as its one permitted user asks `settings.modify.own`, any other
  `settings.modify.system`. So `nmcli connection add` without `connection.permissions` asked an administrator
  before this change already. The desktop's dialog and the text of the failure without an agent are not
  seen. The difference between `auth_admin` and `auth_admin_keep` was not looked at; ubuntu 22.04, 26.04 and
  Debian 12 were not read.

15. NetworkManager, `nm_auth_manager_check_authorization` ("succeeding for root"):
    <https://gitlab.freedesktop.org/NetworkManager/NetworkManager/-/blob/1.52.1/src/core/nm-auth-manager.c>

- 2026-12-06: items 2.1 and 2.6 stated limits that are **closed**. The requirement of the right stands as
  decided; what changes are two verdicts. The mayor chose to close both on the operator's words quoted
  under "The operator's decision" ("Close what goes beyond the lab interfaces where the product's
  configuration can").
  - **2.1 a device on top of the uplink.** The statement that a filter on what leaves the uplink "would be
    a new mechanism" and that "neither is built" is wrong now: the role `network_interfaces` loads an
    nftables table `netdev fundament_uplink_egress` on the egress of each port the uplink leaves by (the
    port, or a bond's members), from `fundament-uplink-egress.service`, ordered before networkd and
    NetworkManager. It drops a frame with a VLAN tag and a frame whose source MAC is not the uplink's,
    but a bond member's LACP and LLDP. A VLAN or a macvlan on the uplink can still be created through
    NetworkManager and sends nothing; one on a lab port is untouched. The verdict is closed, with the kernel
    needed as the stated limit: the hook is the kernel's from 5.16, so on an older running kernel the role
    says so and loads nothing, and the item stays a limit there.
  - **2.6 a member of `sudo` or `netdev`.** The product's rule returns `auth_admin_keep` for
    `settings.modify.system` too to everyone without the right, and its file name sorts before the
    distribution's. In the table of the first correction the last row now reads: `settings.modify.system`
    an administrator for every user without the right, a member of `sudo` or `netdev` at the seat
    included; `reload`, `checkpoint-rollback`, `settings.modify.hostname` and `settings.modify.global-dns`
    as NetworkManager's policy has them.

  Measured on 2026-12-06 on a Debian 13 guest, kernel 6.17.2, nftables 1.1.3, in a user and network
  namespace of the test's own (a veth pair, a bond of two veth ends in active-backup, a VLAN and a macvlan
  on top, a raw socket for the control frames; counters of the table's rules and the sender's errno):
  - untagged frames of the uplink's own address pass; a VLAN child's frames and a macvlan's are dropped
    and counted, a plain port as a bond uplink hooked on its members (the hook on the bond device and on a
    member both drop the VLAN child's frames, the tag being the frame's metadata at the hook);
  - a frame with a foreign source MAC and an IP ethertype is dropped and refused to the sender (ENOBUFS);
    the same frame with the LLDP or the slow-protocol ethertype passes. Without that exemption an
    802.3ad bond's member's LACPDUs, sent with the member's permanent address, hit the source rule
    (five in four seconds, with a peer bond on a veth);
  - the hook returns when a deleted port is created again under its name (counters rose after);
  - `nft -c -f` of the rendered file passes with the port present and absent, and loading the file twice
    gives the same table;
  - polkit reads the rule files "in lexical order based on the basename of each file", both directories
    together (`polkit(8)` of `polkitd` 126-2, Debian 13); the distribution's rule is
    `org.freedesktop.NetworkManager.rules` (`network-manager` 1.52.1-1), so `50-network.rules` is first.
    The rendered rule and that file were evaluated together for a holder, a user in no group, and a member
    of `sudo`, of `netdev` and of both `sudo` and the holder's group, over every action of the first
    correction's table and three of the actions left alone: a user without the right gets
    `auth_admin_keep` for the four asked actions, a holder `yes` for all but the two on the machine, the
    others unchanged. That evaluation runs the two rules' JavaScript in node against a stand-in for
    polkit's `addRule`, `Result` and the first-answer rule; the packages' files came from Debian's signed
    archive and were unpacked into a scratch directory, nothing installed.

  Not verified: any real workstation; the filter on a real NIC and its driver (offloads); the boot order,
  that the unit loads before networkd takes the uplink; a bond with LACP against a switch; the unit and
  the converge's first run and a pinned rename; NetworkManager under the
  filter; polkit and NetworkManager themselves for `settings.modify.system` (this session ran neither, nor
  the distribution's rule beyond reading it); Ubuntu 22.04, 24.04 and 26.04, and Debian 12, for the kernel
  (the version only) and for `CONFIG_NETFILTER_EGRESS`.

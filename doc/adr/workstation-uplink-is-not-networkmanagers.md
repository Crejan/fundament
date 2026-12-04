---
id: workstation-uplink-is-not-networkmanagers
title: A workstation's uplink is not NetworkManager's
date: 2026-12-04
status: proposed
---

# A workstation's uplink is not NetworkManager's

## Context

The context describes the product as read on 2026-12-04 at commit 8175136d; "today" means that
state.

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

On 2026-12-04, by reading only: the product; the sources of NetworkManager 1.46.0 and netplan 1.1.2
(upstream tags); the polkit rule and actions in Debian's `network-manager` 1.52.1; the manual and
the polkit actions of systemd 257; the pages named below. Nothing ran on a host. The earlier
repository of [one site] was not available: how it kept its uplink out of NetworkManager was not
read, and the operator's sentence is all that is known of it.

## Decision

### The operator's decision, 2026-12-04

In the operator's words; what stands in brackets replaces a name:

> Q1: write the short draft that keeps the uplink out of what ent-network-admin may change through
> NetworkManager, as at [one site] where lan0 was not managed by NetworkManager.

Everything below is proposed. This record builds nothing.

### 1. The ways

| | A: the uplink is not NetworkManager's | B: a narrower polkit rule | C: a profile the holder cannot modify |
|---|---|---|---|
| Changes on the host | networkd brings the uplink up; NetworkManager is told never to manage it | the rule grants fewer actions, or fewer devices | the uplink's profile lists who may use it, or lies in a read-only directory |
| The uplink afterwards | no change through NetworkManager by anyone but root | no device or connection can be told apart | can still be taken down, and may not come up |
| Judgement | recommended | not possible | does not hold |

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

**A in detail.**

1. The netplan gives the uplink, and the member ports of a bond uplink, `renderer: networkd`. The
   network as a whole stays `NetworkManager`, so every other port is as today [6].
2. A file of the role names them in `[keyfile] unmanaged-devices+=interface-name:<port>`. Netplan's
   own mark is not enough: for a networkd port it writes a udev rule `NM_UNMANAGED=1` [7], which
   NetworkManager lets a client overrule by setting the device managed or activating a profile on
   it. A device on the keyfile list cannot be made managed [8][9]. The BMC file sets the same key
   with `=`, which, read later, would replace the list; it appends too.
3. No NetworkManager profile for the uplink: the template and its task go. A file an earlier
   converge left names an unmanaged port and does nothing.
4. DNS: networkd hands the uplink's servers to `systemd-resolved`, which the role installs and
   runs (Debian's netplan package only suggests it), and which NetworkManager is to use for its
   ports too.
5. The uplink's stanza states what must not change with the renderer:
   - `dhcp-identifier: mac`. Reservations go by MAC; networkd's default identifier is built from a
     DUID [6].
   - `accept-ra: true`. networkd's default ignores advertisements on a host that forwards IPv6 [10].
   - a route metric of 90, in both DHCP override blocks, and the same for advertised routes by a
     drop-in on netplan's networkd unit, since netplan has no key for it. No longer seeing the
     uplink, NetworkManager gives a wired port the metric 100 [11], which netplan's networkd
     default for DHCP equals and networkd's for advertisements, 1024 [10], loses against. With 90
     the uplink stays ahead of another wired port and of Wi-Fi (600), and behind a VPN and
     WireGuard (50), as today [11].

The polkit rule stays as it is. The protection is not in the rule, so it holds for one group, for a
list of role groups, and against a user in none. After it, `nmcli` cannot manage the uplink,
activate a profile on it or make it a port of a bridge [2], switching networking off leaves it
alone, and networkd's own polkit actions ask for an administrator.

### 2. What a holder can still change: it stays

Through any other port (a second NIC, Wi-Fi, a USB adapter, a phone's tether):

- a default route with a metric below the uplink's, a route for any prefix, the uplink's subnet and
  the controller's among them, and routing rules of the profile's own [12];
- name servers that take every lookup, by a negative DNS priority or the search domain `~.` [12].

No second port is needed. A WireGuard or dummy profile carries routes and name servers, and a VLAN
or macvlan profile on top of the uplink puts further addresses on its wire: NetworkManager creates
such a child on a present parent without asking whether it manages the parent [2]. The host name
and NetworkManager's global DNS settings stay in the grant as well (1.46.0 does not hand the latter
to `systemd-resolved` [13]).

So a holder can still redirect the host's traffic and names, and cut it off from the controller,
across a reboot; then no converge reaches it and it is mended at the console. Part of this is open
to a user in no group too, by NetworkManager's default for a profile of their own
(`settings.modify.own`) [1]. This record does not close that. Configuring routes and name servers of
connections **is** the right, and polkit cannot tell one connection from another (B). What A gives:
the uplink's link, its addresses and what its DHCP and router hand out are changed by root alone,
and neither a slip in the network menu nor "networking off" takes the machine off its network. It
does not make the right safe to give to someone who must not be trusted with the host's traffic.

### 3. Which hosts, and what a site states

- Every host whose netplan the product writes (`network_interfaces`, profile `network-endpoint`:
  class `workstation` and the classes that imply it), whether or not anyone holds the right. No
  parameter and no switch.
- A site states nothing new.
- A host with `network_managed: false` keeps the network its installer made; the grant reaches
  whatever carries its uplink there. Not covered.
- The netplan the product renders has no `wifis` key: an uplink that is a radio is not covered.

### 4. At a site's repin

Nothing to edit. The next converge rewrites the netplan and applies it, with the session surviving
as at any netplan change. From then on, on every such host:

- NetworkManager does not count the uplink and, with no other connection of its own, reports the
  machine as disconnected [2]: its network menu has no wired connection to show, and a program
  that asks NetworkManager may take the machine as offline;
- a VPN that is a NetworkManager plugin (OpenVPN, IPsec) does not start while no connection of
  NetworkManager's carries a default route [2]. A WireGuard profile does;
- the host's autoconfigured IPv6 address and its DHCPv6 identity may differ from before;
- a boot with the uplink's cable out waits for networkd's wait-online.

### Questions for the operator

**Q1. Does the uplink leave NetworkManager, at this price?**
About: today the holders of `network-admin`, and for part of it any user at the machine, can
change a workstation's uplink. Where: `network_interfaces` and `netconfig.netplan`, sections 1, 2
and 4.
Options: (a) A, on every host whose netplan the product writes; routes and names stay changeable
through other ports and virtual devices, and the entitlement's texts say so. (b) Nothing changes:
the right goes on including the uplink.
Recommendation: (a). It is the one way of the three that holds.
Consequence of (a): nobody but root changes the uplink through NetworkManager; the desktop shows
the machine without its wired connection and some programs may think it offline; plugin VPNs do
not start over the uplink alone; and a holder can still redirect the host's traffic, which matters
where a whole role holds the right.
Blocked: building it.

**Q2. Is the check durable?**
About: the check the build writes. Where: the netplan and the NetworkManager files of a host.
Options: (a) `a_workstations_uplink_is_not_networkmanagers`: on every host whose netplan the
product writes, the netplan gives the uplink and a bond's members to networkd, the unmanaged list
names each of them, and no NetworkManager profile for them is written. (b) None.
Recommendation: (a). Consequence: it is a check of the derived files; that a real NetworkManager
refuses the holder stays a check by hand. Blocked: nothing; no test now.

## Consequences

Under A, to build: `netconfig.netplan` (renderer and the keys of item 5); `network_interfaces`
(the unmanaged file, the BMC file's `+=`, the metric drop-in, `systemd-resolved`, the profile's
template and task gone); the `description` and `user_text` of `network-admin` in the catalogue, the
rule's comment, both role READMEs, [../network.md#interfaces](../network.md#interfaces),
[../model/groups.md#entitlements](../model/groups.md#entitlements), the router advertisement text
of [../model/hosts.md#router-advertisements](../model/hosts.md#router-advertisements) and the
snapshots. The sentence of the roles record that nothing keeps the uplink out of NetworkManager
then describes the past.

Proposed text for `user_text`: "You may change network connections without a password. The
machine's own wired connection is not among them, but what you set up can still redirect the
machine's traffic and name lookups."

### Not verified

No host, NetworkManager, netplan, networkd or resolver ran. Every statement about what is refused or
still possible is read from source or manual, of the versions named. What Ubuntu or Debian patch was
not read, apart from Debian's one polkit rule (groups `sudo` and `netdev` of an active local session
change system connections without a password); NetworkManager newer than 1.46.0 was read for that
rule and the actions' defaults only, and systemd older than 257 not at all. Open until tried on a
host: that the uplink comes up under networkd with the same lease and routes, alone and as a bond;
that the switch on a running host keeps it reachable; that both daemons share `systemd-resolved` on
Debian; that no netplan file Ubuntu's NetworkManager writes for a connection a holder makes [14]
reaches the uplink's networkd definition; what the desktop and its programs do with a disconnected
NetworkManager; the refusals of section 1, as a user at the seat and as a holder.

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
9. NetworkManager, `_get_managed_by_flags`:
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

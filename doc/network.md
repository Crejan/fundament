# fundament.network

*Explanation.*

A host's interfaces, neighbours, clocks and tunnels, and the firewall appliance over its API. Rows,
phases, predicates and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the derivations in
`fundament_model.netconfig` and `fundament_model.opnsense`. Options of each role:
`meta/argument_specs.yml`; bound options: `meta/fundament.yml`; traps: each role's README.

| Role | Profile, row | Page section |
|---|---|---|
| `interface_pinning` | `hypervisor`, predicate `network_managed`, `os`; included by `network_interfaces` | [Interfaces](#interfaces) |
| `network_interfaces` | `network-endpoint`, predicate `network_managed`, `os` | [Interfaces](#interfaces) |
| `workstation_network` | `network-endpoint`, `service` | [Interfaces](#interfaces) |
| `ptp` | `network-endpoint`, `service`, tag `ptp` | [ptp](#ptp) |
| `lldp` | `network-machine`, predicate `machine`, `observe` | [lldp](#lldp) |
| `roaming_uplink` | `hypervisor`, predicate `roaming_uplink`, `os` (no `after`: it sorts behind the baseline) | [roaming_uplink](#roaming_uplink) |
| `wireguard` | `base`, predicate `wireguard_interfaces`, `os`, after `fundament.linux.boot` | [Tunnels](#tunnels) |
| `wg_fallback_ssh` | `network-fallback`, `access`; `base`, predicate `ikev2_responder`, `access`; before `cloud_hub_firewall` and `ufw_base` | [Tunnels](#tunnels) |
| `opnsense_bootstrap` | `firewall`, predicate `router_vm`; playbook only | [The appliance](#the-appliance) |
| `opnsense_converge` | `firewall`; playbook only | [The appliance](#the-appliance) |
| `opnsense_captive_portal` | `firewall`, predicate `captive_portal`; playbook only | [The appliance](#the-appliance) |
| `mesh_peer` | `base`, predicate `mesh_peer`, `service` | [The mesh peer](#the-mesh-peer) |
| `netbird_inventory` | playbook only | [The mesh's management](#the-meshs-management) |
| `netbird_converge` | playbook only | [The converge](#the-converge) |
| `dns_zone` | `base`, predicate `dns_zone_provider`, `service` | [Dynamic zones](#dynamic-zones) |
| `ikev2_responder` | `base`, predicate `ikev2_responder`, `service` | [The IKEv2 responder of a Linux host](#the-ikev2-responder-of-a-linux-host) |
| `unbound_resolver` | `base`, predicate `dns_resolver`, `service` | [The resolver of a Linux host](#the-resolver-of-a-linux-host) |
| `unbound_stub_zones` | `base`, predicate `zone_resolver`, `service`, after `unbound_resolver` | [Dynamic zones](#dynamic-zones) |
| `split_dns` | `base`, predicate `split_dns`, `service`, after `unbound_resolver` and `unbound_stub_zones` | [Which resolver the hosts of a cloud part ask](#which-resolver-the-hosts-of-a-cloud-part-ask) |

Classes: `workstation` carries `network-endpoint`; `managed` carries `network-machine` on debian and
ubuntu; `hypervisor` carries the pins and, on a travelling node, the roaming uplink; its
`/etc/network/interfaces` is `fundament.virt.proxmox`'s ([virt.md](virt.md#proxmox)). `wireguard-fallback`
is a class a site gives a host; a tunnel needs none, `base` carries `wireguard` on a host with a wireguard interface.

## Interfaces

`fundament_model.netconfig.pins` gives each physical port a match (MAC, else driver and type, else
original name) and its coalescing. A bond, a bridge and a BMC's own NIC are never pinned. On a hypervisor
the class sets `interface_pinning_match_type`, `_remove_installer_links` and `_rebuild_initramfs`.

`netconfig.netplan` renders the `network` key: the uplink (`hostnet.uplink_of`: the flagged interface,
else the one lease) with DHCP on both families and `critical`; a bond with its pinned MAC and
`network_interfaces_bond_parameters`; every other port only when the model declares an address, `dhcp` or
`mtu`, then `optional`. An address comes from a static attachment or the interface's own `static`; both
on one port fails the binding. A host with no uplink is a refusal. A port with no stanza stays the
user's.

**The uplink is not NetworkManager's**
([adr/workstation-uplink-is-not-networkmanagers.md](adr/workstation-uplink-is-not-networkmanagers.md)).
The uplink, and the member ports of a bond uplink, are `renderer: networkd`; every other port is
NetworkManager's. The role makes that hold:

- `/etc/NetworkManager/conf.d/zz-fundament-uplink.conf` names them in `unmanaged-devices`, which no
  client of NetworkManager can overrule, with the types `wireguard`, `dummy` and `loopback`. Any other
  file that sets that key appends (`+=`), or it replaces the list.
- Their networkd units are rendered from the product's netplan file alone and pinned in
  `/etc/systemd/network`, where no netplan file a client of NetworkManager writes or deletes reaches
  them. The uplink's drop-in keeps its advertised routes ahead of another wired port (metric 90, as its
  DHCP routes), its advertised search list, and every lookup no other port's search domain claims.
- `systemd-resolved` resolves for networkd and NetworkManager alike, and networkd leaves the routing
  rules of NetworkManager's profiles alone.
- A udev rule has networkd rebuild a bond uplink that was removed.

**Nothing tagged or foreign leaves the uplink.** NetworkManager puts a VLAN or a macvlan on a device it
does not manage, so a holder of `network-admin` would reach further addresses on the uplink's cable and
the VLANs its switch port carries. The nft table `netdev fundament_uplink_egress`
(`/etc/fundament/uplink-egress.nft`), loaded by `fundament-uplink-egress.service`, hooks the egress of
each port the uplink leaves by, the port itself or a bond's members, and drops

- every frame with a VLAN tag (802.1Q or 802.1ad), and
- every frame whose source MAC is not the uplink's (the model's `mac` of the uplink port, or of the bond),
  but for LACP and LLDP, which a bond's member sends with its own address.

The unit is ordered before `network-pre.target`, networkd and NetworkManager, and wants the ports' device
units, so the uplink is never up without it; a stopped unit keeps the filter, and a port that disappears
and comes back is hooked again. What a device on top of the uplink sends is dropped, so a default route
through one cuts the machine off from the network, as a route through a lab port can (below). Lab ports
are not hooked: VLANs and macvlans there stay possible. The model states no VLAN, bridge or guest port on
a workstation's uplink, and the netplan the product renders has none, so there is nothing to exempt; a
device the netplan began to put on the uplink would be dropped until the filter derives its exemption
from the model (a test holds the netplan's keys).

It needs kernel 5.16 or later, the first with the nftables egress hook, and an `nft` that knows the hook;
it ran only with Debian 13's nftables 1.1.3 on kernel 6.17. By the releases' kernels, not run on any of
them: Debian 13 (6.12) and Debian 12 (6.1) have it;
Ubuntu 24.04 (6.8) has it; Ubuntu 22.04 has it only on a hardware-enablement kernel, its first being 5.15;
Ubuntu 26.04 was not read. Where the running kernel is older the role says so in the converge output and
loads nothing: a VLAN or macvlan on the uplink then stays a limit, as it was before. Where the kernel is
new enough but built without the hook, the unit fails and the converge stops there.

`netconfig.uplink_egress` derives the ports and the MAC. The uplink port needs a `mac`; a bond's is
pinned to member 0's already. Before it loads the filter the converge compares the model's MAC with the
ports' own and refuses where they differ: a wrong MAC would cut the machine off with nothing to reach it
again. After a NIC is replaced, change the model's `mac` first. The drops are counted:
`nft list table netdev fundament_uplink_egress`.

The role removes every other file in `/etc/netplan`, so that an installer's or cloud-init's cannot fight
the product's. It keeps what NetworkManager saved: on Ubuntu 24.04 a connection a user saves lives as
`/etc/netplan/90-NM-<uuid>.yaml` and nowhere else; the NetworkManager of Debian 12 and 13 and of Ubuntu
22.04 keeps it under `/etc/NetworkManager`, which the role does not clear. A saved file goes all the same
when a definition in it bears the name of a port with a stanza (the uplink, a bond and its members, a port
the model gives an address, `dhcp` or `mtu`) or matches that name, or puts a device on the uplink or a
bond member (a VLAN there, a peer or port list naming it): a user's change to such a port, or a further
connection for it, lasts until the next converge. A saved connection that names no port, or names one by
its MAC only, stays; NetworkManager cannot bring it up on the uplink.

`workstation_network` grants the NetworkManager actions to the group of the entitlement
`network-admin` ([model/groups.md#entitlements](model/groups.md#entitlements)) and, on a directory site,
to the roles that [hold](model/groups.md#what-a-role-holds) it, but for the two on the machine's host
name and global DNS settings, which still ask for an administrator. Everyone else asks an
administrator for `settings.modify.own`, `settings.modify.system`, `network-control` and
`enable-disable-network`, a member of `sudo` or `netdev` included: the rule is read before the
distribution's, which would admit them to `settings.modify.system` at the seat.

Inputs. `network_interfaces`, bound by `bind_network_interfaces`: `_pins`, `_netplan`, `_uplink`, `_egress`; by level:
`_bond_parameters`, `_unmanage_bmc_nic`. `interface_pinning`: `_pins` (bound by `bind_interface_pinning` on
a hypervisor, passed by `network_interfaces` otherwise), `_match_type`, `_remove_installer_links`,
`_rebuild_initramfs`. `workstation_network`: `_groups`, bound by
`bind_workstation_network`.

Traps:

- A bond's MAC is pinned to member 0's, or the lease, the reservation and the directory record move across
  reboots.
- A rename applies on the next reboot, never live; on a host without a console drive it from the BMC's
  serial. A stale `10-<old>.link` matching the MAC outranks the new pin, so orphans go.
- A typo in a MAC renders a `.link` udev ignores, and the netplan names a NIC that never appears: refused.
  A driver not yet loaded is no failure.
- A non-critical uplink can lose its lease during the apply. `netplan apply` drops the session: async,
  reset, wait, read the job; check mode skips it.
- NetworkManager reading its unmanaged list before netplan has handed the uplink to networkd would
  leave the uplink to nobody: the file notifies no reload, the apply restarts both daemons.
- `wg-quick` and other tunnels set up by root are untouched; a WireGuard connection of NetworkManager
  does not come up on such a host, for anyone.
- A file removed from `/etc/netplan` takes its connection with it at the next apply or boot, a saved Wi-Fi
  key included: NetworkManager's profile under `/run` is generated from it.
- A secondary stanza is `optional`, or an unplugged cable holds the boot. `dhcp` there is IPv4 only: an
  advertisement on an experiment port must not add a default route.
- Router advertisements: the netplan writes `accept-ra: true` on the uplink, which takes them, as on a
  segment with `slaac: true` (`model/README.md`, segments). An address a host
  autoconfigures there is no model address: no DNS record, no firewall rule, no flow follows from it
  ([model/hosts.md#router-advertisements](model/hosts.md#router-advertisements)).
- A cutover of the uplink to a bond wants a dead man's switch (an `at` job restoring the old netplan).

### What network-admin reaches

The right is meant for the lab ports: every port but the uplink and a bond uplink's members. The uplink's
own configuration is root's: no connection changes its addresses, routes or name servers, and neither the
network menu nor "networking off" takes it down. These go beyond the lab ports all the same, so give the
right only to someone you trust with the machine's traffic:

- **A VLAN or macvlan on top of the uplink** can still be made, but the uplink's egress filter drops
  what it sends: no further address on the uplink's cable, no VLAN of its switch port. A default route
  through such a device sends the machine's traffic into the filter.
- **A bridge or veth pair with no port.** It carries whatever addresses and routes its connection states.
- **Routes through a lab port.** A connection there can state a default route that beats the uplink's, a
  route for any network, the uplink's and the controller's among them, and routing rules of its own. The
  machine's traffic then leaves through that port, or goes nowhere; a converge may no longer reach it.
- **A VPN that is a NetworkManager plugin**, over a lab port, with the routes it brings.
- **Name servers.** The uplink's server is asked for every name. A connection can have its own server
  asked for every name too (a negative DNS priority, the search domain `~.`), and its answer counts.
- **Removing a bond uplink** (`nmcli device delete`). It is built again within moments, with the uplink
  down meanwhile, as often as it is asked for.

A user without the right can not do any of this without an administrator's password: add or change a
connection, system or of their own (joining a Wi-Fi among them), connect or disconnect a device, remove a
bond uplink (`nmcli device delete`), or switch networking off. That includes a member of the group `sudo`
or `netdev` at the seat, whom the distribution's own rule would let change system connections without
one; a member of `sudo` is asked for a password, which is what `sudo` asks anyway. The rule applies to
every user on the machine who does not hold the right, at the seat or over SSH, and `root` is not asked.
What stays as NetworkManager's own policy has it: a user may scan for Wi-Fi networks and switch a radio
on or off.

A converge removes a saved netplan connection by the rule of [Interfaces](#interfaces):
a definition that bears or matches the name of a port with a stanza, or puts a VLAN, a veth peer or a
port list on the uplink or on a bond member. Nothing else a holder set up is undone by one, a saved macvlan on the uplink included.

### Hand check: the uplink of a workstation

What only a workstation shows: nothing of the above ran on one. On a converged test workstation with a
lab port free, its console or BMC at hand, as root unless said. Record commit, release and result.

1. `networkctl status <uplink>`: `routable`, the network file under `/etc/systemd/network` with the
   drop-in `50-fundament.conf`. `nmcli device status`: the uplink (and each bond member) `unmanaged`.
2. `ip route show default` and `ip -6 route show default`: via the uplink, metric 90. `ip -4 addr show
   <uplink>`: the reserved address. `resolvectl status`: the uplink with the lease's server and search
   domain and `~.`.
3. Reboot: the same, and `systemctl --failed` names no wait-online unit.
4. As a holder of `network-admin` at the seat: `nmcli device set <uplink> managed yes`, then `nmcli
   device status`: still `unmanaged`. `nmcli connection add type ethernet ifname <uplink> con-name t &&
   nmcli connection up t` fails; `nmcli connection delete t`. `nmcli networking off`: the uplink keeps
   its address; `nmcli networking on`. `nmcli general hostname test` asks for an administrator.
5. As the holder: a connection with an address on the lab port comes up without a password and survives
   `systemctl restart systemd-networkd` with its routes. With a DHCP server there that states a name
   server: `resolvectl query <a public name>` is answered by the uplink's link.
6. As the holder: `nmcli connection add type dummy ifname d9 con-name d ipv4.method manual
   ipv4.addresses 192.0.2.9/32 && nmcli connection up d` fails, the device being unmanaged; `nmcli
   connection delete d`.
7. On a bond uplink: `nmcli device delete <bond>`, then within ten seconds `networkctl status <bond>`
   is `routable` again with both members.
8. As a user in none of the group of `network-admin`, `sudo` and `netdev`, in a terminal of the desktop
   session at the seat, with a lab port that has a cable: `nmcli connection add type ethernet ifname
   <lab port> con-name hc connection.autoconnect no connection.permissions user:$USER`, `nmcli device
   disconnect <lab port>` and `nmcli networking off` each make the desktop ask for an administrator's
   password; cancelled, each fails with an authorization error, `nmcli connection show hc` finds no
   connection and the lab port stays up. Over SSH as the same user the three fail without a dialog. Enter
   an administrator's password once to see that the action then runs (`nmcli connection delete hc`
   afterwards; `nmcli networking on` if it was switched off). Note the wording of the failure.
9. The egress filter, as root: `systemctl is-enabled fundament-uplink-egress.service` is `enabled`,
   `systemctl is-active` is `active`, and `nft list table netdev fundament_uplink_egress` has one chain per
   port the uplink leaves by with `hook egress device "<port>"`. `systemd-analyze critical-chain
   systemd-networkd.service` lists the unit before networkd. After the reboot of step 3 the table is
   there. On a bond uplink `cat /proc/net/bonding/<bond>` still shows both members aggregated with the
   switch as partner, and neither counter of the table's `ether saddr` rule has moved.
10. As a holder of `network-admin` at the seat: `nmcli connection add type vlan ifname v10 dev <uplink>
    id 10 ipv4.method manual ipv4.addresses 192.0.2.77/24 && nmcli connection up v10`, then `ping -c2 -I
    v10 <an address of that VLAN>` gets no answer and the first counter of `nft list table netdev
    fundament_uplink_egress` rises. Likewise `nmcli connection add type macvlan ifname mv9 dev <uplink>
    macvlan.mode bridge ...`: the second counter rises. `nmcli connection delete` both. The same on a lab
    port works, answers included.
11. As a member of `sudo` or `netdev` who holds no `network-admin`, at the seat: `nmcli connection add
    type ethernet ifname <lab port> con-name hc` asks for an administrator's password and, cancelled,
    fails with an authorization error.
12. On Debian: `readlink /etc/resolv.conf` points into `/run/systemd/resolve`, and names resolve.
13. The desktop: what its network menu and a program that asks NetworkManager (a software updater, a
    browser) make of a machine NetworkManager calls disconnected.

## ptp

`ptp_shared_role` and `ptp_shared_port` place the host on the shared segment: a class sets `client`, the
serving host's own row `master`, so no role compares a host's name. `ptp_ports` adds ports beyond it.
No port, nothing installed. chrony keeps `CLOCK_REALTIME`; a client port needs a hardware clock.

Inputs: `ptp_shared_role`, `ptp_shared_port`, `ptp_ports`, `ptp_domain`, `ptp_priority1`, `ptp_priority2`
per host; `ptp_utc_offset`, `ptp_step_threshold` by level.

Traps:

- A PHC runs the PTP scale, leading UTC by `ptp_utc_offset`: a camera stamp is not wall clock. ptp4l, phc2sys
  and chrony read that one value and must agree.
- A running instance proves nothing; the servo state in its journal does (`s2`, an offset in ns).
- The tools' `step_threshold 0.0` steps at start only, and a servo that loses lock never returns.
- A port without a link gets no entry: some drivers' PHC has no valid tick rate there. A bond has no PHC.
- `pmc` needs `-s /var/run/ptp4l-<port>`. UDP 319 and 320 must be open.

## lldp

lldpd, LLDP only, with an exporter in the fast collector tier. `bind_lldp` leaves out the ports the model
gives a `role`; on a node with a roaming uplink it lists the home ports instead, so a venue's port, or
the home port `away` releases, never hears the node's LLDP. `lldp_collector_dir` must match the node exporter's runner: without
that runner `lldp.prom` is never written.

Inputs: bound `lldp_system_description`, `lldp_textfile_dir`, `lldp_interface_pattern`; `lldp_collector_dir`
by level. Trap: `_present{interface} 0` is what an alert reads; the `_info` series vanishes with the neighbour.

## roaming_uplink

A travelling Proxmox node's egress uplink, whatever the venue offers: a cabled LAN on a USB port, a
phone's USB tether, a venue's or a phone's Wi-Fi. The node's host file states
`roaming_uplink: {wired, wireless, away}`; nothing per venue is in the model, and the site's router
VM on the node stays the firewall between the guests and the uplink. Established tools take it:
systemd-networkd leases IPv4 on any USB Ethernet port or tether but the node's home ports
(`Type=ether`, `Path=*-usb-*`, `Name=!<the home ports>`, metric 200) and on any radio (`Type=wlan`,
metric 600); iwd associates (`EnableNetworkConfiguration=false`), joined on site with `iwctl`, its key
in `/var/lib/iwd` on the node alone; one nft table, `inet fundament_uplink`, loaded by
`fundament-uplink-fence.service`, keeps the node closed. The uplink's links share one link group,
which the fence matches on:

- in from the uplink: replies and DHCP answers, nothing else; forwarded from it: replies only;
- out toward it: IPv6 dropped, and forwarded sources other than the node's masqueraded segments
  dropped;
- the node's masqueraded segments masqueraded out of it (nat postrouting).

The home ports are the table's physical ports. `away: true` takes the one Ethernet port beneath the
home default route's bridge out of them: the bridge is rendered port-less (its address stays), the
port gets no stanza in `/etc/network/interfaces`, and networkd leases on it like on any USB port.
One value and one converge each way: set before departure, removed after the return. A tether, a
radio or another USB adapter needs none.

`hostnet.roaming_uplink` derives the home ports and the masquerade sources. Preference is by route
metric: the home default route (ifupdown2, metric 0) while its bridge has carrier, then wired, then
the radio. `fundament.virt.proxmox` marks the home default route's bridge
`ignore_routes_with_linkdown`, so a home port pulled or released hands over without a command. A
networkd.conf drop-in keeps networkd off the routes, rules and next hops ifupdown2 makes
(`ManageForeignRoutes=no` and the like); `systemd-networkd-wait-online` is masked, so a boot never
waits for an absent uplink. The venue's resolver and NTP are not used (`UseDNS=no`, `UseNTP=no`).
The site's flows and NAT rows stay as they are: away, a forward from the home segment matches
nothing the fence admits.

The load refuses the block on a host whose `/etc/network/interfaces` is not `fundament.virt.proxmox`'s
(no hypervisor, or `network_managed: false`), where the home default route's bridge carries a guest
port (its carrier never drops), a block with neither `wired` nor `wireless`, and `away` where the
default route's bridge is over no single Ethernet port of the table (nothing to release).

Inputs: bound `roaming_uplink_wired`, `_wireless`, `_ports`, `_sources`; by level `_group` (77),
`_wired_metric` (200), `_wireless_metric` (600), `_firmware_packages` (`pve-firmware`, installed with
`wireless`). Packages: `nftables`; `usbmuxd` with `wired`; `iwd` and `wireless-regdb` with `wireless`;
networkd is in Debian's `systemd`.

Traps:

- **Never `nftables.service` on such a node:** its `/etc/nftables.conf` begins with `flush ruleset`. The
  fence unit replaces its own table alone, in one `nft -f` transaction; a stopped unit keeps the table.
- **The home port at a venue without `away` keeps the home route:** it has carrier there, so the node
  and its guests have no egress.
- **A driver the kernel marks WWAN** (`Type=wwan`) is not matched. An iPhone's tether (`ipheth`) comes
  up once the phone is paired, which usbmuxd starts and "Trust" on the phone completes; an Android
  tether (RNDIS or NCM) needs nothing.
- **The radio's firmware:** pve-firmware 3.18-9 of Proxmox's trixie repository carries the Intel BE200
  family's (`iwlwifi-gl-c0-fm-c0-101`, `-c101`, `-c107`, `iwlwifi-gl-c0-fm-c0.pnvm`) and no
  `regulatory.db`, which `wireless-regdb` brings. pve-firmware conflicts with Debian's `firmware-*` packages; the install fails rather than
  remove one (`fail_on_autoremove`).
- **iwd and another supplicant never share a radio:** a `wpa_supplicant@<radio>` left from earlier
  work is stopped and disabled by hand before the first converge.
- Not covered: a captive portal, 802.1X on a port or a Wi-Fi network (an iwd provisioning file by
  hand), an open network is the choice of the person typing.

## Tunnels

`wireguard` renders every wireguard interface of a host as a wg-quick file from the model and never makes
a key. The interface's attachments are its addresses (a host that dials holds a host route, a listener
the segment's prefix), `listen_port` and `mtu` come from the interface, and each peer from `peers`: its
public half is `public/host/<peer>/wireguard-<interface>.pub` (committed; `fundament secret init
host/<peer>/wireguard-<interface>` writes it; missing, the tunnel is refused and the finding names the
file), its `AllowedIPs` are the peer's own address on the tunnel's segment and the prefixes its `allowed`
routes, its endpoint the peer's address on `endpoint.segment` (or, with `endpoint.name`, one of the peer's
public names, `<name>.<base domain>`: see below) and its `listen_port`. The private key is
the slot `host/<host>/wireguard-<interface>` (gate `generate`). An interface with neither a peer nor a
`listen_port` is refused: state who it dials or the port it listens on. On the two rows of an estate's
node tunnel the peers follow from the estate: the anchor lists the management peer, the management host
lists the anchor (endpoint, the tunnel's destinations, keepalive); booked nodes arrive at run time and
are never in the file. No resolver is written: a `DNS=` line would replace the host's own. The role
runs on a VM or a container alike: the guest's attachment on its `wireguard` interface is its own, no
bridge on the node ([model/virt.md](model/virt.md#placement)); a container's node loads the module
([virt.md](virt.md#lxc_container)). `wg_fallback_ssh` opens
public SSH while one peer's handshake is absent, enforced on every tick against the firewall's own answer.
It runs in phase `access`, before any firewall role, and takes its first tick there, waited for
([operate/first-install.md](operate/first-install.md#a-converge-that-fails)).

A cloud VM that is the centre of a star holds no address the model states: the provider's is assigned at
the booking and changes with a rebuild. Its spokes dial it by one of its public names (`peers: [{host:
<centre>, allowed: [...], endpoint: {name: <name>}}]`, the name a row of the centre's `names` with
`public: true`, not retired; the load refuses any other), which the site's public zone answers with the
dynamic record the DNS play writes for the host (`provision`, the same record the IKEv2 responder's
clients dial). The same entry on the appliance states what its WireGuard peer dials, which the operator
enters in the GUI until the appliance's area `wireguard` is its own (`wireguard_peers` gives the name and the
port; [The appliance's WireGuard](#the-appliances-wireguard)).
A centre made anew at another address is found again
([below](#a-peer-made-anew-at-another-address)). Not verified: what the appliance's WireGuard does when the
record changes.

A peer's `allowed` is a route, never a pass. On the appliance's side it says which segments lie behind
that peer: a segment there that no appliance gateways (a hub's container bridge) is then reached by the
flows toward it, its passes render, the tunnel NAT and the hub's forward chain follow, and nothing is
derived back toward the site ([model/policy.md](model/policy.md#the-appliances-own-inbound-set)).
The same holds where the appliance is the spoke: its entry for the hub that gateways the tunnel
segment lists what lies behind the hub (the persons' pools, the hub's bridge), a declared flow from
there is passed on the tunnel's interface, and the vulnerability scanner reaches a host there
([model/operations.md](model/operations.md#vulnerabilities)).
On a spoke's side it is what the spoke routes back into the tunnel. Beside segment names it takes
`{host, segment}`, one host's address on one segment, the word a flow's `from` uses
([model/policy.md](model/policy.md#one-address-of-a-host)). Where the appliance's area `wireguard`
is not in its `opnsense_converge_areas`, its instance, its key and its peers' allowed addresses are the
operator's edit in the GUI, and stating a segment in the model does not install the route on the
appliance ([The appliance's WireGuard](#the-appliances-wireguard)).

Inputs. `wireguard`: bound `_tunnels`, `_keys`, `_kit_prefix`. `wg_fallback_ssh`: per host `_peer`, `_backend`;
bound `_unit`, `_kit_prefix`, `_textfile_dir`; `_grace`, `_interval`, `_port`, `_comment` and the paths by
level. Metrics: `wg_fallback_open{interface,port}`, `wg_fallback_handshake_age_seconds{interface}`.

The same door is the way in to a host that is the site's IKEv2 responder
([below](#the-ikev2-responder-of-a-linux-host)): there a peer's handshake says nothing, since the
controller's own segment may be a pool the host's responder ends. The role runs on such a host with no
class of the site's, bound `_unit` `strongswan`, and the door is open while that unit is not `active`,
a unit that was never installed or never started included, and closed while it runs (and no converge holds it, below). It is the door as
above: the tagged `INPUT` rule, any source, the host's sshd on keys only, enforced every tick, which is
a minute at most. Where the host also states a deciding peer, either lost opens it.

A converge holds the door: the role places a marker (`wg_fallback_ssh_hold_file`, on `/run`) and the
play's last task on the host removes it and takes the tick that shuts public SSH where the responder
runs. While the marker is younger than `wg_fallback_ssh_hold_seconds` (7200) the watchdog opens and
never shuts; a converge that died leaves the door open for that long.

Traps:

- An outbound dial needs no inbound rule, so the spoke can be the first role on a public address;
  the role restarts a tunnel whose file changed in its own run, before anything later depends on it. The
  restart drops peers added at run time; `node_anchor` replays them after the tunnel.
- An interface the model no longer states keeps its file and its unit: nothing is pruned.
- A key made anew (`rm`, then `init`) changes the public half: commit it, and every peer that lists the
  interface takes it with its next converge; a peer that is the appliance takes it with the appliance's
  next converge where its areas name `wireguard`, else by hand.
- One peer decides: a hub carries others. An empty key would hold the door open, so it is refused.
- A role that deletes the `ufw` rule is survivable: the next tick reads the firewall back. `ufw_base` is
  one: after its run the door of a host whose way in is lost is shut until that tick. The state stays on
  `/run`, so a reboot re-derives the door. A command that does not answer reads as a shut door.
- A deciding peer's handshake is all the door reads: give the host's peer entry a `keepalive`, or an
  idle tunnel ages past the grace and reads as lost. A tunnel that handshakes and carries nothing keeps
  the door shut.
- A failed metric write fails the run: a stale `wg_fallback_open 0` would hide an open door.

### A peer made anew at another address

`wg-quick` resolves an endpoint when the interface comes up, and stops where the name does not answer
(a zone whose name servers changed hours ago). A peer dialled by name therefore has no `Endpoint` in the
tunnel's file: the tunnel comes up without it, the role starts the program once after the tunnel's start
or restart (a converge goes on where the name does not answer, and says so), and the role runs
`fundament-wg-reresolve.timer`: once a minute, a peer whose handshake is older than three minutes
(WireGuard's own end of a session) or that never had one is given its `name:port` again, which `wg set`
resolves then. A fresh peer is not touched, a peer dialled by an address is not listed, and on a
host that dials no name the timer is stopped. A name that does not resolve fails the unit and leaves the
endpoint as it was; the next tick asks again. The journal tag `wg-reresolve` names an address that
changed. Not covered: a booked node's tunnel, which booking writes and not this role; an image build's
de-personalising takes the builder's timer out of the image.

The kit's program and not `wg-quick`'s `reresolve-dns.sh`: that one is an example under `/usr/share/doc`,
which a minimised image leaves out, and it sets a stale peer dialled by an address back to that address
too.

What a spoke's return rests on:

- **The name follows the new address.** `fundament play cloud.provision -e host=<centre>` points the
  centre's public names at the instance it made ([cloud.md](cloud.md)); where the product did not make
  the instance or does not write the zone, the operator moves the record.
- **The spoke resolves the name without the tunnel.** `split_dns` never sends a cloud VM's public name
  to the resolver behind the tunnel ([below](#which-resolver-the-hosts-of-a-cloud-part-ask)); a host whose
  only resolver lies behind it cannot find the new address.
- **The centre has the same key and its tunnel is up**: its private key is the slot's, installed by its
  converge.
- **The peer has a `keepalive`.** Without one the spoke makes no handshake until it sends something of
  its own, and the rebuilt centre, which knows no address of it, cannot reach it first.
- **The spoke was converged once with this role**, which places the timer.

How long it stays away, once the record is moved and the centre's tunnel is up: at most the record's TTL
(300 s as `provision` writes it), a minute for the tick and the keepalive interval, so about six and a half
minutes with a keepalive of 25 s. A resolver that holds a record past its TTL adds that time.

Measured in network namespaces with Debian 13's `wg` and `wg-quick` (1.0.20210914) on the guest's kernel,
the name moved in a hosts file: a fresh peer kept its endpoint; without the program the tunnel stayed down;
the first tick past three minutes set the new address and the handshake followed 23 s later (keepalive
25 s); a peer without keepalive was found only once it sent; a name that did not resolve failed in under
a second. Not run: the units under systemd, a DNS server and its TTL, Ubuntu's builds, a real rebuild.

## The mesh peer

`mesh_peer` is the client of the site's `mesh` provider on every host that provides a
`mesh-peer` service whose provider names a `driver`; the product ships `netbird`, another driver is a
`Refusal`. The vendor's client comes from its signed apt repository through `fundament.linux.apt_source`
(which retires the installer's `netbird.list` and its keyring, [linux.md](linux.md#apt_source)), runs as a service, and is enrolled once
with the provider's setup key under the host's name and the provider's `management` URL ("Management:
Connected" is enrolled; the key is never logged). Forwarding is turned on per family for the prefixes
of the segments the service `routes` and for both with `exit_node`; the routes themselves are assigned
to the peer in the mesh's management. The peer's mesh address is the client's: the role reports it
(`netbird status --json`), the model holds no attachment for it, and the mesh's prefix stays a
`foreign` row of `policy.yml` ([model/policy.md](model/policy.md#foreign-prefixes)) until the product
derives it from the provider.

DNS has one owner ([model/services.md](model/services.md#several-dns-services-one-choice)).
`mesh_peer_dns` is true only where the host's `resolver` is this mesh; the client then writes
`/etc/resolv.conf` and every product writer leaves it. Elsewhere the client runs with
`--disable-dns`, so the product's file stands. The vendor stores the switch in the client's profile
(`DisableDNS` in `/var/lib/netbird/default.json`, `mesh_peer_config_path`), and `netbird up` on a
connected peer changes nothing: an enrolled peer whose stored switch differs goes `down` and `up
--disable-dns=<bool>` again, without the setup key. The status read runs in a dry run too.
A client switched from managing DNS to not puts back, on that `down`, the file it saved when it took
the resolver over: the one from before the mesh. Where a product role writes the host's resolver file
(the node role `fundament.virt.proxmox`, in phase os), `mesh_peer_resolver_servers` and `_search` carry
its values, and the role writes the file again after the switch through the same template
(`fundament.linux.resolver_file`), so one run ends with the model's file. The other order,
the switch before the node's write, would need the client in phase os, ahead of the node's
repositories.

Inputs, bound by `bind_mesh_peer`: `mesh_peer_management_url`, `_setup_key` (a lookup of
`site/provider/<mesh>/setup-key`, in the peer's slot scope by the consumer relation,
[model/secrets.md](model/secrets.md#the-slots-of-a-host)), `_hostname`, `_routes` (prefixes),
`_exit_node`, `_dns`, `_resolver_servers`, `_resolver_search`; `_apt_url`, `_key_url`, `_key_sha256`, `_config_path` by level.

Traps: a client switched off restores its saved file on `down`; the product's writer rewrites it on
its next run. A changed setup key re-enrols nothing: `netbird down`, then a converge.

## The mesh's management

The mesh's management side (groups, networks, policies, nameserver groups in the provider's
account) comes from the model in four steps, each its own landing: an inventory, a review with
the operator, the converge of the objects the product marks as its own, and the takeover of
hand-made ones. Steps 1 (the inventory) and 3 (the converge) are built; step 4, the takeover, is
not, so what a person made by hand in the account stays by hand and is left alone.

`fundament play network.mesh_inventory [-e mesh_provider=<name>]` runs on the controller
(`hosts: localhost`) and is the operator's alone: an agent session (`CLAUDECODE=1`) is refused
before the site loads, as for `fundament ssh`, and the run holds the boundary and the store as a
converge does. It reads, with the token in `site/provider/<mesh>/token` (a `stop` slot, made by
the operator), every object of the account with GET alone: the account's
range, groups, peers, networks with their routers and resources, the deprecated routes,
policies with their rules, nameserver groups, the DNS settings, setup keys (name and expiry;
the key is dropped as it is read) and posture checks (module `fundament.network.netbird_info`).
The token is an admin of the whole account and the mesh plays' alone: in no host's scope and no
converge's gate, rendered on the controller only for the run of a play that declares it
(`fundament_model.controller_refs`, [converge/index.md](converge/index.md#fundament-play)); the
handbook's secrets page names those plays as its readers.

The API base (`fundament_model.mesh.mesh_api`) is the provider's `api`; else, for a provider
without `management` or with one in the vendor's domain, the vendor's cloud API
`https://api.netbird.io` (the REST API's host; the client enrols at
`https://api.netbird.io:443`, its default, and the dashboard's host `app.netbird.io` serves no
API); else the origin of `management`. A cloud site needs no `api`. A self-hosted management
behind one reverse proxy serves the dashboard, the API under `/api` and the clients on one origin,
which `management` names; it needs `api` only where its HTTP API listens on another origin than
the one the clients enrol at. The token goes to an `https` base only: a `management` that is not
`https` with no `api` is a finding at load, and the client refuses any other base before it sends
a request.

`fundament_model.mesh.mesh_wanted` derives what the account would hold:

| Model fact | Derived object |
|---|---|
| a segment a `mesh-peer` service of the provider `routes` | group `fundament:route-<segment>` of its routing peers; network `fundament:<segment>` with one router on that group, masquerade on, metric 9999 |
| an IPv4 address an allow flow from the mesh reaches on the host firewalls (`flows_to`) | a resource `<address>/32` of its segment's network, in the flow's group |
| an allow flow from the mesh | group `fundament:<flow>` (its resources, and a destination host that is itself a peer); policy `fundament:<flow>`, one rule per protocol, accept, not bidirectional |
| a `dns` service the mesh is admitted to, with an address on a routed segment | nameserver group `fundament:<service>`: its addresses there (at most three, udp 53), the routed segments' zones and the service's `suffixes`, not primary |

The mesh as a flow source is `{mesh: <provider>}`, the provider's `prefix` (and `prefix6`). A
rule toward a segment its routing peers route names the routing peers' addresses on that
segment instead, since they masquerade (the mesh's addresses never reach those hosts;
`fundament_model.meshnet`); toward any other segment it names the prefix. The source group the
policies and nameserver groups admit is the provider's `members`, a group of the management that
the operator keeps and the product never makes: only that group's devices reach the house over
the mesh, never the account's built-in group of every peer.

The role `netbird_inventory` classifies each object of the account: `owned` (the model derives
one of that name, or a hand-made one holds what a derived one would, and the report names it),
`would-change` (owned, with the fields that differ) or `no-model-fact` (nothing in the model
states it). A hand-made object matches by function: a group by its peers and resources, a network
by its routing peers and a segment prefix holding its resources, a route by its prefix and
routing peers, a policy by its protocols, ports and destinations (an overlap is named), a
nameserver group by its match domains (the same, or a part of them). Derived objects the account
lacks are listed as absent.
The report, `mesh-inventory.md` and `mesh-inventory.json`, goes to the run's output directory
(`fundament_play.output`), never into a site file; the play prints one summary line.

The review with the operator ([operate/review-mesh.md](operate/review-mesh.md)) decides what
comes from the model, what the model must gain and what stays by hand. Endpoints and traps:
the role's README.

### The converge

`fundament play network.mesh_converge [-e mesh_provider=<name>] [--check]` is step 3 and the
operator's alone, like the inventory. It reads the account with GET (a check run too), derives
`mesh_wanted`, and `fundament.network.netbird_plan` compares them into steps: create, update,
delete, and the hand-made objects it leaves alone. The plan is always printed, in a check run
and a real one: a summary line, one line per step (an update names the fields that differ), the
hand-made objects left alone, the derivation's notes, and any refusal. A real run applies the
steps with `fundament.network.netbird_apply`; a check run sends nothing but the reads.

The product owns an object only where it is marked: its name starts with `fundament:` and, for
a kind that has a description (networks, resources, policies, nameserver groups), the
description starts with `fundament ` and says that edits are overwritten. A group has no
description, so its prefix alone marks it. Only marked objects are ever written or deleted, and
`netbird_apply` checks it again before the first write whatever the plan says. An object that
carries a derived name but is not marked is a refusal naming it, never an overwrite; so are two
objects of one name, two peers of a routing peer's name, a source group the account lacks or
that two groups carry, a routing peer that still waits for approval in the management, a `prefix` that differs from the account's range (a write would renumber
every peer), an account without the Networks API, a nameserver group name over the API's 40
characters, and a group to be deleted that a hand-made object still names. Nothing is taken
over: the first real run creates the derived objects beside the hand-made ones, and the Default
policy of the account, while it stands, still lets every peer reach every peer's mesh address
(the plan says so). Deletion follows the model: a marked object the model no longer derives is
deleted, after every write and in reverse order, so no rule is ever missing and no group in use
goes.

There are no transactions: a stopped run leaves a subset of correct marked objects and the next
run's plan completes it. A write the API refuses does not hold the deletes of policies and
nameserver groups: they still run, so a removed flow's access does not stay open, and the failure
lists the steps applied. The other deletes and writes are not run after it. A routing peer that is
not enrolled yet is a note, and the next run after its enrolment puts it in its group. A peer is
found by its name alone, since the model holds no mesh address of a host (the client's own): the
plan names the id and the mesh address of every peer a group takes, so the person running it
sees which peer of the account it is. A flow is not named `route-<segment>` for a segment a
routing peer routes: its group would be the routing peers' (a finding at load). A 429 is retried after the delay it names; a 401 or
403 refuses the run (renew the token). Every write is a whole object, so a second run reports
nothing to do. The token is read on the controller for the run and printed nowhere.
[operate/converge-mesh.md](operate/converge-mesh.md) is the operator's page.

## Dynamic zones

Names that change between two converges (a cloud provider's running instances) live in a zone of
their own, a `dns-zone` service: `zone` (a name under the base domain, or absolute with a trailing dot
under the base domain or a `dns` service's `suffixes`), `source` (`static` or a cloud provider of
`site.yml`), `account` (the provider account whose token the source reads; empty: its one account of
purpose `service`), `interval` (minutes, 1 to 60, default 5), `ttl` (seconds, default 60) and, for a
static source, `records` (`{name, type, value}`, A, AAAA or CNAME, name relative to the zone).
`fundament_model.dns_zone` derives the rest:

- **The server.** `dns_zone` on the zone's host installs NSD, authoritative only, listening on the
  host's addresses on the service's segments alone (`ip-transparent`, so a boot that brings NSD up
  before the address still serves). The role owns `nsd.conf`; each zone has a settings file and, for
  a cloud source, its token under `/etc/fundament/dns-zone/`.
- **The sync.** One job per zone, `dns-zone-<service>`, joins the host's jobs (`monitored_job`):
  every `interval` minutes, stale after three, `fundament-dns-zone-sync <service>` (a kit program)
  runs the source's adapter, writes the zone whole only when its records changed, checks it with
  `nsd-checkzone` and reloads it with `nsd-control`, whose literal `ok` is the proof. An adapter that
  fails or answers no list, or an empty answer after records, keeps the last good zone and fails
  the job: the stale-job alert is the stale-zone alert. The job writes
  `fundament_dns_zone_records` and `fundament_dns_zone_last_success`, label `service`.
- **The forward.** Every host that provides a `dns` service forwards every zone to its server and
  recurses for the rest. On the appliance, `opnsense_converge`'s area `unbound_forward` writes one
  query forward per zone and server address (the API's `dot` model, type `forward`); the box's own
  template adds `domain-insecure` and `private-domain` for a forwarded domain. On a Linux resolver,
  `unbound_stub_zones` writes one drop-in into the Unbound
  ([the resolver of a Linux host](#the-resolver-of-a-linux-host)): `stub-zone` per zone,
  `domain-insecure`, `local-zone ... transparent`, and `private-domain` where a static zone answers a
  private address. A derived flow `dns-zone-<service>-<resolver host>` lets each resolver host reach
  the zone's host on 53, UDP and TCP.

The load refuses a zone with no `dns` service to forward it, outside every domain the resolvers
answer for, equal to a segment's zone or over one of the site's names; two services of one zone; a
zone served by a class or by a host that provides a `dns` service itself (both on port 53); a source
that is neither `static` nor a cloud provider whose driver has an adapter
([cloud.md](cloud.md#zone-sources)); a cloud source without its one service account; static records
that are not A, AAAA or CNAME rows; a declared job named like a zone's job.

Inputs, bound by `bind_dns_zone`: `dns_zone_zones`, `_listen`, `_token` (a lookup of the cloud
account's token, in the zone host's slot scope; a zone host reads one account), `_nameserver` (the host's FQDN, the SOA and NS
name), `_kit_prefix`; by `bind_unbound_stub_zones`: `unbound_stub_zones_zones`.

Traps: a host override of the appliance or a local-data line under the zone shadows the forward;
names the site answers itself never go into a zone. A zone removed from the model leaves its files
and its forward behind (nothing is pruned).

## The appliance

The `firewall` class is not `managed`, so no converge runs its rows. They carry the phase and the
binding; the inventory projects the values; the playbooks run the roles, each with
`-e fundament_firewall=<host>`. An appliance's interpreter is pinned to `/usr/local/bin/python3`.

| Playbook | Action |
|---|---|
| `fundament.network.opnsense_build` | FreeBSD router VM to OPNsense, then the converge |
| `fundament.network.opnsense_converge` | Policy from the model; `--check` first |
| `fundament.network.opnsense_portal` | Upload the portal templates |

`fundament play` runs them ([converge/index.md#fundament-play](converge/index.md#fundament-play)). A
site's appliance specifics are data, never a site role: the items, settings and patches the playbooks
take ([model/site-roles.md](model/site-roles.md)). A router VM is created by `proxmox_vm`: an appliance with a `placement` counts
among its node's VMs. Interfaces of the seed: the keyed ethernet ports in order, entry N the guest's
vtnetN; append, never insert. A VPN the appliance terminates (WireGuard, IKEv2) is an interface of
type `wireguard` or `ipsec` with a `key` and no MAC: its attachment is the VPN segment's gateway row,
so the policy can name the segment; the seed skips it, the converge or the operator's export brings
the tunnel itself ([model/hosts.md](model/hosts.md#interfaces)).

`opnsense_converge` guards the target, reads what stands, resolves reservations against hand-made
subnets, reports what the model did not derive, stops at a hand-made item holding a row's MAC, address or
name, and converges area by area. A non-disposable box needs
`-e opnsense_converge_target_confirmed=<host>`; a first run past hand-made items
`-e opnsense_converge_takeover=true`. `-e opnsense_converge_owner=<host>` narrows a run to one host's
reservations and DNS overrides (bound `_owned`, `opnsense.owned`), settings and patches untouched:
the DHCP step of an intake ([enroll.md#the-chain](enroll.md#the-chain)).

Every run, `--check` included, first prints the appliance's firmware status in one line: a GET of
`/api/core/firmware/status` with the run's key, read as current, update or upgrade pending, or
unknown with why; a failed or stale read never reads as current
([observability.md#the-appliances-firmware](observability.md#the-appliances-firmware)). The
appliance's daily cron job "Firmware update check" is set by hand: OPNsense's cron controller
updates a job only by a uuid it made itself (`setJob` on an existing node, `addJob` for a new
one), which the converge's upsert by derived uuid cannot write
([operate/appliance-firmware.md](operate/appliance-firmware.md)).

<a id="the-subscription-key"></a>
The subscription key. A delivered appliance (no `placement`) takes the key its
`host/<fw>/firmware-subscription` slot holds: after the policy, the converge reads the box's
firmware settings (`GET /api/core/firmware/get`) and, where they differ, writes mirror, type
`business` and key in one POST to `/api/core/firmware/set`; the flavour stays the box's. The
mirror is `opnsense_converge_firmware_mirror`, empty keeping the box's own; OPNsense takes a
key only with a subscription mirror, so a box on the default mirror is refused until the site
states one. `--check` says what would be written. The converge starts no update, which may
reboot a box in service: the packages follow when the operator updates (System, Firmware,
Status), and on a box that ran the community firmware the repository and the installed packages
disagree until then. Over an empty slot every run warns, `firmware: no subscription key`, and
leaves the settings alone; a run narrowed with `opnsense_converge_owner` does neither.
`fundament check` lists a delivered appliance whose site states no mirror
([model/findings.md#finding-appliance-no-subscription](model/findings.md#finding-appliance-no-subscription)).
A router VM's key is its build's (`opnsense_bootstrap`). Not verified on an appliance.

<a id="the-root-password"></a>
Root's password. A delivered appliance (no `placement`) holds the password of its
`host/<fw>/root-password` slot after every converge, so one set by hand does not outlive the next
run. The step comes after the run's other writes (`tasks/root_password.yml`). It reads root's hash
from the configuration it downloads anew, as the user API returns none, verifies the slot's value
against it on the controller and writes only where they differ: to the user API
(`/api/auth/user/`), root's name and the password alone. A box whose hash is the slot's is not
written, so a converge that changes nothing else leaves the configuration, and the snapshot, as
they were. The forms verified are the two OPNsense stores: bcrypt (`$2y$`, also `$2a$`, `$2b$`)
and, under password-policy compliance, SHA-512 crypt (`$6$`). Anything else (another scheme, a
cut hash, no value) cannot be verified: the run says so with the scheme's prefix, writes the
slot's password, and does so again on every run while the box holds such a value. It refuses,
root untouched: an empty slot; a value that is not one line of printable ASCII, begins or ends
with a space or starts like a crypt hash; an appliance before OPNsense 26.1; an API user who
cannot read the users (it needs "System: Access: Users") or finds no account `root` with user id
0; a download that is no whole configuration with that one account. `--check` refuses and compares
the same and writes nothing. After a write it reads the account again and fails unless the change
is newly dated and groups, privileges, shell, keys, expiry and the disabled flag read as before.
It tries no login. The API pair does not depend on the password, so a wrong value is repaired by
putting the right one into the slot and running again. A write has the box sync root's system
account, which rewrites root's `authorized_keys` file from the account, as a boot does: a key that
stands in the file alone is removed. A run narrowed with `opnsense_converge_owner` leaves the
password alone; a router VM's converge sets none (its seed holds `root-password-hash`). The
reasons:
[adr/delivered-appliance-root-password-comes-from-the-store.md](adr/delivered-appliance-root-password-comes-from-the-store.md).
Not verified on an appliance.

<a id="the-configuration-snapshot"></a>
The configuration snapshot. Every converge of the appliance keeps its whole configuration in
the secret store, `host/<fw>/config-snapshot` (class `firewall`, written by the run): once after
its reads and before its first write, and once after its last, in a run that stops halfway too.
The run downloads it with its own API pair, where its other calls run
(`GET /api/core/backup/download/this`): the newest file of the box's `/conf/backup`, which
OPNsense writes after every save, so what was changed in the web interface between two converges
is in the next run's first snapshot. The ref is written only where the bytes differ; they carry
OPNsense's revision stamp, so a save without an edit counts. The git history of the store is the
history ([operate/restore.md](operate/restore.md#the-appliances-configuration)). Without the
first snapshot the run writes nothing to the box: a refused or empty download, or a store that
does not take the value, fails the run there. A value committed in the controller's store and
not pushed counts as stored, and the run's end says so
([converge/index.md#the-end-of-run-check](converge/index.md#the-end-of-run-check)). A failed
second snapshot fails the run with the box written; the next run's first one records that state.
`--check` reads and compares, says `unchanged` or `differs; a run would store it`, and stores
nothing. So a run that changes nothing, on a box whose configuration the store already holds, adds
no commit. A run narrowed with `opnsense_converge_owner` takes both. `opnsense_bootstrap`, which
writes over SSH, and `opnsense_portal` take none; what they change is in the next converge's
first snapshot. Not verified on an appliance.

`fundament_model.opnsense` derives:

| Area | From |
|---|---|
| `rule`, `alias` | `flows_between_segments` with the box's own inbound set (`own`), in order, `sequence` following from `opnsense_converge_sequence_base`; several prefixes become an alias named by their digest, a host name a `host` alias; a portal source is the zone's table `__captiveportal_zone_<zone_id>`; a listener on a segment the box does not gateway (an uplink) renders on its interface there; a flow from the box's own address (its resolver asking a zone host, its scrape) is `direction: out` on every interface it holds, never one per ingress interface; one flow's rules join (below) |
| `outbound` | each served segment with an IPv4 pass out of the site, masqueraded on every interface on a `public` segment; each forward into a tunnel (the listener behind a WireGuard peer or a tunnel gateway), masqueraded on the tunnel; each pass into a WireGuard tunnel from a prefix its spokes do not route back (the tunnel segment and the spoke's peer entry for the box, `allowed`), masqueraded on the tunnel toward the flow's destination; a row two flows or two segments derive alike (interface, match, translation) written once; source NAT set to `hybrid` |
| `forward` | each forward whose `via` is the box: its port on the box's address on the forward's segment to the listener, `pass` so no filter rule follows; a service the box provides itself remapped from its endpoint's port to the forward's, onto its own address there; a forward on a list of segments once per segment, on its interface (an IPsec pool's: `enc0`), to the same address; two pools on `enc0` take it once |
| `host` | `site_names`, live names, A records; a publication under a cloud VM's `public` name has none, public DNS answers it ([model/edge.md](model/edge.md#what-a-publication-contributes)) |
| `unbound_forward` | where the box provides a `dns` service: a query forward per `dns-zone` and server address ([Dynamic zones](#dynamic-zones)); a hand-made forward of the same domain is taken over |
| `subnet4` | the segments it gateways with `dhcp`: `dhcp_pool`, `dhcp_options` |
| `reservation` | the leasing attachments on those segments, a static row's outside the pool |
| `unbound_general`, `kea_general` | the served interface keys, wan and `enc0` left out |
| `ca` (area `trust`) | the site CA's certificate, `public/site/ca/x509.pub`, without its key; on a box that takes persons over IKEv2 also the VPN CA's, `public/site/ca/vpn.pub`, and with a `ca` service the online signer's under it, `public/site/ca/intermediate.pub`; a run before a half exists is refused |
| CRL (area `trust`, such a box with a `ca` service) | the online signer's CRL, fetched from it where the API calls run (checked against the VPN CA) and imported (`existing`) onto its authority when it changed |
| `cert` (area `trust`) | the IKEv2 server's request: a key made on the box, the box's public names |
| `ipsec_pool` | a vpn segment with `members` gatewayed on an `ipsec` interface: its prefix, the resolvers it reaches |
| `ipsec_connection`, `_local`, `_remote`, `_child` | per such pool an IKEv2 connection of its own: local by the server certificate and the first public name; remote a certificate under the VPN CA that names the segment's identity, `*@<segment>.vpn.<base domain>`; the child's selectors the destinations that pool's flows allow (every address where a flow reaches the internet) |
| `wg_client` (area `wireguard`) | per `peers` entry of a `wireguard` interface of the box a peer: its name, its public half, the prefixes the model routes to it (`allowed`), where it is dialled and how often it is kept alive ([The appliance's WireGuard](#the-appliances-wireguard)) |
| `wg_server` (area `wireguard`) | per such interface an instance: the device `wg<n>`, its address, listen port and MTU, its peers, its public half and its private key from the slot `host/<fw>/wireguard-<interface>` |
| `wg_general` (area `wireguard`) | the service's switch, on |

`opnsense_converge_areas` names what the model owns; `trust`, `ipsec` and `wireguard` stand for the
rows above. `trust` and `ipsec` need OPNsense 25.7 or later, which a read of the IPsec remote's defaults checks before any
write. Every site has its CA, so they derive wherever an appliance's areas name them, and the
run is refused until `public/site/ca/x509.pub` is committed, on a box that takes persons also
`public/site/ca/vpn.pub`; an appliance that keeps its own IPsec and trust store leaves both out
of its areas. An IPsec segment on an appliance without a public name does not load. `wireguard` is in
no default: a box with a hand-made tunnel names it when the tunnel is to be the model's.
`outbound` and `forward` need OPNsense
26.1 or later (source NAT's mode on the API, the port forwards' controller), which a read of the source
NAT settings checks before any search. An appliance whose converge leaves `outbound` out, or runs no role, configures no source NAT: where the model still derives tunnel NAT rows for it, a check finding says so and the rules that admit its tunnel address rest on a hand-made state. Without `subnet4` the subnets are hand-made: found by
prefix, and only their boot fields patched. With it a subnet that stands by a derived one's prefix is
adopted: its uuid replaces the derived one and the reservations follow; the first run that rewrites it
is a takeover (`adopt` line). Kea refuses a second subnet of one prefix (`subnet` is unique), so the
derived uuid beside a hand-made subnet would fail validation, never double. Uuids derive from seeds (`<prefix><area>-<what the item is>`):
a changed seed writes a second item; of an area other than the filter rules and the aliases nothing is pruned. Rules are written from flows, so a site's
one-way properties are flows with `deny` in the right order class.

### The appliance's WireGuard

The area `wireguard` of `opnsense_converge_areas` writes the tunnels the model states on the box: one
instance per interface of type `wireguard` and one peer per entry of its `peers`, derived as a Linux host's
tunnel is (the same attachment on the tunnel segment, the same `allowed`, the same endpoint and
`keepalive`, the same public half under `public/host/<fw>/wireguard-<interface>.pub`), and the service's
switch. Nothing is added to the model: the interface's `listen_port`, `mtu` and `peers` are the words. What
the interface is called is the device: an instance numbered `n` makes `wg<n>`, so the interface is named
`wg0`, `wg1`, and the binding refuses any other name where the box's areas name `wireguard`. A peer's name is the host's, within the
appliance's letters (letters, digits, dot, dash, underscore).

- **The key.** The instance's private key is the slot `host/<fw>/wireguard-<interface>`, the one a Linux
  host's tunnel reads (`fundament secret init host/<fw>/wireguard-<interface>` makes it and its public
  half). It is read at run time, put into the write under `no_log` and never printed: a `--check` report
  says `privkey changes`, not what it changes to. An empty slot stops the run before any write, naming it.
- **What is written.** Only the objects the model derives, by their derived uuids; the peers first, an
  instance lists them. A second run finds them and writes nothing; nothing is deleted (only filter rules and aliases are, below). A peer the model no
  longer states stays on the box.
- **A hand-made object in the way is a refusal.** An instance of the same name or the same number, a peer
  of the same name or of the same key at the same endpoint, is listed and stops the run (a `--check` run
  lists it and goes on). Nothing takes it over: a hand-made tunnel may be the way in, and two instances of
  one number write one file. Remove or rename it in the GUI, or leave `wireguard` out of the areas.
- **A tunnel that is up.** An instance that is not yet on the box is made and started by the one
  reconfigure the run ends its items with; an instance whose file did not change is not touched. One that
  stands and changes is rewritten with its routes on, which takes its addresses and routes off the
  interface and registers it again: traffic through it stops for the moment, and so does a run that reaches
  the box through that tunnel. So the plan names such an instance (`rewritten while it stands`), and the run
  writes it only when the name is given: `-e '{"opnsense_converge_tunnel_bounce": ["wg0"]}'`, after a
  `--check` run named it and from a path that does not run over the tunnel (the console, or the
  management segment).
- **Not verified on a real box.** That the box takes `instance` as written (the model's own field, assigned
  the first free number on creation) and numbers the device by it; the columns a search answers (the
  clash check reads `name`, `instance`, `pubkey`, `serveraddress`, `serverport`); what the appliance
  does when a dialled peer's record changes (the service's renew job re-resolves stale names).

A flow on the appliance. The policy gives one rule per ingress segment, family, protocol and port;
the appliance gets one per flow where its fields express it: the ports of a protocol as a `port`
alias, TCP and UDP with the same ports as `TCP/UDP`, IPv4 and IPv6 as `inet46` with source and
destination aliases holding both families (a single address of one family would fail the box's
family check), interfaces with identical sources in the rule's interface list (each interface admits its
own segment's networks only, so segments with different sources stay separate rules). What stays apart: another action, `log`, portal, ICMP types, host name, outbound rule or
destination; the box's own listeners from passes through it; ICMP from ICMPv6 and from TCP (one
protocol field); two rules of one family with different destinations. The merged rule matches the
union of its rules, nothing added.
A rule's seed is its flow, direction, family set and protocol (`rule-<flow>-in-46-tcpudp`), a
digest of the rest only where two derive alike; the first converge after the merge writes the new
rules beside the old per-port ones; the converge deletes those, marked and no longer derived, by the
digest of a `--check` run (the delete pass, below). A flow that
gains a second rule of the same kind (a source behind a gateway host's masquerade, entering on
the gateway's segment, beside the flow's own segment) moves both onto digests: the old item is
written anew under the new seed and stays behind under the old one until the delete pass removes it.
A source on a segment the box does not see (a container bridge behind a hypervisor that
masquerades it) arrives as the gateway host's address and is passed as that address on that
address's segment, the same address the destination host admits
([model/policy.md](model/policy.md#nat)); a flow to a service a host forwards also passes toward
the forward's published address.

Order. The derived rules of `rule`, `outbound` and `forward` hold sequences
`opnsense_converge_sequence_base` + 1 to + N (default 1000) in the model's order; a hand-made rule
sits ahead of them below the base and after them above the block. A block renders before the passes
it narrows: within a class blocks come first, and a `late` block that overlaps a derived pass sorts
in the derived flows' class ([model/policy.md](model/policy.md#rules)). The sequence is compared, so a
reordered policy rewrites the rules that moved.

Not verified against an appliance: alias naming, the `first:last` port form, a `port` alias,
`TCP/UDP`, `inet46` and an interface list on a filter rule (the 25.1 model takes each), `icmptype` values,
`IPV6-ICMP` and `ESP`, the captive portal table as a rule source, the forward's nested
source and destination, hybrid source NAT ahead of the automatic rules.

The delete pass of the filter rules and aliases. Every run searches both areas, an area that derives
nothing too, and reports per area `write N`, each `delete <uuid> <description>`, each `unmarked found`,
each `kept` and `refused` with its reason and one `delete set: N item(s), digest <d>`, `--check` included.
The set is every rule or alias whose description starts with `opnsense_converge_tag` and that the model
no longer derives, less the keep set: an unmarked item (the seed's admin rules and the firmware's
anti-lockout rule among them), an automatic or legacy rule (the rule search lists both; they are no
items of the model), an alias a remaining rule, a remaining alias or a searched NAT item names, and a
marked pass to the box itself or its addresses on its SSH or GUI port (the way in, `refused`, deleted
only where its uuid is in `-e opnsense_converge_delete_way_in`). `plugins/filter/opnsense_delete.py`
computes it. The write run deletes only with `-e opnsense_converge_delete_confirmed=<digest>` of that
set, by value as the target confirmation is, computed again before its first write and refused there
where it differs; without it, it writes as before and prints what it held back. Deletes come after
every write and apply of the run and before its `after` snapshot, rules before aliases; the `before`
snapshot of the store is the undo. A run narrowed by `_owner`, or with `_seed_prefix` under the default
tag, deletes nothing. The other areas still delete nothing.

Inputs. `opnsense_converge`: bound `_url`, `_api_key`, `_api_secret`, `_disposable`, `_items`, `_settings`,
`_patches`, `_subnets`, `_owned`, `_crl`, `_timezone`, `_way_in`, `_subscription_slot`, `_root_password_slot`, `_snapshot_slot`; per host `_areas`, `_delegate`, `_validate_certs`, `_seed_prefix`,
`_sequence_base`, `_firmware_mirror`; by level `_tag`,
`_timeout`; with `-e` `_target_confirmed`, `_takeover`, `_owner`, `_delete_confirmed`, `_delete_way_in`. `opnsense_bootstrap`: bound `_hostname`, `_domain`,
`_timezone`, `_webgui_port`, `_interfaces`, `_wan_gateway`, `_admin_source`, `_api_key`, `_api_secret`,
`_root_password_hash`, `_root_authorized_keys`, `_probe_host`, `_firmware_subscription`; per host the
firmware switches and `_dns_servers`. `opnsense_captive_portal`: bound `_url`, `_api_key`, `_api_secret`,
`_portals`; per host `_delegate`, `_validate_certs`.

Traps:

- The configuration snapshot holds the box's private keys, password hashes and API secrets:
  whoever reads the store reads them. git-crypt stores every version whole, so the store's
  repository grows by the file with each change. A `keychain` route whose `max_bytes` is below
  the file's size refuses it: route `host/<fw>` to git-crypt.
- The download needs an API user with all privileges or with "Diagnostics: Configuration
  History", and a box that keeps at least one backup; without either every run stops before its
  first write.
- `setBase` upserts a caller's uuid, so `add<Item>` is never called. `isUUID` takes version 4 only, hence the
  forced nibbles; Ansible's `to_uuid` is rejected.
- A miss answers 200 with the model's defaults, so an item without a description could never be told from
  an unset one. A validation failure is HTTP 200 with result `failed`.
- `no_log` would hide why a call failed; `opnsense_failures` reports a safe subset, never the arguments or a
  message that may quote a value.
- A select field reads back as a map, a multi-valued one in OPNsense's order and separator: compared as sets.
  `sequence` is compared: `getRule` returns what is stored (`setCopySequence` bumps it only for a copy).
  A key called `get` or `update` is dict's method to Jinja.
- Source NAT in OPNsense's default `automatic` mode does not apply a written rule; the `source_nat`
  root is set to `hybrid`, which keeps the automatic rules after the model's. A search lists the
  automatic rules too (`is_automatic`), never foreign.
- The image has no Python, and discovery hangs instead of failing: before the reboot everything is `raw`. A
  box that is OPNsense without a config stops the run, never a re-seed.
- A seeded gateway that fails validation is deleted by a migration, to syslog only: the default route is
  checked afterwards. A subscription in the seed makes the package set disagree with the repository, so
  `business.yml` runs apart; `firmware update` detaches and reboots, and nothing may follow it.
- Under an external issuer whose token carries no groups the portal admits every account of the issuer's
  domain: register its client as an Internal app at the provider, so only the organisation's accounts
  sign in, and give a guest an account in the domain by onboarding. `groups` on its `sso` is refused at
  load; Dex in front of the provider is the way if a site needs a group check
  ([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer)).
- A portal's `service/reconfigure` drops every session, so it is never called. Logout has two phases: the
  IdP's session first, the stock `access/logoff/<zone>` last, with no navigation after it.
- The live uuids of an appliance converged by other code read as foreign: expect a takeover on the first run.
- The server certificate's key is made on the box (`external`) and never read: a get of the item
  returns it, so only the request and the certificate are kept from that read. The site CA signs
  the request on the controller; `import_csr` checks the result against the box's authorities,
  hence `ca` first. A second `external` write would make a new key, so it is sent only while the
  item has no request.
- An IPsec local or remote names a certificate by `refid`, which OPNsense mints unless the caller
  sends one: the product derives it (13 hex digits, the mask) so nothing is read back to link them.
- The IPsec settings model's `enabled` links to the legacy flag and ignores a write: the service is
  switched on through `connections/toggle` and reconfigured once, after the last area.
- The IKEv2 client of macOS sends no certificate request. With the OPNsense default for sending
  the certificate (only if asked) the box then sends none, and the Mac fails with "No certificate
  payload received". That is why the product sets `send_cert` to `always`
  (`python/model/src/fundament_model/opnsense.py`); it must not be reset to the default. Seen by
  the operator on a site's appliance, 2026-12-04.
- Policy-based IPsec arrives on the IPsec group, `enc0`, which needs no assignment: the `ipsec`
  interface takes `key: enc0` and the vpn segment's rules land there. An assigned `opt<N>` works
  too where a site assigned it by hand.
- A certificate opens the pools of the segments it names and no other: each connection takes
  only a certificate under the VPN CA that carries its segment's identity, and whom a
  certificate names is asked when it is issued
  ([model/people.md#vpn-identities](model/people.md#vpn-identities)). A client sends one such
  identity as its local identifier, so a person of two segments holds one certificate and two
  VPN profiles to the same server. A segment without `members` admits nobody and gets no
  connection. The pool is IPv4; `prefix6` is not handed out.
- Nothing is pruned: the connection of a segment that is gone, or lost its `members`, stays on
  the box and goes on taking the certificates that name it, until deleted by hand.

## VPN client certificates

Persons' VPN certificates have a root of their own, the VPN CA (`site/ca/vpn`,
`public/site/ca/vpn.pub`); the IKEv2 server's certificate stays the site CA's. On a site with a
`ca` service the online signer issues them, where its sign-in can say whom a segment admits
([identity.md](identity.md#who-the-sign-in-admits)), at the person's enrolment
([below](#a-persons-vpn-certificate-at-enrolment)) or from a request in a file
([below](#a-certificate-from-a-request-in-a-file)). Without a `ca` service,
`fundament.network.vpn_client_cert` (a controller play) does: `-e person=<login>
-e csr=<path> -e dest=<absolute path of the certificate to write>`. The key is made on the person's device, so only its CSR reaches
the controller; the certificate carries the person's login as subject, their mail and one
identity per segment that admits them ([model/people.md#vpn-identities](model/people.md#vpn-identities)),
and client usage only. Off a local site the play first reads the person's groups at the
directory or at Google, and without that answer it signs nothing. It writes the certificate to
`dest` and `site-ca.pem` beside it, the CA the device verifies the server by. Re-running with
the same `dest` keeps a certificate that is still good; it lasts `days` (default 60) and is
renewed within `renew_days` (default 20). The controller path has no revocation and keeps no
record: a departed person's certificate stays valid until it expires, so keep `days` short, and
`fundament ca list` does not know it.

The certificates are the same whichever host terminates IKEv2, the appliance or a Linux host
([The IKEv2 responder of a Linux host](#the-ikev2-responder-of-a-linux-host)); the revocation
list reaches either at each converge and in the run of a revocation, and a Linux host fetches it by
a timer too ([The revocation list of a Linux responder](#the-revocation-list-of-a-linux-responder)).

A site whose appliance keeps hand-made IPsec leaves `trust` and `ipsec` out of
`opnsense_converge_areas` and imports the VPN CA by hand (System, Trust, Authorities, without
its key). Where it moves to the product's, people get their certificates first, then the areas
go on and the hand-made connection is removed in the same sitting: the converge removes
nothing. The online signer's CRL reaches the box at each converge and in the run of a
revocation ([identity.md](identity.md#the-online-signer-step_ca)). The list the box holds is
good for `crl_hours` (default 24): converge at least that often; no timer on the box refreshes
it, and nothing alerts on the box's copy.

### A person's VPN certificate at enrolment

<!-- docs-lint: ignore doc/approval-formats.md -- a path in the approval tools' repository, not in this one -->

On a site with a `ca` service the person's first certificate is signed at their enrolment, from
the request their machine made (`vpn_request` of the enrolment, the approval tools' formats
`doc/approval-formats.md` sections 10, 12 and 14, checked against their commit `b2a3ce4`; the
code is `fundament_cli.enrolment`). The key never leaves the person's machine.

- **The bundle's `vpn` member** (`fundament person invite`) holds `server` and `remote_id`, the
  one public name of the appliance a client dials, which is also its IKE identity;
  `client_ca`, the VPN CA's certificate (never the TLS root); `domain`, `vpn.<base domain>`, the
  domain of the segments' identities; and `signer`, the online signer's URL, where the
  certificate renews. A site whose persons take no certificate, or that has no `ca`
  service (the chain ends in the signer's intermediate and renews there; its certificates come
  from the controller play), has no `vpn` member. A site with a signer and more than one
  appliance that takes persons over IKEv2 gets no bundle: it names one server.
- **`fundament person enrol FILE [--out DIR]`**, where the request carries a `vpn_request`,
  asks the holder of the memberships first (persons.yml on a local site; the directory or
  Google, `network.vpn_groups`), has the signer sign the request for the segments that admit
  the person (`network.vpn_sign`, which asks the holder once more and refuses a name its
  answer does not admit; then the signer's `fundament-ca-sign`, its `enrol` provisioner),
  checks the answer as the person's machine will (the intermediate under the VPN CA, the
  certificate under the intermediate over the request's key, its identities exactly the ones
  the model named) and writes `<login>-<site>.vpn` into `DIR` (the working directory), before it
  writes the keys. The administrator sends that file to the person by any channel, as the
  bundle went; it holds no secret. A person no segment admits gets the four keys and no file,
  and the run says so. No answer of the holder, a failed signature or an answer that does not
  check refuses the run before anything is written and keeps the code, so the same request is
  taken again; a certificate the signer made before a later failure stays unused in its journal
  (`fundament ca list` shows it, `fundament ca revoke` ends it, and so does the next enrolment of
  the person).
- **A new certificate replaces the earlier ones.** A person holds one enrolled machine: one
  block of four keys in `persons.yml`, which a replaced machine replaces, and the model has no
  second one. So last, once the document, the keys and the deleted code are done, `enrol`
  revokes every other certificate the signer holds valid for the login (`identity.ca_revoke`
  with `keep_serial`, the program's `--except`; renewals of the old certificate are among
  them), takes the list to the appliances and ends the person's tunnels, and says the serials
  (never a key). A revocation is what ends an old profile, and the profile stops connecting at
  the responder's next fetch of the list. Where a revocation fails, the run says the earlier
  serials and the command for each (`fundament ca revoke SERIAL`), the new certificate stays
  valid, and the exit is 1; a signer whose journal does not show every certificate its key ever
  signed ends the run the same way, as in an offboarding. A new signer is not one: its key
  carries the moment its key first lay on the signer's host, and a journal that starts with it is
  whole although it is days old, so a first enrolment ends at `no earlier VPN certificate was
  valid` with exit 0. Where the run says the journal "does not reach back to the key's first
  hand-over", it was lost or cut, or the host was rebuilt with the old key, and what the old
  host signed is not seen. `--in-person` changes nothing of it,
  and `enrol` has no check run: `fundament ca list LOGIN` shows beforehand what is valid. A
  certificate from `fundament person vpn-cert` is a certificate of the login like another and
  goes with the others; a person who administers over the VPN from a machine that has no
  enrolment, and enrols another, has that machine's certificate signed again afterwards.
- **The identities** are `<login>@<segment>.<vpn.domain>`, lower case, one per segment that
  admits the person, beside the person's mail; the login is the bundle's `person`. The grammar of
  a login, a segment's name and the domain admits no upper case, and a person's mail under the
  domain is a load refusal.
- **The anchor of the signer's TLS certificate is `vpn.client_ca`**, the VPN CA, not the TLS
  root. step-ca issues its own TLS certificate from its intermediate, which the VPN CA signs;
  the role gives it the VPN CA as its root and the TLS root has no part in it. A person's
  machine checks `https://<signer>` under the bundle's `client_ca`.
- **A renewal keeps key and names.** The `enrol` provisioner has renewal on
  (`disableRenewal: false`): the machine renews with the certificate itself over mutual TLS, as
  step-ca does for every certificate it issued, with the same key, subject and names and new
  dates, lasting the same `vpn_days`. step-ca takes the renewal from a certificate it issued and
  that is not revoked; a lapsed one is not renewed (`allowRenewalAfterExpiry: false`) and the
  person enrols again.
- **What bounds renewal: nothing but a revocation, and step-ca has no setting for more.** The
  operator accepts that price: the VPN key lies in a file, and a copy of key and certificate
  renews until the site revokes the certificate (`fundament ca revoke`, the list names those a
  group no longer admits). Read in step-ca 0.30.2, the current release of smallstep's apt
  repository, from its source (the module `github.com/smallstep/certificates` v0.30.2,
  `authority/tls.go` `renewContext`, `authority/provisioner/controller.go`
  `DefaultAuthorizeRenew`, `cas/softcas/softcas.go` `RenewCertificate`) and measured on that
  binary in a throwaway signer with the `enrol` provisioner's settings: a renewal is refused for a
  revoked certificate, one not yet valid, a lapsed one (`allowRenewalAfterExpiry: false`) and a
  provisioner with `disableRenewal`, and for nothing else. The new certificate takes the old one's
  lifetime, key and every extension but the authority key identifier, so a template could stamp
  a first-issue time that survives every renewal, yet nothing reads it: webhooks and the
  authority policy run when a certificate is issued, not when it renews, and the provisioner
  claims have no maximum age or count. A limit is therefore code the signer does not have: the
  signer built as our own binary on step-ca as a library (`authority.WithAuthorizeRenewFunc`, a
  Go build and release of ours in place of the apt package), or a proxy of ours in front of
  `/renew` reading the certificate's extension (it must terminate the signer's mutual TLS). What
  the signer has is `disableRenewal: true` on the `enrol` and `login` provisioners: every
  certificate is then a new issue, which needs the administrator (or the person's sign-in where
  the site has one) every `vpn_days`. Nothing of that is built. A renewal the signer refuses (a
  revoked certificate) answers HTTP 401 with the body `{"status":401,"message":"The request
  lacked necessary authorization to be completed. Please see the certificate authority logs for
  more info."}`, which is what a pledge's renewal sees after a revocation. A lapsed certificate
  never gets that far: the signer's TLS handshake ends with the alert `certificate expired`, so
  the pledge sees a failed connection and no HTTP answer.
- **The IKE proposals.** The connection and its child state them, never OPNsense's `default`
  (strongSwan's own list, which on 6.0.x still admits 3DES and SHA-1): IKE
  `aes256gcm16-sha256-x25519,aes256-sha256-modp2048` and ESP `aes256gcm16-x25519,aes256gcm16,aes256-sha256`,
  entries of the fixed list of OPNsense 26.1 (`IPsecProposalField`, read from its source, not run on an
  appliance). The first is X25519 with AES-256-GCM, the second what macOS offers when a profile names
  none (a profile made before the change, still admitted), the ESP entries with and without PFS.
  No entry of 26.1 holds ML-KEM, so the appliance offers no hybrid exchange; MOBIKE is on and the
  server's certificate is sent always. Whether a Mac completes the exchange is the hand check below.

Not verified on a real site: no appliance, directory, Google or Mac ran, and step-ca only in a throwaway signer. The template
`enrol.tpl` reads the identities from `.Token.user.names`: `step ca token --set-file` puts its data
under the token's claim `user`, which the template reads and step-ca (0.30.2, step-cli 0.31.0) was
run on to show; a token without a name issues nothing, and `fundament-ca-sign` compares what was
issued with what it asked before it answers. That the renewal works as written is step 5 of the hand check
([The first VPN of a site](#the-first-vpn-of-a-site)).

### A certificate from a request in a file

`fundament person vpn-cert [--site DIR] LOGIN REQUEST [--out DIR] [--at HOST=ADDRESS]` is the
enrolment's signature without an enrolment, on a site with a `ca` service: for a machine that has
none, the first of them the controller's on a cloud start. `REQUEST` is a PEM signing request in the
form of the enrolment's `vpn_request` (ECDSA P-256, one common name that is the login, no attribute,
signed with SHA-256). The command asks the holder of the memberships, has the signer sign for the
segments that admit the person, checks the answer as the enrolment does and writes
`<login>-<site>.pem` (the certificate, then the intermediate) and `site-ca.pem` into `DIR`. It
writes nothing into the site or the store. `--at` is for the cloud VM whose responder ends the VPN,
while its public name does not answer; its plays make no first contact, so it is refused where no
key of that VM is known here
([converge/index.md#the-way-to-a-cloud-vm](converge/index.md#the-way-to-a-cloud-vm)). No invitation
ties the request to the person's machine: sign a request only that you made yourself or got from
its owner by a way you trust, since the certificate renews at the signer until it is revoked. It is
the operator's: an agent session is refused.

### The first VPN of a site

Six properties rest on what the responder and the Mac do, which no test runs. They hold for
the appliance and for a Linux host alike; where the steps name the appliance's GUI, the Linux
host's commands follow in brackets (`sudo` on the host). Check them by hand at a site's first
VPN under the product, before persons use it, and keep the date, the product commit, the
environment and the result in the site's decisions file; the result holds for that commit. `<A>`
and `<B>` are two vpn segments of the responder that have `members`, `<name>` its public name, `<throwaway>` an enabled person in the members group of `<A>` and not
of `<B>`, with a VPN certificate on a Mac.

Setup, on the Mac: an IKEv2 VPN configuration with server address and remote ID `<name>`,
certificate authentication with the throwaway's certificate, the site CA trusted, and local ID
`<throwaway>@<A>.vpn.<base domain>`.

1. **macOS sends the profile's local identifier.** On the Mac: connect. On the appliance: VPN,
   IPsec, Status Overview (Linux host: `swanctl --list-sas`). See: a session whose remote
   identity is exactly the local ID.
2. **The appliance selects the connection by it.** Same session. See: it stands on the
   connection `IKEv2 <A>` (Linux host: `ikev2-<A>`), and the Mac's tunnel address lies in the
   prefix of `<A>` (Linux host: the address in brackets on the `remote` line).
3. **A certificate of one segment gets no address of another's pool.** On the Mac: change the
   local ID to `<throwaway>@<B>.vpn.<base domain>`, connect; then to the throwaway's mail,
   connect. See: both fail, and the appliance's IPsec log (Linux host: `journalctl -u strongswan`)
   names no connection that accepts the peer.
4. **A revoked person's tunnel ends.** On the Mac: the local ID of `<A>` again, connected. On
   the controller: `fundament ca revoke --site <site> <throwaway>`. See: `revoked <serial>`, a
   changed task `End the person's live tunnels` on the appliance (on the Linux host: `... on the
   Linux responder`), exit 0, and the Mac disconnected. On the Mac: connect again. See: it fails. Then on the controller `fundament ca
   list --site <site> <throwaway>`: the certificate `revoked`, and the responder's revocation
   list dated by this run (Linux host: `swanctl --list-certs --type x509_crl`). Whether OPNsense
   hands an imported revocation list to its IPsec responder is not established, and nor is it that
   strongSwan applies the list the role places under `x509crl` to a client's certificate: a Mac
   that connects again is a defect of the product, and until it is mended a revocation holds at
   the signer only.
5. **A certificate signed at enrolment renews at the signer.** On the Mac, with the throwaway
   enrolled: `step ca renew` against `<signer URL>` with the root's fingerprint, the certificate
   and its key (or `pledge`'s renewal when built). See: a certificate with the same key and
   names and later dates, and the TLS handshake with the signer verified under the VPN CA's
   certificate alone. On the signer's host: `journalctl -u step-ca` names the `enrol`
   provisioner for the first certificate and for the renewal.
6. **The IKE proposals meet.** Step 1 connecting at all shows it; if it does not connect, the
   responder's IPsec log (Linux host: `journalctl -u strongswan`) names the proposals macOS sent
   and the ones it holds.

## The resolver of a Linux host

A `dns` service may be provided by a managed Linux host, a cloud VM or a hub, as well as by the
appliance. `fundament.network.unbound_resolver` installs Unbound there and writes one drop-in,
`/etc/unbound/unbound.conf.d/fundament-resolver.conf`; `unbound_stub_zones` runs after it with the
forwards of the site's `dns-zone` services ([Dynamic zones](#dynamic-zones)). The host is no
appliance: the appliance's resolver is `opnsense_converge`'s.

A site that runs another engine there (a filtering resolver in a container, installed by its own
role) states a service type of its own with `resolver: true`, as a proxy of its own is a type with
`proxy: true`, and its service is of that type. The product's resolver contract below holds for it
as for a `dns` service: who is handed the address, the derived flow, the endpoints, `suffixes`
and `upstreams` where the type declares them, the split DNS of a cloud VM and the zone flows. The
product installs neither `unbound_resolver` nor `unbound_stub_zones` on its provider; the site's
role does the work, and takes the zones to forward from the binding `site_zone_forwards`
(`zone_forwards`: `zone`, `addresses`, `private`, as `unbound_stub_zones` renders them) and the
names from `site_names`. The type offers port 53 on udp and tcp; the load refuses one that does
not.

What the model offers the resolver on, and what the drop-in derives from it:

- **It listens** on the host's addresses on the segments of the service's endpoints (all the
  segments the host holds an address on, where the service lists none), and on loopback, with
  `ip-freebind`, so a segment that is not up when Unbound starts does not stop it. A pool of the
  host's IKEv2 responder is one such segment: the gateway row of the pool is an address of the host,
  which the responder's role puts on it. Not the address of an Incus host's managed bridge, also
  where the service names the bridge's segment: Incus' own dnsmasq serves DNS there.
- **It answers** loopback and the prefixes of every segment whose clients the model hands one of
  the host's addresses as their resolver (`servers.segment_resolvers`: a provider on the segment,
  else the nearest address the flows admit): the segments of the endpoints and those the flows
  reach, and the foreign prefixes (the mesh's) that a flow admits to port 53. Every other source
  is refused, `any` included. A segment the model hands another resolver, or none, is not
  answered.
- **It answers the site's names** as the appliance's Unbound overrides do, one `local-data` record
  (A, and AAAA where the name has an address6) per live name (`query.live_names`): a retired name
  is not answered, a name under a `suffixes` entry is.
- **It recurses** for everything else, with no forwarders: the appliance's Unbound has none
  either. Validation is Debian's default, on; the appliance's is off. A forwarded zone is
  `domain-insecure` in the stub drop-in, so a zone the site serves unsigned still resolves.
- **The IKEv2 responder** hands its pools the resolver the model offers them
  (`responder.connections`, the same query the appliance's pool uses): a pool whose clients reach
  this host's resolver gets its address as their DNS. The address is the pool's gateway row of the
  host; the tunnel carries it, the hub's input chain admits it and the pool is never handed it
  ([the responder](#the-ikev2-responder-of-a-linux-host)).
- **On a cloud hub** the input chain drops what no rule admits. `cloud_hub_firewall` admits port 53
  to the clients the policy's flows name (`dns-<segment>-<host>` for each segment the service is
  offered on), on the interface the address is on (`cloud_hub_firewall_resolver`), a pool through
  its tunnel only, and on an Incus host DHCP and DNS from the guests of the bridge.

### Which resolver the hosts of a cloud part ask

| Host | The site's private names | Every other name |
|---|---|---|
| the cloud VM that provides the resolver | its own Unbound, at `127.0.0.1` (`split_dns`) | the resolvers of its network, and its Unbound |
| another cloud VM the model hands this resolver | the resolver's address it reaches, such as the gateway's on the WireGuard segment (`split_dns`) | the resolvers of its network, and the site's resolver |
| a cloud VM that is a Proxmox node (class `hypervisor`), a hub included | its resolver file, a plain file the node role writes (`split_dns` leaves the node: the file has no routing by domain): the resolver this table names first (its own Unbound at `127.0.0.1` where it provides the site's `dns`), then the network's (the service's `upstreams` for its own host); a server that is down is skipped at once | the same file, in that order |
| a guest of an Incus host | the bridge's dnsmasq, which asks the host's resolver, so as the host | as the host |
| a client of the IKEv2 responder's pool | the pushed address, the host's own in the pool, through the tunnel; the site's private domains are pushed beside it (INTERNAL_DNS_DOMAIN), and a client that honours them asks that address for those names alone | the client's own choice |
| the image builder of a node estate | no way: the resolver of its network alone | the resolver of its network |

`fundament.network.split_dns` writes one drop-in of systemd-resolved
(`/etc/systemd/resolved.conf.d/90-fundament-site-names.conf`): the resolver as the global `DNS=` and
the site's private names as route-only domains. The names are the zone of each live name (a name
directly under the base domain stands for itself) and each zone the resolver forwards; a cloud
VM's public name is never one, and a zone that holds one is listed name by name, so a spoke dials
its hub by a name that needs no tunnel. A name under these domains is asked of the site's resolver
alone. Every other name is asked of both, and the first successful answer counts: the site's
resolver sees what a cloud VM asks.

While the site's resolver is down:

- the private names fail; the bridge's dnsmasq still answers a guest what it holds in its cache;
- public names resolve through the resolvers of the host's network;
- where the resolver is unreachable rather than stopped (a spoke whose tunnel is down), a public
  name that does not exist is answered only when the query times out.

Elsewhere nothing of this runs. The product writes `servers.resolvers` (for a resolver's own host
the service's `upstreams`, never itself) on a container a Proxmox node creates and on the node; a
managed VM keeps the resolver its network gives it, and so does a cloud VM that reaches no Linux
resolver of the site.

Measured on the files the roles render for a gateway host, in network namespaces with Debian 13's
packages unpacked (Unbound 1.26.2, dnsmasq 2.91 started with the flags Incus 6.0 passes,
systemd-resolved 257, strongSwan 6.0.1, iptables 1.8.11, nftables 1.1.3; throwaway keys): the
table above for the host, a guest, a peer on the WireGuard interface and a pool client, and the
three points while it is down; `split_dns`' tasks, all but the restart of systemd-resolved, ran
there twice (the second changes nothing) and refused both cases of the trap below. Not run: Incus
itself, Ubuntu's builds, a second host's own systemd-resolved with its drop-in, the units under
systemd, a real host.

### The resolver file of a Proxmox cloud node

The node role writes `/etc/resolv.conf` in phase os (`fundament.linux.resolver_file`) from
`proxmox_dns_servers`: the node's own Unbound (`127.0.0.1`) where it provides the site's `dns` and
chose no other resolver, else the resolver of the site the model hands it, then the network's
(for a resolver's own host the service's `upstreams`). The model refuses a node whose list would
hold loopback alone: Unbound starts in phase service, and the phases before it, apt among them,
would have no resolver. Where the model has no server for the node at all, the file is not written
and the provider's stays.

Who else writes the file on the provider's Debian 13 image (read from the role, its packages and
the vendors' documentation; not run on a provider's image):

- The role replaces a link (systemd-resolved's stub) with a plain file and does not write through
  it. systemd-resolved, where the image has it, writes below `/run/systemd/resolve/` and leaves a
  plain `/etc/resolv.conf` alone; systemd-networkd hands a lease's DNS to resolved, not to the
  file. The role installs no other writer: `ifupdown2` only reads the interfaces file, which on a
  cloud hub is the provider's own and names no lease.
- cloud-init writes the file only where `manage_resolv_conf` is set, which a stock image does not.
- Proxmox rewrites it only when its API sets the node's DNS, which nothing here does.

systemd-resolved is no writer of the file but stands between a program and it: the provider's Debian 13
has `hosts: files myhostname resolve [!UNAVAIL=return] dns` in nsswitch, so `getent`, Python and every
program ask resolved, and resolved treats a plain `/etc/resolv.conf` as its global servers and keeps one
of them until it fails. A public name that the node's own Unbound cannot recurse (SERVFAIL, before the
network is up or while a root server is unreachable) moves resolved to the next server, a public one, and
it stays there: the private name of a guest on the hub's bridge then gets the public NXDOMAIN, while
`dig @127.0.0.1` answers it. The role that writes the file therefore stops and masks
systemd-resolved where the unit exists, and glibc asks the file's servers in order at every lookup.
Measured on a trial machine, as the hub, with the resolved at `Current DNS Server: 9.9.9.9`
(`getent` of a guest's name: exit 2; masked: the address). The hub's converge shows it as the task
`fundament.linux.resolver_file : Take systemd-resolved out of the way of the file`, `changed` once.

What only the first real run shows: whether the provider's image sets `manage_resolv_conf`, adds a
cloud-init module that writes the file, or has a unit that links it back at boot. The second
converge shows it: a file put back between two runs makes the resolver task report `changed`.

Before Unbound runs (the first converge, every phase before service) `127.0.0.1` has no listener.
A datagram to a loopback port with none is answered by the kernel at once, which glibc's resolver
takes as a refusal and answers by asking the next server of the file, with no timeout. Measured on
Debian 13 (glibc 2.41) with a file naming a refused `127.0.0.1` and a second server that answers:
`getent ahostsv4` (`getaddrinfo`, which apt uses) takes 1 to 2 ms. glibc keeps the file's order, so
a started Unbound is asked first and the site's names resolve.

Traps:

- An Incus host's managed bridge has a dnsmasq of its own that serves DNS on the bridge's address,
  and its guests are told that address. Leave it so: `dns.nameservers` or `raw.dnsmasq` set by hand
  take the guests past the host's resolver, and the product sets neither. On a cloud hub the input
  chain needs its own rule for the bridge: Incus' nftables accept does not lift the drop (measured:
  without the rule a guest gets no lease).
- `split_dns` stops on a host whose `/etc/resolv.conf` is not systemd-resolved's stub, and on one
  where another `DNS=` of `resolved.conf` is set: that server would be asked for the private names
  too.
- A name the model holds is asked of the site's resolver alone, also where the public DNS answers
  it as well; a cloud VM's public name is the exception.
- A host that stops matching keeps the drop-in: no role removes it.
- A change of a listening address restarts Unbound, which empties its cache.
- What the resolver answers and what the host's firewall lets in are two lists: the first is
  derived here, the second is the policy's flows. A segment offered by endpoint whose packets no flow
  admits is asked by nobody.
- A host that serves a `dns-zone` with NSD on port 53 beside the resolver is refused at load
  ([Dynamic zones](#dynamic-zones)).

## The IKEv2 responder of a Linux host

A site's IKEv2 responder may be a managed Linux host, a cloud VM, instead of the appliance
([adr/ikev2-responder-may-run-on-a-linux-host.md](adr/ikev2-responder-may-run-on-a-linux-host.md)).
`fundament.network.ikev2_responder` renders strongSwan (swanctl, `charon-systemd`) from the same
model words as the appliance's `ipsec` area, so a profile on a Mac works against either: the VPN
CA, the identity `<login>@<segment>.vpn.<base domain>`, one connection per pool, the signer's
revocation list.

What a site writes:

- the service `ikev2` `provided_by` the host, on the segment it is reached on, and a flow from
  `any` to it (the derived `listener` flow states it);
- an interface `{name: ipsec0, type: ipsec}` on the host, with no `key` and no MAC, and the gateway
  row of each vpn segment on it (`attachments/<segment>.yml`, `owner: <host>, interface: ipsec0`);
  the role makes it a dummy link that holds the host's address in each pool;
- `members` on each such vpn segment (without it the segment has no connection), and no `egress`:
  the loader takes it from a segment an appliance gateways, so what a pool reaches is its flows';
- a public name of the host (`names`, `public: true`, `vpn: true` where it has more than one): the
  server certificate's name and the IKE identity. The host has `host_tls`'s pair, which the role
  uses. A cloud VM's name is `<name>.<base domain>` and no record of the resolver (its address is the
  provider's): the one reader of every name, `query.public_names`, takes it from the host's `names`,
  the certificate carries it, the bundle's `vpn` member and a person's profile dial it, and the
  public zone answers it with the dynamic record `provision` writes. The load refuses a responder
  whose name no record answers: no `public-dns` provider, or a zone the name is outside of;
- the files `public/site/ca/vpn.pub` and, with a `ca` service, `intermediate.pub`, committed;
- a host whose firewall leaves forwarding to the responder: the class `cloud-hub` (raw iptables,
  `FORWARD` open; the hub's role admits IKE, NAT traversal and ESP from the flows to the service, and
  what a pool reaches on the host itself, below).
  A host behind ufw is refused at the load. A host that carries guests passes it, and what its
  hypervisor's firewall does with forwarded traffic is not read here.

What it derives, in `fundament_model.responder`:

| What | From |
|---|---|
| connection `ikev2-<segment>`, pool | a vpn segment with `members` whose gateway row is on the host's `ipsec` interface: its prefix without the host's own address, the resolvers it reaches (pushed to the client) |
| the pool's private domains | where the pool is handed a resolver: the domains `split_dns.private_domains` states for the hosts that own those resolvers (the zone of each live name, a name directly under the base domain standing for itself, each forwarded zone; never a cloud VM's public name, never empty), the same for every pool of the host. Pushed as pool attribute `25` of `swanctl.conf`, INTERNAL_DNS_DOMAIN of RFC 8598, one attribute per domain, with the resolver (`dns`). The daemon sends them whether or not the client asked; whether a client acts on them is the client's: the built-in IKEv2 client of macOS 27 takes them (read at a site on 2026-12-23: after a reconnect `scutil --dns` shows one supplemental resolver per domain on the tunnel interface with the pool's resolver as its nameserver, and the responder's journal shows the IKE_AUTH response carrying the domains), and so does iOS 10.3.1 and newer; a client profile needs no domains. A pool that is handed no resolver gets none. The appliance's pool carries no such attribute: its pool model (`ipsec_pool`) has the fields `enabled`, `name`, `addrs` and `dns` only |
| the host's address in each pool | the segment's gateway row, as a `/32` on a dummy link of the interface's name (`fundament-ikev2-address.service`) |
| `remote` | `auth = pubkey`, `id = *@<segment>.vpn.<base domain>`, `cacerts` the VPN CA and the online signer under it; never the site CA, which signed the server's certificate; `revocation = ifuri` |
| `local` | the host's certificate (`host_tls`, the site CA's) and the first public name as the identity; `send_cert = always`, which macOS needs |
| child `local_ts` | the destinations that pool's flows allow (a flow from a group of pools counts for each pool among its sources; a flow toward a host name for none: only the appliance resolves a name), every address where a flow reaches the internet, and the host's own addresses its flows name; empty (the host's address the client dials alone) where the pool has no flow |
| forward chain | an nftables table `inet fundament_ikev2`: a drop for a pool's address that did not arrive out of its tunnel, the pool's flows in order, then a drop for the rest to and from a pool. Destinations are the segments the host holds an address on and those its WireGuard peers are routed (`allowed`), and the internet |
| what a pool reaches on the host itself | `cloud_hub_firewall_pool_flows`, of the hub's role: each flow from a pool whose destination is an address of the host (a service the host provides, a segment it holds an address on, the host's address in a pool), as the host's own rule set states it (`host_rules`) |
| NAT | a pool's traffic to the internet leaves translated to the host's address; toward the site's segments nothing is, so each destination routes the pool back |
| the signer's CRL | fetched by the host from the signer's https endpoint (checked against the VPN CA) at each converge, by a timer and in the run of `fundament ca revoke`, which ends the person's live tunnels (`swanctl --terminate`, per IKE SA); strongSwan runs only while the list held is current ([below](#the-revocation-list-of-a-linux-responder)) |

The connection offers, in this order, never strongSwan's `default` set (it holds 3DES and SHA-1
until strongSwan 6.2.0, so what the responder admits is written here and not in the release):

| | IKE | ESP | For |
|---|---|---|---|
| 1, hybrid | `aes256gcm16-prfsha256-x25519-ke1_mlkem768` | `aes256gcm16-x25519-modpnone` | a client that takes ML-KEM (RFC 9370); only where the host's strongSwan provides it |
| 2, classical | `aes256gcm16-prfsha256-x25519` | the same | a client that takes no hybrid |
| 3, before | `aes256-sha256-modp2048` | `aes256-sha256-modpnone` | a profile made before this change: what macOS offers when a profile names none (read from strongSwan's page for Apple clients) |

The hybrid of the IKE SA covers its child SAs (RFC 9370, 2.2), so no ESP proposal asks for it.
Whether the host's strongSwan provides ML-KEM is its OS definition's `ike_ml_kem` (no OS of the
product's does today: Debian 13 carries strongSwan 6.0.1, whose OpenSSL plugin holds no ML-KEM
code); the role asks a running daemon (`swanctl --list-algs`) and refuses where it lists no
`ML_KEM_768`, and a check run of the converge (`--check`) says which proposals a run writes. The `ikev2`
service's param `key_exchange` is the site's word: `preferred` (default) offers all of them,
`required` the hybrid alone, and the load refuses `required` on a responder that cannot offer the
hybrid (no proposal would be left, nobody would connect). The key exchange the responder offers
reaches the person's bundle as `vpn.key_exchange` (`hybrid` or `classical`), written only where
the site states that the pinned `pledge` reads it ([approvals.md](model/approvals.md)).
A pledge release older than the one that reads `vpn.key_exchange` writes a profile that names no
proposal; a pledge that reads the member (`reads_key_exchange` of `client_release`) writes X25519 with
AES-256-GCM and SHA2-256, and the hybrid where the bundle says `hybrid` and the Mac runs macOS 26 or
later. Whether a Mac completes the exchange, with a
profile made before and with one made after, is the hand check
([The first VPN of a site](#the-first-vpn-of-a-site)), also for step 6 there: connected, the
Linux host's `swanctl --list-sas` names the IKE and ESP algorithms the Mac used (a profile made
before: `AES_CBC_256`, `PRF_HMAC_SHA2_256` and `MODP_2048`).

What a pool reaches on the gateway host itself is the hub's input chain's, not the forward chain's: a flow
from a pool to the host (the controller's ssh to the `sshd` service, a scrape of the metrics port, a
flow to a segment the host holds an address on) is admitted in `INPUT` from the pool's prefix to the
addresses the flow names (which are also in the child's `local_ts`: a client sends into the tunnel only what a
selector names), on its protocol and ports, for a packet that came out of an IPsec tunnel
(`-m policy --dir in --pol ipsec --mode tunnel`), and nothing else from a pool is: the default drop
stays. A pool's decrypted traffic enters on the host's public interface with the pool's address, so
only that match tells it from the same address in clear, which a forged packet from outside is; the
forward chain drops that address in clear too, first of its rules. A flow is the site's to write: the
model derives none for the controller's ssh to a gateway host, so a controller whose segment is a pool
of the gateway needs one (`{from: admin-sources, to: {service: sshd}}`, or a flow to a segment the
host holds an address on). The pool's own scrape source is no longer a clear-text source of the
metrics port: it is a pool flow. Passing the forward chain: the same flow to a guest of the host's
bridge, and to a segment behind a WireGuard peer, is a row of the chain and the hub's `FORWARD` stays
open for it.

The way in when the responder is down: the host is the gateway of the pool the controller may sit on, so
what ends the pool ends the controller's way in. The role `wg_fallback_ssh` runs on every such host
(a `base` row selected by the same predicate as the responder's) and opens public SSH, the port of
`wg_fallback_ssh_port`, while `strongswan` is not active: a unit that was never installed, a failed
start (a refused configuration), a start held back for want of a current revocation list and a stop. On a cloud VM the controller
uses the door by itself, at the host's public name or the address `--at` states, and reaches what lies behind the host through it
([converge/index.md#the-way-to-a-cloud-vm](converge/index.md#the-way-to-a-cloud-vm);
[operate/first-install.md#a-site-that-starts-in-the-cloud](operate/first-install.md#a-site-that-starts-in-the-cloud)). The first
converge arrives at the provider's address; the role runs in phase `access`, before the hub firewall's
default-drop, installs `iptables`, takes the watchdog's first tick and waits for it, so a run that
fails anywhere later is run again from the controller
([operate/first-install.md#a-converge-that-fails](operate/first-install.md#a-converge-that-fails)).
Every tick the watchdog deletes the `INPUT` rules that carry its tag and are not its current rule, so a changed
port leaves no old door; on a hub, the hub firewall keeps that tagged rule when it retires the rules of its old
form ([cloud.md](cloud.md#cloud_hub_firewall)).
SSH on keys only is the host's own `sshd` policy; the door adds no account and no source rule,
since the controller's public address is not a model value (the existing door is built so). The
firewall's own state is the answer on every tick, so a role that removes the rule is survivable. The
door is no way around the responder when it runs: closed once the converge has taken its last tick
and the marker is gone, only the host's other admitted paths stay (the hub's tunnel). Not verified on a real host: the converge's own tick and the door through a
failed run; the order of the tasks is what is checked. The
controller's way in while the responder runs is what a pool reaches on the host itself, above: run
against a real ESP tunnel between two network namespaces and the role's own rules, not against
strongSwan on a host.

Traps:

- strongSwan's default sends no certificate to a client that sends no request; the role sets
  `send_cert = always` and the load of the file must not lose it.
- strongSwan admits a certificate while it holds no revocation list at all, under every policy but
  `strict`, and `strict` refuses every client: it asks a list for the signer's own certificate too,
  which nobody issues. So the connections say `ifuri`, which refuses a certificate the list names
  and every certificate once the list has lapsed, and the daemon does not run without a list
  ([above](#the-revocation-list-of-a-linux-responder)). A site cannot choose another policy.
- The forward chain cannot override another firewall's drop: only the hub's `FORWARD` policy
  `ACCEPT` lets it work, hence the refusal of ufw.
- The host must route each pool back: a destination that answers to the pool through its default
  route, not through the host, never completes a flow. A WireGuard spoke behind the host takes the
  pool in its peer entry for the host's tunnel.
- A segment no flow reaches from a pool still gets its resolvers pushed; a client's queries to them
  cross the tunnel only where the child's selectors hold their addresses.
- strongSwan hands a subnet out from its first address, the host's own included (measured on 6.0.1:
  the first client got it), so each pool is written as the ranges around that address.
- The interface of the gateway row must be no interface the host already has: the unit that makes
  the dummy link fails. A host that stops being a responder keeps the unit and the link.
- strongSwan matches a revocation list to the authority by its authority key identifier. A list
  without that extension is loaded and listed, yet `relaxed` reads "certificate status is not
  available" and lets the revoked certificate in. step-ca 0.30.2's list carries it (measured on
  that binary: the CRL's identifier equals the subject key identifier of the signer's
  certificate, which every signer the product mints has), and the product does not rely on it:
  `fundament-ikev2-crl` (the converge, the timer and `fundament ca revoke`) refuses, before
  placing, a list that is no CRL, carries no authority key identifier, names another than the
  online signer's, is not signed by the signer's key or lapsed, each with its reason. The
  appliance's import refuses the same lists.
- Read in a scratch run of strongSwan 6.0.1 (Debian 13's packages, unpacked, one user and network
  namespace, throwaway keys, the rendered `swanctl.conf`): the file loads; a certificate of the
  VPN CA under the identity of its segment is admitted, the bare mail, a certificate of the site
  CA and a certificate under another segment's identity are not; a revoked certificate is refused
  once the list carries the authority key identifier, and one that is not revoked is admitted.
  The ESP child and the forward rules did not run there.
- Read in a second such run, the responder and a client each a daemon, per policy and what the
  responder held (`yes` the client got in):

  | `revocation` | no list | lapsed list | current list | list that names the client |
  |---|---|---|---|---|
  | `relaxed` | yes | yes | yes | no |
  | `ifuri` | yes | no | yes | no |
  | `strict` | no | not run | no | not run |
- Run in a third one (the packages above, the rendered files, a client in its own namespace): an
  ESP tunnel comes up, the client is handed an address of the pool other than the host's and the
  host's as its resolver, and it queries that address over UDP and TCP through the tunnel; another
  pool's address and the same address in clear get no answer. The nftables table loaded; no
  forwarded traffic went through it.
- Not verified: a Mac against it, a tunnel between two real hosts, forwarded traffic through the
  nftables table, strongSwan
  itself ignoring the lists the refusal names other than the one without an authority key
  identifier, and the strongSwan packages' names on the catalogue's Ubuntu releases (read on
  Debian 13: `strongswan-swanctl`, `charon-systemd`).

### The revocation list of a Linux responder

On a site with a `ca` service the responder runs only while it holds a current list: one the signer
signed, whose next update lies ahead. `fundament-ikev2-crl`, a program of the host kit, decides it in
three places:

| Where | What it does |
|---|---|
| `ExecCondition` of `strongswan.service` (a drop-in the role writes before it installs the package) | without a current list the unit stays inactive: at the install, a boot, an upgrade, a start by hand |
| `fundament-ikev2-crl.timer`, every 5 minutes | fetches the list, places and loads a new one, starts the enabled unit where a current list is held and stops it where none is |
| the role, while the host holds no list | leaves the unit disabled, so the first start is the converge's that finds a current list, never the timer's |
| the converge and `fundament ca revoke` | the same, at once |

A converge passes while no signer answers and says so: the responder is installed, admits nobody,
and public SSH is open ([the door](#the-ikev2-responder-of-a-linux-host)). A signer that answers
with a list the daemon would ignore fails the run, and so does a signer that does not answer
`fundament ca revoke`. The timer's unit stands `failed` while the signer does not answer;
`journalctl -t ikev2-crl` says why. The order of a site's first run is
[operate/first-install.md#a-gateway-on-a-linux-host](operate/first-install.md#a-gateway-on-a-linux-host).

- A signer that is away longer than the list lives ends the VPN: the responder stops, every tunnel
  ends and public SSH opens. The signer renews its list at two thirds of `crl_hours` (default 24), so
  that is between a third of it and all of it, and the alert `CrlStale` fires. Raise `crl_hours` where
  the signer may be down longer.
- To hold the responder down by hand, `systemctl disable --now strongswan`: the timer starts only an
  enabled unit. The next converge that holds a current list enables and starts it again.
- A running responder shuts the host's public SSH. Where that SSH is the way to the signer (a cloud
  start), the first certificate of the one who administers is signed and imported before the
  converge that starts it
  ([operate/first-install.md#a-site-that-starts-in-the-cloud](operate/first-install.md#a-site-that-starts-in-the-cloud)).
- The signer's name is resolved by whatever resolves names on the host.
- A site without a `ca` service has no list and no timer. Where its memberships are a directory
  server's, the first start waits until `public/realm-ca.pem` is committed: until the directory
  answers nobody gets a certificate, and on a cloud start the directory is converged through the
  public SSH that a running responder shuts. A drop-in (`ExecCondition`) keeps the unit down at the
  install, a boot, an upgrade and a start by hand. A responder a converge once let start is never
  held back again
  ([operate/first-install.md#a-directory-server-and-no-ca-service](operate/first-install.md#a-directory-server-and-no-ca-service)).
- Not verified: the drop-in, the timer and the start on a real host with strongSwan. The role ran
  under `ansible-playbook` in a user namespace with stand-ins for apt, systemd and swanctl; that
  systemd leaves a unit inactive, and answers its start with success, where `ExecCondition` fails
  was read on systemd 257.

## What a site provides

| What | Where | Type | For |
|---|---|---|---|
| `interfaces`: name, type, `mac` or `match`, `members`, `dhcp`, `mtu`, `coalesce`, `description` | `hosts/<host>.yml` | model | pins and netplan |
| `uplink: true` | interface | bool | where a host holds two leases, or none (a static uplink) |
| `static` | interface | cidr | an address without a segment; never with `dhcp` |
| `role` | interface | enum | a port lldp leaves out, however it is addressed |
| `mac` on a bond | interface | str | member 0's; refused without |
| `mac_from: <port>` on a bridge | interface | str | the bridge's MAC pinned to a port beneath it; the kernel's choice without |
| `shared_mac: true`, `why` on a NIC | interface | bool, str | one MAC on two hosts that share no segment, both rows flagged: the operator's acknowledgement |
| `network_managed: false` | host | bool | a spare that keeps its installer's network; the default of a cloud VM, which keeps the provider's, and a cloud VM that carries guests refuses `true` |
| `roaming_uplink: {wired, wireless, away}` | `hosts/<node>.yml` | model | a travelling node's egress uplink; `away` hands the home port to it |
| `roaming_uplink_firmware_packages` | host | list | the radio's firmware, where pve-firmware lacks it |
| `network_interfaces_bond_parameters` | class | map | when the switch wants another set |
| `network_interfaces_unmanage_bmc_nic` | hardware row or class | bool | a board's USB gadget NIC |
| Members of the entitlement `network-admin`'s group, `ent-network-admin` | directory or `persons.yml` | membership | who manages NetworkManager without a password; a group of the site's by mapping ([model/groups.md#entitlements](model/groups.md#entitlements)) |
| `mesh-peer` service: `provided_by`, `params.provider`, `routes` (segments), `exit_node` | `services.yml` | model | which hosts peer, what they forward for |
| `mesh` provider: `driver: netbird`, `management` | `site.yml` `providers` | str, url | the client the product installs and where it enrols; no driver, no role |
| `mesh` provider `dns: {domain}`; host or class `resolver` | `site.yml`; `hosts/`, `classes.yml` | map; name | the client brings a resolver; which DNS service a host uses |
| `site/provider/<mesh>/setup-key` | secret store | text, imported | the reusable setup key from the mesh's management |
| `mesh` provider `api` | `site.yml` `providers` | https url | a self-hosted management's API base where it is not the `management` URL's origin; never needed for the vendor's cloud, whose API is `https://api.netbird.io` without `management` or with one in the vendor's domain |
| `site/provider/<mesh>/token` | secret store | text, imported, not required | a service user's admin token the mesh plays read on the controller; no host's scope, no converge's gate |
| `mesh` provider `prefix`, `prefix6` | `site.yml` `providers` | prefix | the range the mesh's peers are numbered from, the account's; the source `{mesh: <provider>}` stands for it; the converge refuses where the account's differs |
| `mesh` provider `members` | `site.yml` `providers` | group name | the account's own group the policies and nameserver groups admit (the operator's devices); never made or written by the product |
| `mesh_peer_apt_url`, `mesh_peer_key_url` | class | url | the vendor's repository and key; the vendor's by default |
| `mesh_peer_key_sha256` | class | sha256 | the sha256 of the text at `mesh_peer_key_url`; the product pins the vendor's, a key at another URL that is not the vendor's byte for byte needs its own |
| `ptp_shared_role`, `ptp_shared_port` | class, host | enum, str | the shared segment |
| `dns-zone` service: `provided_by: {host}`, `segments`, `params.zone`, `source`, `account`, `interval`, `ttl`, `records` | `services.yml` | model | a zone a source fills, its server and its refresh |
| or a service type with `resolver: true` and its site role | `catalogue/service-types.yml`, `collections/` | model | a resolver of the site's own engine on a managed host: the contract of a `dns` service holds, the product installs no Unbound; zone forwards through `site_zone_forwards` |
| `ptp_ports` | host | map | port -> `{role, time_stamping?}` |
| `ptp_domain`, `ptp_priority1`, `ptp_priority2` | host | int | BMCA |
| `wireguard` interface: `listen_port`, `mtu`, `peers`, its attachments | `hosts/<host>.yml`, `attachments/` | model | a tunnel, a VM or a container alike (the attachment is its own) |
| `host/<host>/wireguard-<interface>` | store, gate `generate` | text | the interface's private key; its public half is committed under `public/host/<host>/` |
| class `wireguard-fallback` | host | class | the door |
| `wg_fallback_ssh_peer` | host | str | the deciding peer's public key; required where the class `wireguard-fallback` stands and the host is no IKEv2 responder (the role refuses a run that names neither a peer nor a unit) |
| `wg_fallback_ssh_backend` | host | enum | `ufw` or `iptables` |
| class `firewall`, `kind: appliance` | `hosts/<fw>.yml` | class | the appliance |
| `key` on every interface that gateways a segment | interface | `wan`, `lan`, `opt<N>` | a missing one fails the load |
| a `wireguard` or `ipsec` interface with a `key`, no MAC | `hosts/<fw>.yml` | interface | the gateway row of a VPN segment the appliance terminates; `enc0` on an `ipsec` one |
| a `public: true` name of the appliance | `hosts/<fw>.yml` `names` | model | what IKEv2 clients dial and the server certificate's names; its identity is the only one, or the one marked `vpn: true` |
| `public/site/ca/x509.pub` | site, committed | file | the authority the IKEv2 server's certificate stands under; `trust` imports it |
| `public/site/ca/vpn.pub` | site, committed | file | the authority IPsec takes persons from; `trust` imports it |
| `members` on a vpn segment gatewayed on an `ipsec` interface | `segments.yml` | group | who gets a certificate that opens its pool; without it the pool has no connection |
| an `ipsec` interface without a `key` on a managed Linux host that provides `ikev2`, the gateway row of each vpn segment it terminates | `hosts/<host>.yml`, `attachments/` | interface | the responder of [a Linux host](#the-ikev2-responder-of-a-linux-host); its firewall must leave forwarding to the role (class `cloud-hub`) |
| the `ikev2` service's `key_exchange` | `services.yml` params | `preferred`, `required` | whether the responder also offers the classical exchange; `required` needs a responder whose OS states `ike_ml_kem` |
| `opnsense_converge_cert_days`, `_cert_renew_days` | level | int | the server certificate's validity and renewal |
| `gateway6` | `segments.yml` | IPv6 | the router where the hex-octet rule does not give it: link-local (a router the segment does not number) or in `prefix6`; wins in every rendered IPv6 gateway |
| `login`, `reach` | host | model | how a play reaches it (`guests.reach_hop`, for the connection and the seed alike); the carrier is the seed's admin source and must hold an address on the default route's segment |
| `disposable: true` | host | bool | written without confirmation |
| `placement` | host | model | a router VM; enables `opnsense_bootstrap` |
| a `firewall-gui` service | `services.yml` | model | the GUI port; default 443 |
| `host/<fw>/api-key`, `api-secret` | store, generated | text | the API pair |
| `host/<fw>/root-password-hash` | store, gate stop; a router VM | hash | `openssl passwd -6` |
| `host/<fw>/root-password` | store, gate stop; a delivered box | text | the password itself, one line, the operator's; a converge writes it where root's hash on the box is not its own ([The root password](#the-root-password)) |
| `host/<fw>/config-snapshot` | store, written by the converge | blob | nothing to provide: [the configuration snapshot](#the-configuration-snapshot) |
| `host/<fw>/firmware-subscription` | store, gate stop, optional | text | one key, one installation; a delivered box's converge applies it ([The subscription key](#the-subscription-key)), a router VM's build reads it when the type is `business` |
| `opnsense_converge_areas` | host | list | an appliance with hand-made policy: `[host, reservation]` |
| `opnsense_converge_areas` naming `wireguard`, `opnsense_converge_tunnel_bounce` (with `-e`) | host, run | list | the appliance's tunnels are the model's; the instances that stand and may be rewritten |
| `opnsense_converge_delegate` | host | str | where the calls run; empty is on the box over loopback, else a converged host of the site (the load refuses any other name) |
| `opnsense_captive_portal_delegate` | host | str | the same for the upload |
| `opnsense_converge_validate_certs`, `opnsense_captive_portal_validate_certs` | host | bool | false for a self-signed GUI certificate |
| `opnsense_converge_seed_prefix` | host | str | keeps two sites on one appliance apart |
| `opnsense_converge_sequence_base` | host | int | where the derived rules sit among hand-made ones; default 1000 |
| `opnsense_bootstrap_dns_servers` | host | list | public resolvers for the seed |
| `opnsense_bootstrap_firmware_type`, `_mirror`, `_convert` | host | str, str, bool | the business flavour of a router VM's build; the mirror an https URL |
| `opnsense_bootstrap_url`, `opnsense_bootstrap_sha256` | host | url, str | another bootstrap script than the pinned one of the default release, with the digest the box checks before it runs it |
| `opnsense_converge_firmware_mirror` | host | url | a delivered box with a subscription: the vendor's business mirror (https), written with the key |
| `portal` on a guest segment: `zone`, `template`, `sso` (`origin`, `logout_return`, `groups?`), `zone_id?`, `landing?` | `segments.yml` | model | the portal; a template name has no `-`; `groups` only with the site's own IdP |
| an `idp` service with a public publication, or an `oidc-issuer` provider | `services.yml`, `site.yml` | model | the portal's issuer |
| flows | `policy.yml` | model | every rule on the appliance; `{multicast}`, `{fqdn}` targets and `{portal}` sources are the appliance's alone |
| an `ikev2` or `wireguard` service `provided_by` the appliance on its uplink, and a flow to it | `services.yml`, `policy.yml` | model | the WAN listeners, on the uplink's interface |
| a forward with `via: <fw>` | `services.yml` | model | a port forward; into a tunnel also a source NAT on it; on a service `provided_by` the box, its own port remap (another `port` than the endpoint's); `segment` as a list takes it on each segment's interface |
| a spoke's wireguard peer entry for the box, `allowed` | `hosts/<spoke>.yml` | model | what the spoke routes back, segments and one addresses (`{host, segment}`); a pass from any other prefix is masqueraded on the tunnel, and the spoke's own firewall admits the box's tunnel address for that flow |
| the box's wireguard peer entry for a spoke, `allowed` | `hosts/<box>.yml` | model | the segments behind the spoke (a hub's bridge): flows toward them cross the box and are masqueraded on the tunnel; nothing from them is derived toward the site. The appliance's peer for the spoke takes it too, where its areas name `wireguard` |
| a `public` segment the appliance holds an address on | `segments.yml`, `attachments/` | model | where `outbound` masquerades |
| `portal.zone_id` | `segments.yml` | int | the zone whose table a `{portal}` source names; default 0 |

By hand: link a portal template to its zone once in the GUI, and start the portal service off-hours; a
start disconnects every session.

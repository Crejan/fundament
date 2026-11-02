# fundament.network

A host's interfaces, neighbours, clocks and tunnels, and the firewall appliance over its API. Rows,
phases, predicates and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the derivations in
`fundament_model.netconfig` and `fundament_model.opnsense`. Options of each role:
`meta/argument_specs.yml`; bound and per-host options: `meta/fundament.yml`; traps: each role's README.

| Role | Profile, row | Page section |
|---|---|---|
| `interface_pinning` | `hypervisor`, predicate `network_managed`, `os`; included by `network_interfaces` | [Interfaces](#interfaces) |
| `network_interfaces` | `network-endpoint`, predicate `network_managed`, `os` | [Interfaces](#interfaces) |
| `workstation_network` | `network-endpoint`, `service` | [Interfaces](#interfaces) |
| `ptp` | `network-endpoint`, `service`, tag `ptp` | [ptp](#ptp) |
| `lldp` | `network-machine`, predicate `machine`, `observe` | [lldp](#lldp) |
| `wireguard_spoke` | `network-spoke`, `os` | [Tunnels](#tunnels) |
| `wg_fallback_ssh` | `network-fallback`, `harden` | [Tunnels](#tunnels) |
| `opnsense_config_repo` | `firewall-config-repo`, `service` | [The export receiver](#the-export-receiver) |
| `opnsense_bootstrap` | `firewall`, predicate `router_vm`; playbook only | [The appliance](#the-appliance) |
| `opnsense_converge` | `firewall`; playbook only | [The appliance](#the-appliance) |
| `opnsense_captive_portal` | `firewall`, predicate `captive_portal`; playbook only | [The appliance](#the-appliance) |

Classes: `workstation` carries `network-endpoint`; `managed` carries `network-machine` on debian and
ubuntu; `hypervisor` carries the pins alone, its `/etc/network/interfaces` is `fundament.virt.proxmox`'s
([virt.md](virt.md#proxmox)). `wireguard-spoke`, `wireguard-fallback` (implies the spoke) and
`firewall-config-repo` are classes a site gives a host.

## Interfaces

`fundament_model.netconfig.pins` gives each physical port a match (MAC, else driver and type, else
original name) and its coalescing. A bond, a bridge and a BMC's own NIC are never pinned. On a hypervisor
the class sets `interface_pinning_match_type`, `_remove_installer_links` and `_rebuild_initramfs`.

`netconfig.netplan` renders the `network` key: the uplink (`hostnet.uplink_of`: the flagged interface,
else the one lease) with DHCP on both families and `critical`; a bond with its pinned MAC and
`network_interfaces_bond_parameters`; every other port only when the model declares an address, `dhcp` or
`mtu`, then `optional`. An address comes from a static attachment or the interface's own `static`; both
on one port fails the binding. A host with no uplink is a refusal. A port with no stanza stays the
user's: `workstation_network` grants NetworkManager's actions to one group, and the uplink's profile is
root-owned.

## ptp

`ptp_shared_role` and `ptp_shared_port` place the host on the shared segment: a class sets `client`, the
serving host's own row `master`, so no role compares a host's name. `ptp_ports` adds ports beyond it.
No port, nothing installed. chrony keeps `CLOCK_REALTIME`; a client port needs a hardware clock.

## lldp

lldpd, LLDP only, with an exporter in the fast collector tier. `bind_lldp` leaves out the ports the model
gives a `role`. `lldp_collector_dir` must match the node exporter's runner: without that runner
`lldp.prom` is never written.

## Tunnels

`wireguard_spoke` writes the operator's wg-quick file verbatim from `host/<host>/wireguard-config` and
never makes a key; the peers in the model's `interfaces` are not read for it. `wg_fallback_ssh` opens
public SSH while one peer's handshake is absent, enforced on every tick against the firewall's own answer.

## The export receiver

`opnsense_config_repo` keeps a bare repository for the appliance's os-git-backup push, behind one key, one
source and one forced command. `bind_opnsense_config_repo` reads the public half of the site's one
firewall's `config-push-key` and its management address; two firewalls or none is a refusal.

## The appliance

The `firewall` class is not `managed`, so no converge runs its rows. They carry the phase and the
binding; the inventory projects the values; the playbooks run the roles, each with
`-e fundament_firewall=<host>`. An appliance's interpreter is pinned to `/usr/local/bin/python3`.

| Playbook | Action |
|---|---|
| `fundament.network.opnsense_build` | FreeBSD router VM to OPNsense, then the converge |
| `fundament.network.opnsense_converge` | Policy from the model; `--check` first |
| `fundament.network.opnsense_portal` | Upload the portal templates |

No CLI verb runs them yet. A router VM is created by `proxmox_vm`: an appliance with a `placement` counts
among its node's VMs. Interfaces of the seed: the keyed ethernet ports in order, entry N the guest's
vtnetN; append, never insert.

`opnsense_converge` guards the target, reads what stands, resolves reservations against hand-made
subnets, reports what the model did not derive, stops at a hand-made item holding a row's MAC, address or
name, and converges area by area. A non-disposable box needs
`-e opnsense_converge_target_confirmed=<host>`; a first run past hand-made items
`-e opnsense_converge_takeover=true`.

`fundament_model.opnsense` derives:

| Area | From |
|---|---|
| `rule`, `alias` | `flows_between_segments` in order, `sequence` following; several prefixes become an alias named by their digest |
| `host` | `site_names`, live names, A records |
| `subnet4` | the segments it gateways with `dhcp`: `dhcp_pool`, `dhcp_options` |
| `reservation` | the leasing attachments on those segments |
| `unbound_general`, `kea_general` | the served interface keys, wan left out |

`opnsense_converge_areas` names what the model owns. Without `subnet4` the subnets are hand-made: found by
prefix, and only their boot fields patched. Uuids derive from seeds (`<prefix><area>-<what the item is>`):
a changed seed writes a second item, and nothing is pruned. Rules are written from flows, so a site's
one-way properties are flows with `deny` in the right order class.

Not verified against an appliance: alias naming, the `first:last` port form, `icmptype` values and
`IPV6-ICMP`. No play of this collection has run.

## What a site provides

| What | Where | Type | For |
|---|---|---|---|
| `interfaces`: name, type, `mac` or `match`, `members`, `dhcp`, `mtu`, `coalesce`, `description` | `hosts/<host>.yml` | model | pins and netplan |
| `uplink: true` | interface | bool | where a host holds two leases |
| `static` | interface | cidr | an address without a segment; never with `dhcp` |
| `role` | interface | enum | a port lldp leaves out |
| `mac` on a bond | interface | str | member 0's; refused without |
| `network_managed: false` | host | bool | a spare that keeps its installer's network |
| `network_interfaces_bond_parameters` | class | map | when the switch wants another set |
| `network_interfaces_unmanage_bmc_nic` | hardware row or class | bool | a board's USB gadget NIC |
| `workstation_network_group` | class | str | default `netdev`; membership is the directory's |
| `ptp_shared_role`, `ptp_shared_port` | class, host | enum, str | the shared segment |
| `ptp_ports` | host | map | port -> `{role, time_stamping?}` |
| `ptp_domain`, `ptp_priority1`, `ptp_priority2` | host | int | BMCA |
| class `wireguard-spoke` | host | class | the spoke |
| `host/<host>/wireguard-config` | store, gate stop | blob | the verbatim wg-quick file |
| class `wireguard-fallback` | host | class | the door |
| `wg_fallback_ssh_peer` | host | str | the deciding peer's public key; required |
| `wg_fallback_ssh_backend` | host | enum | `ufw` or `iptables` |
| class `firewall-config-repo` | host | class | the receiver |
| `opnsense_config_repo_dataset`, `_home` | host | str, path | its dataset, in the backup chain, and mountpoint |
| `public/host/<fw>/config-push-key.pub` | site, committed | file | written by `fundament secret init host/<fw>/config-push-key` |
| class `firewall`, `kind: appliance` | `hosts/<fw>.yml` | class | the appliance |
| `key` on every interface that gateways a segment | interface | `wan`, `lan`, `opt<N>` | a missing one fails the load |
| `login`, `reach` | host | model | how a play reaches it; the carrier is the seed's admin source and must hold an address on the default route's segment |
| `disposable: true` | host | bool | written without confirmation |
| `placement` | host | model | a router VM; enables `opnsense_bootstrap` |
| a `firewall-gui` service | `services.yml` | model | the GUI port; default 443 |
| `host/<fw>/api-key`, `api-secret` | store, generated | text | the API pair |
| `host/<fw>/root-password-hash` | store, gate stop | hash | `openssl passwd -6` |
| `host/<fw>/firmware-subscription` | store, gate stop, optional | blob | one key, one installation; read when the type is `business` |
| `opnsense_converge_areas` | host | list | an appliance with hand-made policy: `[host, reservation]` |
| `opnsense_converge_delegate` | host | str | where the calls run; empty is on the box over loopback |
| `opnsense_captive_portal_delegate` | host | str | the same for the upload |
| `opnsense_converge_validate_certs`, `opnsense_captive_portal_validate_certs` | host | bool | false for a self-signed GUI certificate |
| `opnsense_converge_seed_prefix` | host | str | keeps two sites on one appliance apart |
| `opnsense_bootstrap_dns_servers` | host | list | public resolvers for the seed |
| `opnsense_bootstrap_firmware_type`, `_mirror`, `_convert` | host | str, str, bool | the business flavour |
| `portal` on a guest segment: `zone`, `template`, `sso`, `zone_id?`, `landing?` | `segments.yml` | model | the portal; a template name has no `-` |
| an `idp` service with a public publication | `services.yml` | model | the portal's issuer |
| flows | `policy.yml` | model | every rule on the appliance |

By hand: link a portal template to its zone once in the GUI, and start the portal service off-hours; a
start disconnects every session.

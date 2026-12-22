# cloud_hub_firewall

The cloud hub's own firewall, in raw `iptables`: internet-facing, no out-of-band console, WireGuard
hub rules. ufw owns the whole ruleset and would collide with the `FORWARD` scoping and the peer
replay, so the class `cloud-hub` leaves `ufw_base` off.

Inputs: bound from the model (`bind_cloud_hub_firewall`), see `meta/argument_specs.yml`.

The role owns chains of its own in the filter tables, `fundament-hub-in` and `fundament-hub-fwd`, in
both families, and states what the model says in them and nowhere else. Every converge renders them
from the inputs and commits them with `iptables-restore --noflush` (`ip6tables-restore`), in one
step: the chain emptied and refilled, exactly one jump to it in `INPUT` or `FORWARD`, and the policies
of the built-in chains. A flow, a source or a path the model drops or narrows leaves the host with
that converge; a render that holds no accept for ssh over the tunnel is refused before anything is
read or committed, and no moment exists in which the policy drops and that accept is missing.

Traps:

- systemd-resolved's LLMNR and mDNS responders are switched off by a drop-in (`resolved.conf.d`), because the
  LLMNR responder listens on udp and tcp 5355 on the wildcard and `cloud_hub_listener_check` fails the run on a
  listener the model does not name; the stub on loopback stays, and resolved is restarted only where it runs.
- IPv6 is dropped, not served: policy DROP for `INPUT` and `FORWARD` in `ip6tables`, with loopback, established
  and related, the ICMPv6 a host needs to keep its address and route and the DHCPv6 reply of the link admitted,
  nothing else (a rented VM has a global address, and every listener on `[::]` would answer on it). No flow of
  the model names an IPv6 source or destination for the hub; the rows of the other sections are IPv4 only. A
  kernel without IPv6 has no `ip6tables` table, and the run fails there.
- The rule files the boot restores are saved once, at the end, wherever they do not hold the live filter table
  (`fundament.core.iptables_persisted`; the `proxmox` role asks it of the nat table), whether or not a task
  changed: a save that never ran, or the other writer saving before these rules stood, still leaves the
  default drop in `rules.v4` and `rules.v6`.
- The default-drop `INPUT` policy is in the same commit as the chain that holds the accept for ssh over
  the tunnel; the role never sets it in a step of its own. On a host with no console, a policy without
  that accept is an outage with no way back.
- The first converge of this form retires the rules of the old form, which an earlier release added
  one by one and never deleted. After the new chains and the jump stand, every rule of the built-in
  `INPUT` and `FORWARD` goes except a keep list, one `-D` each with the spec `iptables-save` prints
  (a built-in chain is never flushed): the jump to the role's own chains; the fallback door's rule
  (`cloud_hub_firewall_door_comment`, its comment); a jump to a chain another writer owns (a ban
  chain, say); a rule on a container runtime's interface (`docker0`, `br-<12 hex>`). The policies
  are no rule. A dry run (`--check`) prints the plan, rule by rule: what is added to the chains, what
  leaves them, what is retired from the built-in chains; read it before the real run on a hub that
  has carried an earlier release. A rule another writer put into `INPUT` or `FORWARD` directly,
  without a jump and without being a runtime's, is retired too: it belongs in a chain of its own.
- On a host of class `hypervisor` the legacy tables (`iptables-legacy`, `ip6tables-legacy`) are selected before
  the first rule: Debian's default is nftables, and `pve-firewall.service` selects the legacy ones at every
  start, which would leave this role's rules in a second ruleset and save a file from the wrong one. A host
  that already holds rules under nftables keeps them there; a hub is built whole, not converted.
- `FORWARD` stays `ACCEPT` in IPv4: node traffic is scoped by an explicit DROP on the spoke subnet. Incus
  keeps its bridge rules in its own nftables table, and a DROP policy cuts container egress with
  nothing in its configuration to explain it.
- Rule order is the render's: the declared paths and the admins' paths stand ahead of the DROP of the
  spoke subnet, and the guests' egress DROP behind them.
- SSH is admitted on the tunnel interface only: the host's WireGuard interface on its tunnel segment. The
  public door belongs to the fallback role, whose tagged rule stays in `INPUT` and is the one rule of
  the built-in chain this role keeps by its comment; the role never flushes `INPUT` or `FORWARD`. Where
  the host has that role, it runs before this one, in the same phase.
- A published container port needs a `forward_allow` row: a packet DNAT'd by a proxy device is forwarded
  and never traverses `INPUT`.
- A host that is also the site's IKEv2 responder (`fundament.network.ikev2_responder`) has its IKE, NAT
  traversal and ESP admitted here from what the flows to its `ikev2` service state; the responder's own
  forward chain (a drop for what a pool's flows do not allow) is an nftables table of its role and needs
  `FORWARD` to stay `ACCEPT`, as this role leaves it.
- What the flows allow a pool of that responder to reach on the host itself (`pool_flows`: the controller's
  ssh, a scrape) is admitted in `INPUT` for a packet that came out of an IPsec tunnel only. A pool's
  decrypted traffic enters on the public interface with the pool's address, as does the same address
  forged from outside; only the policy match tells them apart, so each rule carries it and the flow's
  name as its comment. A flow the model dropped leaves the chain with the next converge. The ESP packet
  itself is admitted by the listeners, before it is decrypted.
- A hub that is also a Proxmox node admits its web interface and SPICE proxy on the tunnel interface
  only, to the sources of the model's `pve-management` flows (`cloud_hub_firewall_management`); the
  daemons are bound to the tunnel address by `fundament.virt.proxmox_listeners`, so a rule here is
  the second wall and not the only one.
- The default-drop takes the host's own services too. Who the flows let ask its resolver from the
  tunnel is admitted per interface and address (a pool's queries are among the pool flows, above). On
  an Incus host the guests are admitted to the bridge's DHCP and DNS: Incus accepts them in its own
  nftables table, which does not lift this chain's drop.
- On a hub that is a Proxmox node the guests' bridge has no DHCP or DNS of its own: the resolver the guests
  ask is a service of the host, admitted on the bridge from the flows (`cloud_hub_firewall_resolver`). Their
  NAT is the `proxmox` role's; this role drops a guest packet that leaves by any interface but the one the NAT
  takes it out by (`cloud_hub_firewall_guest_egress`), so a guest never reaches the tunnel, the spokes or the
  backbone, and the DNAT of a published port, which a packet from outside meets before `FORWARD`, never traverses
  `INPUT`.

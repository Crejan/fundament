# cloud_hub_firewall

The cloud hub's own firewall, in raw `iptables`: internet-facing, no out-of-band console, WireGuard
hub rules. ufw owns the whole ruleset and would collide with the `FORWARD` scoping and the peer
replay, so the class `cloud-hub` leaves `ufw_base` off.

Inputs: bound from the model (`bind_cloud_hub_firewall`), see `meta/argument_specs.yml`.

Traps:

- The default-drop `INPUT` policy is applied last. On a host with no console, applying it first is an
  outage with no way back.
- `FORWARD` stays `ACCEPT`: node traffic is scoped by an explicit DROP on the spoke subnet. Incus keeps
  its bridge rules in its own nftables table, and a DROP policy cuts container egress with nothing in
  its configuration to explain it.
- Rule order is task order; a `FORWARD` ACCEPT inserts, so an entry added later lands ahead of the DROP.
- SSH is admitted on the tunnel interface only. The public door belongs to the fallback role; this role
  never flushes `INPUT` and never matches a rule carrying that role's comment tag.
- A published container port needs a `forward_allow` row: a packet DNAT'd by a proxy device is forwarded
  and never traverses `INPUT`.
- A host that is also the site's IKEv2 responder (`fundament.network.ikev2_responder`) has its IKE, NAT
  traversal and ESP admitted here from what the flows to its `ikev2` service state; the responder's own
  forward chain (a drop for what a pool's flows do not allow) is an nftables table of its role and needs
  `FORWARD` to stay `ACCEPT`, as this role leaves it.

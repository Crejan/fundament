---
id: ikev2-responder-may-run-on-a-linux-host
title: A site's IKEv2 responder may run on a managed Linux host, with the appliance's identities, VPN CA and revocation
date: 2026-12-06
status: accepted
---

# A site's IKEv2 responder may run on a managed Linux host, with the appliance's identities, VPN CA and revocation

## Context

- The product renders a site's IKEv2 responder on the appliance alone: the service type `ikev2`
  ("the appliance's IKEv2 responder"), the role `network.opnsense_converge` with the areas `trust`
  and `ipsec` ([../network.md#the-appliance](../network.md#the-appliance)).
- The operator, 2026-12-06, on a site whose appliance comes with its on-site hardware, later: "In
  the first step [the site] starts with the cloud hosts and the Macs only. Put that first in your
  order: everything the cloud hosts and the Macs need to go live (identity at Google, the cloud
  hosts, rsync.net, the DCV licence, the VPN of the Macs to the cloud hosts, pledge on the Macs),
  and keep the on-site hardware behind it. Decide yourself what follows for the model and the
  order; no interim work."
- So the VPN gateway of such a site is a cloud VM for good, and a person's VPN profile on a Mac
  (procession's pledge writes them) must work against it as it
  does against the appliance.

## Decision

A service of type `ikev2` may be provided by a managed Linux host. The role
`fundament.network.ikev2_responder` (strongSwan, swanctl, the distribution's packages) renders
it from the model.

The same on both kinds of host:

- the model words: the vpn segments with `members`, their `ipsec` gateway row, a public name marked
  `vpn: true` where there are several, the `ikev2` service and the flows to and from the pools;
- the identity `<login>@<segment>.vpn.<base domain>` that selects the connection, and one connection
  per segment, so a certificate opens the pools of the segments it names and no other;
- the VPN CA as the only authority for a client, the online signer under it, the site CA's
  certificate as the server's (for the gateway's public name), the pool and the resolvers pushed;
- the signer's CRL at each converge and in the run of `fundament ca revoke`, which also ends the
  person's live tunnels.

What differs:

- the gateway row is on an `ipsec` interface that holds no key (the appliance's has `enc0`), and
  the host holds the row's address on a dummy link of that name, which the role makes;
- the host fetches the signer's CRL itself, and the model derives the flow that lets it;
- the forward and NAT rules of the pools render on the host as an nftables table of the role, from
  the flows whose source is a pool (`policy.flows_from_pools`), where the appliance renders them in
  its rule set. A segment no appliance gateways states no `egress`: what a pool reaches is its flows';
- the host's firewall must leave forwarding to that table: the class `cloud-hub`, whose raw iptables
  keep `FORWARD` open, is the case the product knows; behind ufw, whose forward policy drops, the
  load refuses the host.

## Consequences

- `vpn_appliances` lists both kinds with an `engine` (`opnsense`, `strongswan`); the offboarding and
  `fundament ca revoke` branch on it.
- A site that moves its gateway writes the changes in [../operate/repin.md](../operate/repin.md); the
  appliance then dials out as a spoke of the star.
- What the daemon does with the rendered files, and a Mac against it, is a check by hand
  ([../network.md#the-first-vpn-of-a-site](../network.md#the-first-vpn-of-a-site)).

## Corrections

- 2026-12-07: "What differs" said no address is configured on the host. A client is handed the
  gateway row's address as the host's resolver, so the host has to hold it; the role puts it on a
  dummy link named as the `ipsec` interface and leaves it out of the pool. The decision stands.

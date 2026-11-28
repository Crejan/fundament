---
id: travelling-node-takes-whatever-uplink-appears
title: A travelling node's egress uplink is whatever appears, taken by established tools
date: 2026-11-27
status: proposed
---

# A travelling node's egress uplink is whatever appears, taken by established tools

Applies [established-tools-over-own-code](established-tools-over-own-code.md) and
[role-reads-only-its-inputs](role-reads-only-its-inputs.md) to a node that leaves its site.

## Context

A Proxmox node taken to a venue with its guests needs an egress uplink there, and what the venue
offers is not known in advance: a cabled LAN, a phone's tether, a venue's or a phone's Wi-Fi. It is
used for egress only: nothing is published through it, and nothing reaches the home site by it.
The source this product was ported from switched the uplink by a model value and a converge per
trip, and carried some 1,500 lines of its own scripts for association events, lease checks, a
guard and a re-plug unit, because ifupdown2 hands DHCP no route metric, acts on hotplug at boot
only, and keeps a lease after its network is gone.

## Decision

A node's host file states `roaming_uplink: {wired, wireless, away}`. Beside the home side the model
renders, `fundament.network.roaming_uplink` lets systemd-networkd take any USB Ethernet port or
tether but the home ports and any radio, and iwd join a Wi-Fi network on site. No venue value and no
home ranges are in the model. The site's router VM on the node is the firewall between the guests
and the uplink; one nftables table keeps the node closed (nothing new comes in) and lets only the
masqueraded segment out, masqueraded by the node. The home port becomes the venue's egress by
`away`: one value, one converge each way, as the source did. A tether, Wi-Fi or another USB adapter
needs none. Preference is by route metric; the home default route's bridge ignores its routes
without carrier. No own code: rendered configuration files only.

Not chosen: requiring a second adapter at a venue (the site's one egress port is the home port);
telling home from a venue without a value (the home port has carrier at both); a model value naming
each venue's device (it must be known in advance, and the event code comes back); everything in
ifupdown2 (no hotplug, metric or carrier handling, Wi-Fi through supplicant hooks); NetworkManager
(it manages every device unless fenced, and Proxmox advises against it on a node).

## Consequences

- `/etc/network/interfaces` stays `fundament.virt.proxmox`'s; it gains one line on the home default
  route's bridge, and `away` renders that bridge port-less. networkd is kept off ifupdown2's routes,
  rules and next hops by its own switches.
- The site's flows and NAT rows do not change, so its `policy.lock` does not either. A forward to the
  home segment matches nothing away from home, and the fence drops anything new from the uplink.
- What the product cannot see stays a hand check and a runbook line: what a venue offers, a captive
  portal, 802.1X.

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

A node's host file states `roaming_uplink: {wired, wireless, never}` once. Beside the home side the
model renders, `fundament.network.roaming_uplink` lets systemd-networkd take any USB Ethernet port or
tether the interfaces table does not name and any radio, iwd join a Wi-Fi network on site, and one
nftables table fence the uplink: nothing new comes in, nothing leaves for the site's segments or the
named home ranges, and the node's masqueraded segments are masqueraded out of it. Preference is by
route metric; the home default route's bridge ignores its routes without carrier. No converge per
venue, no venue value in the model, the Wi-Fi passphrase on the node alone. No own code: rendered
configuration files only.

Not chosen: a model value and a converge per trip (the device must be known in advance, and the
event code comes back); everything in ifupdown2 (no hotplug, metric or carrier handling, Wi-Fi
through supplicant hooks); NetworkManager (it manages every device unless fenced, and Proxmox advises
against it on a node).

## Consequences

- `/etc/network/interfaces` stays `fundament.virt.proxmox`'s; it gains one line on the home default
  route's bridge. networkd is kept off ifupdown2's routes, rules and next hops by its own switches.
- The site's flows and NAT rows do not change, so its `policy.lock` does not either. A forward to the
  home segment matches nothing away from home, and the fence drops anything new from the uplink.
- What the product cannot see stays a hand check and a runbook line: what a venue offers, a captive
  portal, 802.1X, a relayed DHCP server handing out an address inside a site range (DHCP's deny list
  filters by the server, not by the address offered), the radio's firmware on the node's release.
- The home dongle plugged into a venue keeps the home route; a venue takes a second adapter, a tether
  or Wi-Fi.

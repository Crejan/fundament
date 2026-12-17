---
id: a-host-states-outbound-fenced-and-the-model-renders-its-outbound-set-from-the-flows-that-start-at-it
title: A host states outbound fenced and the model renders its outbound set from the flows that start at it
date: 2026-12-17
status: proposed
---

# A host states outbound fenced and the model renders its outbound set from the flows that start at it

## Context

The policy cannot state what a host may reach: the model renders inbound rules only.
`flows_to(site, host)` is the target's set and `flows_between_segments` the appliance's forward
set. The one outbound word is a segment's `egress: allow|deny` toward the internet, an
appliance's default for a whole segment. `ufw_base` writes `default allow outgoing`, the
node's firewall `policy_out: ACCEPT`, and a container's ufw `default allow outgoing`.

Two gaps lay in the loader. A flow to `internet` took no ports, and `at: [host]` toward the
internet was refused as rendering nowhere, so even at the appliance "tcp 22, 80, 443 out and
nothing else" could not be stated; and traffic that never crosses an appliance (the same
segment, the same node bridge, a segment the node itself masquerades) was fenced by nothing.

A site that needed a fenced guest (an agents guest running untrusted work) fenced it in the node's
firewall, outside the guest, first; it now carries the fence as its own nft table inside the guest,
with a hand list of resolvers that the model's dns flows already state. Home text:
[../model/policy.md#outbound](../model/policy.md#outbound). It extends
[node-firewall-is-proxmox-own](node-firewall-is-proxmox-own.md), whose guests keep their own
inbound firewall.

The mayor accepted the design on 2026-12-17 with its choices; this record is the draft of that
decision for the operator.

## Decision

- One vocabulary. No second table of outbound rows: a flow stays "the source may reach the
  target", and the same row renders at its source too. `from`, `to`, `action`, `order` and `at`
  are unchanged; an outbound row of the model is derived, never declared (A reaches B written
  twice would drift).
- A host file or a class states `outbound: fenced`; absent, the host's outbound is open, which
  is today, so no site changes at a repin. Fenced means: the host's outbound default is drop, and
  it may open what a rendered flow from it states. Sources resolve as for any flow (host, class,
  segment, group), so the implicit flows a fenced host needs come by themselves: dns, ntp, dhcp,
  syslog, directory, ca, oidc, approval. No hand list of resolvers.
- The segment's own default does not reach a fenced host: `egress-<segment>` is left out of its
  set, else the segment's `egress: allow` would open the whole internet again. A fenced host
  states its internet reach itself: `from {host|class}`, `to: internet`, `ports`.
- `ports` is allowed toward `internet`, both families, the site's prefixes excluded as today. It
  also narrows the appliance's rule, so it serves unfenced hosts. At the host the exclusion
  renders as a deny of the site's prefixes on the flow's ports placed before the internet allow
  (a plain allow to any address would admit site hosts the flows never named).
- `at` keeps its two places. `host` now also means "the outbound rule of a fenced source";
  `at: [router]` keeps a row off every host. A flow to a host name (`fqdn`) has no host-side
  form: the fenced source gets a load finding naming the flow, never a silent gap.
- Enforcement per host is chosen like `firewalls.firewall_role`, by `firewalls.egress_role`:
  - a guest of a Proxmox node (container or VM): the node's `proxmox_firewall` writes
    `/etc/pve/firewall/<vmid>.fw` (`[OPTIONS]` `enable: 1`, `policy_in: ACCEPT`,
    `policy_out: DROP`, `ndp: 1`, `dhcp: 1`; `OUT ACCEPT ...` rows) and the guest's NIC gets
    `firewall=1` (`lxc_container`, `proxmox_vm`). Outside the guest, so the guest's root cannot
    lift it: the only form that contains an untrusted workload, and the source site's own choice.
    Inbound stays as it is (ufw inside); the file carries no `IN` rows.
  - every other fenced host (a machine, a cloud VM, an Incus host or guest, a cloud hub, an
    appliance, a parked host): no role. The load says `host <name>: no role writes its outbound
    fence; the <N> rules the model renders for it are not enforced, and policy.lock leaves them
    out`. An appliance's own outbound already has `Rule.outbound`; unchanged.
- Relation to [node-firewall-is-proxmox-own](node-firewall-is-proxmox-own.md): the same mechanism
  and the same switch. A guest file is live only where the node's level is `datacenter` or
  `node`; below that the load says the fence is not enforced, in the wording of the existing off
  line, and the lock keeps the lines and adds `out <host> firewall off`. The `datacenter` stage
  brings bridge-nf-call and conntrack INVALID drops for every bridged guest, so the guest fence is
  not first: it comes after a node's datacenter stage ran a day. The preflight that refuses a guest
  `.fw` with `enable 1` or a NIC `firewall=1` the product did not write stays and judges by the
  product's first line, like the two node files.
- `policy.lock` gets `out <host> allow tcp/443 from <sources> to <dests> flow <name> explicit|implicit
  <kind>` and `out <host> policy drop`; the host and flow pages of the generated docs show the
  outbound set. No lock line, no doc change and no finding for a site that fences nothing. The
  Aerleon export stays as it is.

## Consequences

- A site that fences nothing keeps its lock byte for byte; a repin changes nothing for it.
- The model half states the set; the node's `proxmox_firewall` writes the guest file and the NIC
  flag follows in `lxc_container` and `proxmox_vm`. A host with no role is a finding.
- A fenced host may need flows it never had a reason to state: whatever it reaches must be a flow
  from it. The implicit flows cover the platform's own services.
- `ports` toward the internet narrows an unfenced appliance rule too, and splits its rule per port.
- The source site deletes its own fence role after the node writes the guest file and the site
  states `outbound: fenced` and one flow to `internet` on tcp 22, 80 and 443.

### Options not taken

- Appliance only (ports on `internet`, per-host flows from `{host}`): it is the fourth point
  above, kept. Alone it leaves node-local and same-segment traffic and any host behind no
  appliance (a node-masqueraded segment, a cloud hub's guests) unfenced.
- A separate `egress:` table in `policy.yml`: two rows per fact, drifts. Rejected.
- Status quo (a site role per site, nft inside the guest): no lock, no doc, no findings, a hand
  list of what the model knows, and the guest's root lifts it. After the build the source site
  deletes its role.
- A ufw form for machines (`ufw default deny outgoing`, `ufw allow out ...`): no site states a
  fenced machine, and a fence the host's own root lifts contains nothing. Such a host gets the
  load finding.

### Not verified

- pve-firewall's guest options and OUT row syntax are from Proxmox's documentation, not read on
  a node; whether the classic backend applies the guest file to an LXC veth as to a VM tap; the
  order of a deny of the site's prefixes against an internet allow inside one guest file; ufw's
  outbound before.rules on Debian 13 (ND, DHCP). All go into the build's hand check of the guest
  fence (one guest on a node at datacenter, about 30 minutes, once, at the release candidate).

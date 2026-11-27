<!-- network/guest.md -->
# guest

| | |
|---|---|
| Role | guest |
| Prefix | 192.0.2.64/26 |
| Gateway | 192.0.2.65 |

## Hosts

None.

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

None.
<!-- network/index.md -->
# Network

## Segments

```mermaid
flowchart LR
  segment_guest["guest<br/>guest<br/>192.0.2.64/26"]
  segment_office["office<br/>internal<br/>192.0.2.0/26<br/>2001:db8:3:10::/64"]
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class segment_guest,segment_office segment
```

Each segment's page lists the hosts on it, the flows that name it and the forwards entered on
it.

| Segment | Role | Prefix | IPv6 | Gateway |
|---|---|---|---|---|
| [guest](guest.md) | guest | 192.0.2.64/26 |  | 192.0.2.65 |
| [office](office.md) | internal | 192.0.2.0/26 | 2001:db8:3:10::/64 | 192.0.2.1 |
<!-- network/office.md -->
# office

| | |
|---|---|
| Role | internal |
| Prefix | 192.0.2.0/26, 2001:db8:3:10::/64 |
| Gateway | 192.0.2.1; IPv6 2001:db8:3:10::1 |
| In source groups | [admin-sources](../flows/index.md#group-admin-sources) |

## Hosts

| Host | Interface | IPv4 | IPv6 | Label |
|---|---|---|---|---|
| [docs](../hosts/docs.md) | lan0 | 192.0.2.10/26 | 2001:db8:3:10::10/64 | docs |
| [desk1](../hosts/desk1.md) | lan0 | 192.0.2.20/26 | 2001:db8:3:10::20/64 | desk1 |

## Flows

The flows that name the segment: itself, an address on it, or a source group it is in.

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | group [admin-sources](../flows/index.md#group-admin-sources) | segment office | allow | any | host [desk1](../hosts/desk1.md), [docs](../hosts/docs.md) |
| [share-shared-nfs](../flows/index.md#flow-share-shared-nfs) | segment office | service [nfsfiles](../services.md#service-nfsfiles) | allow | tcp/2049 | nowhere |

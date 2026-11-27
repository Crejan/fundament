<!-- flows/general.md -->
# Flows: general

Every flow of this category as the model renders it; a dotted edge with a cross is a block.
"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

```mermaid
flowchart LR
  group_admin_sources_3812d0["admin-sources<br/>source group"]
  segment_office["office<br/>192.0.2.0/26"]
  group_admin_sources_3812d0 -->|"admin-ssh: any"| segment_office
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef segment fill:#eef6ff,stroke:#3b82f6
  class group_admin_sources_3812d0 group
  class segment_office segment
```

| Flow | From | To | Action | Ports | At |
|---|---|---|---|---|---|
| <a id="flow-admin-ssh"></a>admin-ssh | group [admin-sources](index.md#group-admin-sources) | segment [office](../network/office.md) | allow | any | host [desk1](../hosts/desk1.md), [docs](../hosts/docs.md) |
<!-- flows/implicit.md -->
# Flows: implicit

Every flow the model derives, with its kind (site.yml `policy`), what it follows from, the
mode of its kind and its state: applied, covered by a declared flow, off (policy.yml
`implicit_off`), or not applied (its kind in check or manual). A declared allow that holds
an implicit one takes its place; a declared deny is matched before any implicit allow.

| Flow | Kind | From | To | Ports | Follows from | Mode | State |
|---|---|---|---|---|---|---|---|
| [share-shared-nfs](index.md#flow-share-shared-nfs) | share | segment [office](../network/office.md) | service [nfsfiles](../services.md#service-nfsfiles) | tcp/2049 | The clients of shared-nfs, scratch mount from docs. | auto | covered by [admin-ssh](general.md#flow-admin-ssh) |

## Held by declared rows

A declared allow that holds implicit flows takes their place by rule, a wide row too. Without
the row, the implicit flows alone would admit less (or more) at these places
(`holders.held_rows`, the site re-derived without the row).

| Row | Holds | Without it, less at | Without it, more at |
|---|---|---|---|
| [admin-ssh](general.md#flow-admin-ssh) | [share-shared-nfs](index.md#flow-share-shared-nfs) (share) | host [desk1](../hosts/desk1.md), host [docs](../hosts/docs.md) | - |
<!-- flows/index.md -->
# Flows

- [general](general.md): 1

## Every rendered flow

"At" is where its rules are enforced: the appliance whose converge writes them (router), the
hosts whose own firewall a role writes and leaves on (host), or nowhere.

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| [admin-ssh](general.md#flow-admin-ssh) | [general](general.md) | group [admin-sources](#group-admin-sources) | segment [office](../network/office.md) | allow | any | normal | host [desk1](../hosts/desk1.md), [docs](../hosts/docs.md) |

## Covered, rendered nowhere

| Flow | From | To | Ports | Derived |
|---|---|---|---|---|
| <a id="flow-share-shared-nfs"></a>share-shared-nfs | segment [office](../network/office.md) | service [nfsfiles](../services.md#service-nfsfiles) | tcp/2049 | share |

## Source groups

The names a flow's `from` gives a set of segments, hosts and other groups by (`policy.yml`
`groups`).

| Group | Segments |
|---|---|
| <a id="group-admin-sources"></a>admin-sources | [office](../network/office.md) |

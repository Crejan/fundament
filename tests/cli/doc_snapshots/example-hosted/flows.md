<!-- flows/general.md -->
# Flows: general

Every flow of this category as the model renders it; a dotted edge with a cross is a block.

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
| admin-ssh | group admin-sources | segment office | allow | any | router, host |
<!-- flows/index.md -->
# Flows

- [general](general.md): 1

## Every rendered flow

| Flow | Category | From | To | Action | Ports | Order | At |
|---|---|---|---|---|---|---|---|
| admin-ssh | general | group admin-sources | segment office | allow | any | normal | router, host |

<!-- storage.md -->
# Storage

```mermaid
flowchart LR
  group_class_workstation_00b537["workstation<br/>class"]
  host_docs["docs<br/>server"]
  segment_office["office<br/>192.0.2.0/26"]
  share_scratch["scratch<br/>nfs /data/scratch"]
  share_shared_nfs_b5d3c0["shared-nfs<br/>nfs /data/shared"]
  host_docs ---|"data/scratch"| share_scratch
  host_docs ---|"data/shared"| share_shared_nfs_b5d3c0
  share_scratch -->|"mounts /scratch"| group_class_workstation_00b537
  share_scratch -->|"admits"| segment_office
  share_shared_nfs_b5d3c0 -->|"mounts /srv/shared"| group_class_workstation_00b537
  share_shared_nfs_b5d3c0 -->|"admits"| segment_office
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef share fill:#f5f3ff,stroke:#7c3aed
  class group_class_workstation_00b537 group
  class host_docs host
  class segment_office segment
  class share_scratch,share_shared_nfs_b5d3c0 share
```

## Shares

| Share | Service | Export | Admits | Sec | Mounted at | By classes | Hosts |
|---|---|---|---|---|---|---|---|
| scratch | [nfsfiles](services.md#service-nfsfiles) | /data/scratch | segment [office](network/office.md) | sys | /scratch | workstation | [desk1](hosts/desk1.md) |
| shared-nfs | [nfsfiles](services.md#service-nfsfiles) | /data/shared | segment [office](network/office.md) | sys | /srv/shared | workstation | [desk1](hosts/desk1.md) |

## Pools

| Pool | Host | Key |
|---|---|---|
| data | [docs](hosts/docs.md) | none |

## Datasets

| Dataset |
|---|
| data/scratch |
| data/shared |

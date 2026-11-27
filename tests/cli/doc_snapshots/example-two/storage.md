<!-- storage.md -->
# Storage

```mermaid
flowchart LR
  group_class_family_desk_989b47["family-desk<br/>class"]
  host_store["store<br/>server"]
  segment_office["office<br/>198.51.100.64/26"]
  share_family["family<br/>smb /srv/family"]
  share_family_nfs_7fe3f9["family-nfs<br/>nfs /srv/family"]
  share_scratch["scratch<br/>nfs /srv/scratch"]
  host_store ---|"tank/family"| share_family
  host_store ---|"tank/family"| share_family_nfs_7fe3f9
  host_store ---|"tank/scratch"| share_scratch
  share_family -->|"admits"| segment_office
  share_family_nfs_7fe3f9 -->|"mounts /srv/family"| group_class_family_desk_989b47
  share_family_nfs_7fe3f9 -->|"admits"| segment_office
  share_scratch -->|"mounts /scratch"| group_class_family_desk_989b47
  share_scratch -->|"admits"| segment_office
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef share fill:#f5f3ff,stroke:#7c3aed
  class group_class_family_desk_989b47 group
  class host_store host
  class segment_office segment
  class share_family,share_family_nfs_7fe3f9,share_scratch share
```

## Shares

| Share | Service | Export | Admits | Sec | Mounted at | By classes | Hosts |
|---|---|---|---|---|---|---|---|
| family | [smbfiles](services.md#service-smbfiles) | /srv/family | segment [office](network/office.md) |  |  |  |  |
| family-nfs | [nfsfiles](services.md#service-nfsfiles) | /srv/family | segment [office](network/office.md) | sys | /srv/family | family-desk | [desk1](hosts/desk1.md) |
| scratch | [nfsfiles](services.md#service-nfsfiles) | /srv/scratch | segment [office](network/office.md) | sys | /scratch | family-desk | [desk1](hosts/desk1.md) |

## Pools

| Pool | Host | Layout | Key | Snapshots |
|---|---|---|---|---|
| tank | [hv1](hosts/hv1.md) | raidz2 | none | standard |
| tank-hv2 | [hv2](hosts/hv2.md) |  | none |  |

## Datasets

| Dataset | Backed up | Mounted into |
|---|---|---|
| tank-hv2/vms |  |  |
| tank/family | yes | [store](hosts/store.md):/srv/family |
| tank/scratch |  | [store](hosts/store.md):/srv/scratch |

## Backups

| Entry | Host | Saves | Target | Schedule |
|---|---|---|---|---|
| family | [hv1](hosts/hv1.md) | ZFS datasets tank/family | restic repository far | daily |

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
| family | smbfiles | /srv/family | segment office |  |  |  |  |
| family-nfs | nfsfiles | /srv/family | segment office | sys | /srv/family | family-desk | desk1 |
| scratch | nfsfiles | /srv/scratch | segment office | sys | /scratch | family-desk | desk1 |

## Pools

| Pool | Host | Layout | Key | Snapshots |
|---|---|---|---|---|
| tank | hv1 | raidz2 | none | standard |
| tank-hv2 | hv2 |  | none |  |

## Datasets

| Dataset | Backed up | Mounted into |
|---|---|---|
| tank-hv2/vms |  |  |
| tank/family | yes | store:/srv/family |
| tank/scratch |  | store:/srv/scratch |

## Backups

| Entry | Host | Source | Target | Schedule |
|---|---|---|---|---|
| family | hv1 | zfs ('tank/family',) | restic far | daily |

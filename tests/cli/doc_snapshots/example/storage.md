<!-- storage.md -->
# Storage

```mermaid
flowchart LR
  group_class_hypervisor_302bdd["hypervisor<br/>class"]
  group_class_workstation_00b537["workstation<br/>class"]
  group_staff["staff<br/>source group"]
  host_store["store<br/>server"]
  segment_office["office<br/>192.0.2.64/26"]
  share_homes["homes<br/>nfs /srv/homes"]
  share_scratch["scratch<br/>nfs /srv/scratch"]
  share_user_scratch_8cd99b["user-scratch<br/>nfs /srv/user-scratch"]
  host_store ---|"tank/homes"| share_homes
  host_store --- share_scratch
  host_store ---|"nas/scratch"| share_user_scratch_8cd99b
  share_homes -->|"mounts /home"| group_class_workstation_00b537
  share_homes -->|"admits"| group_staff
  share_scratch -->|"mounts /scratch"| group_class_hypervisor_302bdd
  share_scratch -->|"admits"| segment_office
  share_user_scratch_8cd99b -->|"mounts /scratch"| group_class_workstation_00b537
  share_user_scratch_8cd99b -->|"admits"| group_staff
  classDef group fill:#fefce8,stroke:#ca8a04
  classDef host fill:#f5f5f4,stroke:#57534e
  classDef segment fill:#eef6ff,stroke:#3b82f6
  classDef share fill:#f5f3ff,stroke:#7c3aed
  class group_class_hypervisor_302bdd,group_class_workstation_00b537,group_staff group
  class host_store host
  class segment_office segment
  class share_homes,share_scratch,share_user_scratch_8cd99b share
```

## Shares

| Share | Service | Export | Admits | Sec | Mounted at | By classes | Hosts |
|---|---|---|---|---|---|---|---|
| homes | [files](services.md#service-files) | /srv/homes | group [staff](flows/index.md#group-staff) | krb5p | /home | workstation | [desk1](hosts/desk1.md), [old1](hosts/old1.md) |
| scratch | [files](services.md#service-files) | /srv/scratch | segment [office](network/office.md) | sys | /scratch | hypervisor | [hv1](hosts/hv1.md) |
| user-scratch | [files](services.md#service-files) | /srv/user-scratch | group [staff](flows/index.md#group-staff) | krb5p | /scratch | workstation | [desk1](hosts/desk1.md), [old1](hosts/old1.md) |

## Pools

| Pool | Host | Layout | Key | Snapshots |
|---|---|---|---|---|
| nas | [hv1](hosts/hv1.md) |  | none |  |
| tank | [hv1](hosts/hv1.md) | mirror | file | standard |
| vault | [hv1](hosts/hv1.md) |  | prompt |  |

## Datasets

| Dataset | Quota | Backed up | Snapshots | Mounted into |
|---|---|---|---|---|
| nas/scratch |  |  |  | [store](hosts/store.md):/srv/user-scratch |
| tank/certs |  |  |  | [acme1](hosts/acme1.md):/srv/certificates |
| tank/guests |  |  |  |  |
| tank/homes | 200G | yes | frequent | [store](hosts/store.md):/srv/homes |
| tank/received |  |  |  |  |
| vault/vms |  |  |  |  |

## Backups

| Entry | Host | Saves | Target | Schedule |
|---|---|---|---|---|
| homes | [hv1](hosts/hv1.md) | ZFS datasets tank/homes | restic repository offsite | daily |
| replica | [hv1](hosts/hv1.md) | ZFS datasets tank | pool class rotation | hourly |
| wiki-state | [jump](hosts/jump.md) | service [wiki](services.md#service-wiki) | restic repository offsite | daily |

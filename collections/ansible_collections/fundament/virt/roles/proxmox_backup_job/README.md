# proxmox_backup_job

The hypervisor's own guest backup from `virt.yml guest_backups`: on the node that holds the
datacenter's jobs (a cluster's master, else the node), the NFS storage a job dumps to as a
Proxmox storage (`pvesm add nfs` / `pvesm set`, mounted by the tool under `/mnt/pve/<id>`)
and the vzdump job (`pvesh create|set /cluster/backup`). Each is planned by a filter against
one read of the live state (`pve_storage_plan`, `vzdump_job_plan`): a second run plans
nothing; a key the model dropped is deleted by name.

Inputs: `proxmox_backup_job_jobs`, `proxmox_backup_job_storages` (bound by
`bind_proxmox_backup_job`), `proxmox_backup_job_nfs_options`.

Traps: the share admits the nodes as clients (its `clients`), or the mount fails on the
tool's side; a `dir` storage of `virt.yml` is added by the storage phase and only named here.
The retention is the job's `prune-backups` and the storage's alike. The job's selection is
by vmid: a guest renumbered in the model is a different guest to the job.
The storage's server is an address: the tool counts a storage as mounted only when the mount
table's source is `<server>:<export>`, which an NFSv4 mount records by address, so a named
server stays inactive while mounted. Server and export are fixed keys of the tool: a storage
that differs in one is refused; move the jobs off it, remove it and run again.

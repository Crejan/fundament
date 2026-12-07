# fundament.storage

Pools, shares and backups. Every role reads its inputs only; the bindings
(`fundament_model.bindings`, `backup_plan`) derive them from `storage.yml` and
`backups.yml`. The rows are the profile `storage`, on every managed host, gated on
what the model says the host holds.

| Role | Phase | What |
|---|---|---|
| `zfs_pool` | storage | The pool key, the load-key drop-in; creates a pool only from the playbook |
| `nfs_server` | storage | NFSv4-only server, exports, the GSS stack, the snapshot primer |
| `nfs_client` | storage | Share mounts as systemd automounts |
| `nfs_tls` | storage | RPC-with-TLS: tlshd on the host's certificate (`fundament.linux.host_tls`) |
| `backup` | storage | The `fundament-backup` and `preserve` jobs, restic or preserve, sanoid, the collectors, reprovision |
| `nfs_scratch` | service | A NAS scratch dataset: per-person directories, dedup, quotas, usage |
| `pack` | none | Datasets and one archive from one host onto another's encrypted pool; the playbook's |

| Playbook | Variables | What |
|---|---|---|
| `setup_zfs_pool.yml` | `host`, `pool` | Create one declared pool, under the guards of `zfs_pool` |
| `empty_scratch.yml` | `person` | Empty one person's scratch directory, keeping it |
| `make_homes.yml` | | Make the missing homes, mount and give them, between converges |
| `pack_part.yml` | by `fundament part pack --site SITE/<part>` | Send a part of a site what it travels with |

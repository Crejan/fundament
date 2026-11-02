# zfs_pool

Places a file-keyed pool's key (`secret_file`, mode 0400) before any abort, so a recovery
run deploys it and creates nothing; a deployed key that differs fails, never overwritten.
On a converge it only stops at a boot pool that is missing or importable. It creates
through `playbooks/setup_zfs_pool.yml` alone, which sets `zfs_pool_create`.

Inputs: `zfs_pool_pools` (bound), `zfs_pool_create`, `zfs_pool_key_dir`,
`zfs_pool_default_properties`.

Traps: a prompt pool is never handled here. `zpool list` sees imported pools only, the scan
sees importable ones, `lsblk` a label too damaged to name. A rotation pool loads its key in
the backup run, never at boot. A store that cannot answer fails the task; there is no
ciphertext check because the store returns plaintext or fails.

# nfs_scratch

A NAS scratch dataset: per-person directories on the NFS server, quotas and dedup on the
pool's host. On the server: `<export>/<login>` for every person, owner the person, mode 0700;
an offboarded person's directory is removed. On the pool's host: `/etc/fundament/scratch.json`
and the kit's `fundament-scratch-quota`, which sets `dedup`, the pool's `dedup_table_quota` and
a `userquota@<uid>` per directory owner, and clears a quota whose directory is gone; the
collector `slow/scratch` publishes `fundament_scratch_used_bytes` and `_quota_bytes`.

Inputs, all bound: `nfs_scratch_datasets`, `_exports`, `_kit_prefix`, `_textfile_dir`.

Traps: the quota follows the on-disk owner, never a login, so a pool host outside the directory
and an id-shifted server both work. The server looks each login up by name: SSSD does not
enumerate, so the whole database lists no directory account. An unmounted dataset would read as
no directories and clear every quota: refused. Dedup before OpenZFS 2.3 is the unbounded legacy
table: refused, naming the version. No sweep by age: a half-deleted cache breaks the tool.

# homes

On the pool's host, a ZFS dataset per home under its parent, created with its refquota; on the file
server, a home root still owns is filled from `/etc/skel` and given to its account, mode 0700.

Inputs: bound `homes_datasets` and `homes_exports` (`bind_homes`). The containers' mounts are
`virt.lxc_container`'s. `playbooks/make_homes.yml` runs all three steps between converges.

Traps: a refquota only grows; a live one above the model's, and none at all, stay and are named. A
received home is never made or written. A directory on the export's own filesystem is a missing
mount and is left. An account the server cannot resolve yet, and one its root cannot give (an
unprivileged container without a shifted mount), are named.

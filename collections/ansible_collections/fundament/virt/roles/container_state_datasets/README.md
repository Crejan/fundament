# container_state_datasets

The node's ZFS datasets, parents first, with the product's defaults, `mountpoint` and quota from the
model, and the Proxmox storages its guests name (`pvesm add`).

Inputs: bound (`bind_container_state_datasets`).

Traps: a received dataset is never created (a full receive over an existing encrypted dataset is
refused); a guest binding one refuses to be built until it arrived. The pool itself is the storage
phase's `zfs_pool`, and a passphrase pool must be unlocked before this runs. A storage is added only
where `pvesh get /storage` does not name it; a failed `zfs list` or storage list fails the run.
A node with no dataset in the model (a rented VM, whose storage is a `dir` one) asks ZFS nothing. A `dir`
storage is defined with the template content beside `rootdir,images`, so `lxc_container` can cache templates
on it (`pveam` accepts only a storage that holds them).

# proxmox_cluster

Membership of a Proxmox cluster as `virt.yml clusters` states it: the master creates it, every
other member joins the master over ssh (`pvecm add --use_ssh`), the master removes the quorum
device before a member joins and sets it up (`pvecm qdevice setup`) once every member is in.
Root's identity toward the cluster is the member's `cluster-key` slot (an rsa key, as pvecm
makes that file, so an existing member's imports), installed as `/root/.ssh/id_rsa`: the file
pvecm's join and quorum setup read; admin_keys authorizes every member's on each member and on
the device.

Inputs: `meta/argument_specs.yml`, all bound by `bind_proxmox_cluster` but the packages and
the join's retries.

Traps: a node in another cluster, a member whose name resolves elsewhere than its link
address, a join with guests on the node and HA resources under a cluster without `ha` are
refused by name. A node without a `corosync.conf` is in no cluster; with one, a failed `pvecm status` or
`pvecm nodes` fails the run, so no node is created, joined or stripped of its quorum device on a read
that did not answer. A joiner takes the cluster's storage.cfg: the storage phase re-adds the
node's storages onto it. Leaving a cluster is a hand's work (`pvecm delnode`, a reinstall).
The role never deletes a node and never changes the link of a running cluster.

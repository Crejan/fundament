# qnetd

corosync-qnetd on the host a cluster names as `quorum_device`: the package and the service.
The master enrols the device from its side (`fundament.virt.proxmox_cluster`), reaching it as
root with the cluster identity admin_keys authorizes here; the certificates are exchanged by
the tool. The row runs on any managed host that provides a `qnetd` service.

Inputs: `qnetd_packages`. Traps: the device votes from outside the cluster, so it is no
member; it needs sshd. The members' flow to its `qnetd` endpoint is derived (kind `cluster`),
so its own firewall admits them; a policy.yml row that says the same is a twin finding.

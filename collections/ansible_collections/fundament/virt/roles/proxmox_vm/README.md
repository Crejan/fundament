# proxmox_vm

The node's VMs: the image fetched when absent, a NoCloud seed (`cloudinit_seed`) or Proxmox's
cloud-init drive by the image's `cloud_init`, `qm create`, an imported disk grown once, USB at create,
passthrough devices reconciled against `qm config`, start; an unattended ISO install (`kind: iso` with an
`os`) waited for and booted. A rebuild is `qm destroy` plus a converge.

Inputs: bound (`bind_proxmox_vm`); the size and storage defaults of a VM that names none.

Traps: `ide0` and `ide2` are q35's only IDE slots. Positional NIC names are the contract: never reorder
`interfaces`. `citype nocloud` because Proxmox picks the datasource from ostype. Existing VMs are not
reconciled beyond `hostpci` and the `firewall=1` flag of their NICs (set on every NIC of a fenced
guest, the node's guest file in `proxmox_firewall` does the rest; taken off only beside a guest file of the product's that the model no longer fences, else left as the node holds it, and not set while a guest file stands that the product did not write). A rebuilt VM has new host keys; forgetting them on the controller is the
operator's (a role does not delegate).
A VM is absent where `qm list` does not name its vmid; a failed list or status read fails the run.
A VM to be created stops the run, before its image is fetched, where the node has no `/dev/kvm`: `qm create` would succeed and `qm start` fail, leaving a VM every later run skips the create of. A VM that exists is not asked.

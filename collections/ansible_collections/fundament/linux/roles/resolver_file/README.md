# resolver_file

The host's `/etc/resolv.conf` from the model's resolvers and search list, included by every role
that writes it (`include_role` with its inputs as `vars`; no profile row): the node role
`fundament.virt.proxmox` in phase os, and `fundament.network.mesh_peer` again after it switched
the mesh client's DNS management off, because `netbird down` puts back the file the client saved
when it took the resolver over. One template, so the two writes agree and a second run changes
nothing.

Inputs: `resolver_file_servers` (required), `resolver_file_search`.

Traps: the caller decides the owner (`resolver_owner`): where the host's resolver is the mesh,
nobody includes this role. A file another tool links (systemd-resolved's stub) is replaced by a
plain file.

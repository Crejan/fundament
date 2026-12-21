# resolver_file

The host's `/etc/resolv.conf` from the model's resolvers and search list, included by every role
that writes it (`include_role` with its inputs as `vars`; no profile row): the node role
`fundament.virt.proxmox` in phase os, and `fundament.network.mesh_peer` again after it switched
the mesh client's DNS management off, because `netbird down` puts back the file the client saved
when it took the resolver over. One template, so the two writes agree and a second run changes
nothing.

Inputs: `resolver_file_servers` (required), `resolver_file_search`.

Where systemd-resolved is installed (a provider's Debian image has it, with nss-resolve first in
`hosts:`) it is stopped and masked: it would keep one server of the file until that fails, and a
failure of the site's own Unbound (a public name it cannot recurse answers SERVFAIL) leaves it on a
public server that answers the site's private names with NXDOMAIN, for `getent` and every program
while `dig @127.0.0.1` still answers. Without it glibc asks the file's servers in order at every
lookup. A host that routes by domain through resolved (`split_dns`) never includes this role.

Traps: the caller decides the owner (`resolver_owner`): where the host's resolver is the mesh,
nobody includes this role. A file another tool links (systemd-resolved's stub) is replaced by a
plain file. A host that leaves the product's ownership keeps resolved masked.

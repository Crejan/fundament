# wireguard

Every WireGuard interface of a host, rendered from the model: the interface's attachments are its
addresses, its `listen_port` and `peers` the rest. The private key is the slot
`host/<host>/wireguard-<interface>` (`fundament secret init` makes it), a peer is listed by the
public half in the site's `public/host/<peer>/wireguard-<interface>.pub`. Selected by the host
having a wireguard interface, no class.

A peer dialled by name is given its name again by `fundament-wg-reresolve.timer` while its handshake
is older than three minutes, so a peer made anew at another address is found.

Inputs: bound `wireguard_tunnels`, `wireguard_keys`, `wireguard_kit_prefix`.

Traps: a host that dials holds a host route, a listener its segment's prefix; a peer's AllowedIPs
are its own tunnel address and what the model routes to it, nothing else. An interface the model no
longer states keeps its file and its unit; nothing is pruned. A name is found again only with a
`keepalive` on the peer and a resolver that needs no tunnel. A changed file restarts its tunnel,
which drops peers added at run time (`node_anchor` replays them after the tunnel). An outbound dial
needs no inbound rule, so this can be the first role on a public address. In a container the kernel
module is the node's: `lxc_container` loads `wireguard` for a guest with a wireguard interface;
`net_admin` in the container's own namespace is all wg-quick needs.

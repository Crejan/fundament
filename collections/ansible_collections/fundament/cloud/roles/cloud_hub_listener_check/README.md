# cloud_hub_listener_check

The last word on a cloud hub's public side: reads the listening TCP and UDP sockets and fails the
run naming each one that is not on loopback, not on a private address of the host, and not on a port
of the public set (`ss -H -tulnp`, read by the kit's `fundament-listener-check`). The public set is
the model's: the WireGuard ports, the IKEv2 responder's endpoints, a port a flow from the internet
names, ssh. It changes nothing, and reads in check mode too.

Inputs: bound by `bind_cloud_hub_listener_check`; `cloud_hub_listener_check_always` (the DHCP clients'
ports) is a mechanism default.

Traps: a wildcard bind on a port outside the set fails even where the hub's firewall drops it: the
check reads the sockets, not the rules. A socket on an address the model does not hold (an address
a cloud added by hand) fails as public. Run in phase `harden`, after every role that starts a
daemon. A dry run of a fresh host has no kit and no daemons yet and says so; it passes nothing.

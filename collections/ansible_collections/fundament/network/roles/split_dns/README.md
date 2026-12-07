# split_dns

On a cloud VM that reaches a Linux resolver of the site (`unbound_resolver`): the site's private names
go to that resolver alone; every other name is asked of it and of the resolvers of the host's network,
and the first successful answer counts. One drop-in of systemd-resolved with route-only domains; the
resolver's own host asks itself over loopback. The guests of an Incus host follow it, since the
bridge's dnsmasq asks the host's resolver.

Inputs, bound by `bind_split_dns`: `split_dns_servers`, `_domains`; the drop-in path.

Traps: the host must resolve through systemd-resolved's stub, or the role stops. While the resolver is
down the private names fail and public names still resolve; while it is unreachable, a name that does not
exist also waits for the timeout. Not on the image builder of an estate, whose disk the booked nodes
boot. A host that leaves the profile keeps the drop-in.

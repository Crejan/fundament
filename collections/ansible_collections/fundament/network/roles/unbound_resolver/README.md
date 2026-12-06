# unbound_resolver

On a managed Linux host that provides the site's `dns` service: installs Unbound and writes one
drop-in. It binds the host's addresses on the segments the service has an endpoint on, answers
only those segments and the pools of the host's IKEv2 responder (every other source is refused),
answers the site's live names as the appliance's resolver does and recurses for everything else.
The zones' forwards come from `unbound_stub_zones`, which runs after it.

Inputs, bound by `bind_unbound_resolver`: `unbound_resolver_listen`, `_allow`, `_names`; the
drop-in path.

Traps: no forwarders, as on the appliance; validation is Debian's default, the appliance's is off.
A listening address is bound at start (`ip-freebind`: before its interface is up), so a changed
address restarts Unbound. The host asks the service's `upstreams`, never itself. Not on an Incus
host's managed bridge address: Incus' own dnsmasq serves DNS there.

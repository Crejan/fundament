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
address restarts Unbound. The service's `upstreams` are never the host itself; a cloud VM's own
programs reach this Unbound through `split_dns` (a Proxmox node's resolver file, a cloud hub's too, lists it first instead). An Incus host's managed bridge address is never
bound, whatever the model says: Incus' own dnsmasq serves DNS there and asks the host for its guests.

AppArmor: Debian's profile of Unbound names no ABI, so it is compiled for the old one, which has no
unix-socket rules; on a kernel that mediates unix sockets (the Proxmox kernel) Unbound then cannot create
its control socket or any other, and does not start. The role diverts the packaged profile
(`dpkg-divert --local`, to `usr.sbin.unbound.dpkg-dist`, a name AppArmor skips) and writes the profile at
its path from the packaged text with `abi <abi/4.0>,` on top, at every converge, validated by
`apparmor_parser -Q` before it lands, then reloads it before Unbound first starts.
The package would start Unbound at its install, under the packaged profile the kernel refuses: five
failures within seconds put the unit under systemd's start limit (10 s), which refuses the role's own
restart a few seconds later ("control process exited with error code"). So on a host without Unbound the
role places `/usr/sbin/policy-rc.d` for the length of the install (it forbids the start of `unbound`
only; invoke-rc.d asks for the service, deb-systemd-invoke for the unit) and removes it after, and the
first start is the role's, under the profile it loaded. A host's own `policy-rc.d` is left as it is. A diverted file is no
conffile prompt: unattended-upgrade holds a package back at one unless `DPkg::Options` carries
`--force-confold` or `--force-confnew`, which the product does not set, and a new packaged profile is
taken over at the next converge. No rule of the role's own goes into `local/usr.sbin.unbound`: with the ABI line
the unix rules of `abstractions/base` cover the control socket, the notify socket and logging, and
`unbound-control status` answers; `network,` in the local file did not help, the missing ABI being the
cause. A packaged profile that names its own ABI is kept as it is.
A host without `apparmor_parser` (Debian's `unbound` only suggests `apparmor`: a container from a standard
template, a minimal install) keeps the packaged profile and its path as they are, says so in one line, and
gets the profile at the converge after it gains AppArmor.


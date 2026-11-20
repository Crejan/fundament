# unbound_stub_zones

On a Linux host that provides the site's `dns` service, forwards every `dns-zone` to its
server: a `stub-zone` per zone with its server's addresses, `domain-insecure` (the zone is
unsigned), `local-zone ... transparent` and, where the answers may be private addresses,
`private-domain`. Recursion for everything else is unchanged. The appliance takes the same
forwards through `opnsense_converge`'s `unbound_forward` area.

Inputs, bound by `bind_unbound_stub_zones`: `unbound_stub_zones_zones`; the drop-in path.

Traps: Unbound itself is the site's resolver role's; without it the validation fails. The
drop-in is checked standalone with `unbound-checkconf` before it replaces the old one. A
`local-zone` of a parent domain with type `static` would answer NXDOMAIN for the zone; the
transparent local zone of the zone itself is what lets the stub be asked.

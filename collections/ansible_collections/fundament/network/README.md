# fundament.network

A host's interfaces, neighbours, clocks and tunnels, and the firewall appliance over its API.
Options of each role: `ansible-doc -t role`; the traps are in each role's README.

| Role | What it does | Runs from |
|---|---|---|
| `network_interfaces`, `interface_pinning` | pins and the netplan from the model | class `workstation`; pins alone on class `hypervisor` |
| `workstation_network`, `ptp` | polkit self-service, PTP | class `workstation` |
| `lldp` | lldpd and its neighbour metrics | every managed machine |
| `wireguard` | every wireguard interface of the host, from the model and the key slots | a wireguard interface on a managed host |
| `wg_fallback_ssh` | the door when a tunnel is lost or the host's responder does not run | class `wireguard-fallback`; every IKEv2 responder host |
| `mesh_peer` | the client of the site's mesh provider, enrolled once, forwarding where it routes | a `mesh-peer` service whose provider names `driver: netbird` |
| `dns_zone` | NSD serving the host's `dns-zone` services, filled by their sync jobs | a `dns-zone` service on the host |
| `unbound_resolver` | Unbound as the site's resolver: listens and answers on the segments the model offers it on, the site's names, recursion | a converged host providing a `dns` service, no appliance |
| `unbound_stub_zones` | a stub zone per `dns-zone` in the site's Unbound | a converged host providing a `dns` service on a site with zones |
| `split_dns` | systemd-resolved sends the site's private names to the site's Linux resolver | a cloud VM that provides such a resolver or is handed one |
| `opnsense_bootstrap`, `opnsense_converge`, `opnsense_captive_portal` | the appliance | the playbooks below, never a converge |
| `netbird_inventory` | the mesh account's objects against the model's, a report | `mesh_inventory.yml`, never a converge |
| `netbird_converge` | the mesh account's marked objects from the model, the plan printed | `mesh_converge.yml`, never a converge |

| Playbook | Action | Variable |
|---|---|---|
| `opnsense_build.yml` | FreeBSD router VM to OPNsense, then the converge | `fundament_firewall` |
| `opnsense_converge.yml` | policy from the model, `--check` first | `fundament_firewall` |
| `opnsense_portal.yml` | upload the portal templates | `fundament_firewall` |
| `vpn_groups.yml` | One person's groups at the holder of the memberships, stated; reads only (`fundament person enrol` runs it) | `person` |
| `vpn_sign.yml` | The signer signs a person's VPN request for the identities the model named (`fundament person enrol` runs it) | `person`, `csr`, `names` |
| `vpn_list.yml` | The online signer's valid certificates, the listed persons' groups asked now, the CRL each appliance holds; reads only (`fundament ca list`) | `person` (optional) |
| `vpn_client_cert.yml` | An IKEv2 client certificate under the VPN CA for a person's CSR, on a site without a `ca` service | `person`, `csr`, `dest` |
| `mesh_inventory.yml` | the mesh account read (GET only) and classified, a report in the run's output directory; the operator's alone | `mesh_provider` (a site with several) |
| `mesh_converge.yml` | the mesh account's marked objects written from the model, the plan printed first; `--check` writes nothing; the operator's alone | `mesh_provider` (a site with several) |

Filters: `opnsense.py` (comparing intended policy with what the API reports, takeover), `netbird.py`
(a mesh account against the model), `ptp.py`, `netplan.py` (what of a netplan is networkd's, and the
saved connections that stay a user's). Module: `netbird_info` (the account, read). Lookup: `model` (`mesh`, `mesh_wanted`).
Derivations live in `fundament_model.netconfig`, `fundament_model.opnsense` and
`fundament_model.mesh`.

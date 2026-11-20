# fundament.network

A host's interfaces, neighbours, clocks and tunnels, and the firewall appliance over its API.
Options of each role: `ansible-doc -t role`; the traps are in each role's README.

| Role | What it does | Runs from |
|---|---|---|
| `network_interfaces`, `interface_pinning` | pins and the netplan from the model | class `workstation`; pins alone on class `hypervisor` |
| `workstation_network`, `ptp` | polkit self-service, PTP | class `workstation` |
| `lldp` | lldpd and its neighbour metrics | every managed machine |
| `wireguard_spoke`, `wg_fallback_ssh` | an outbound tunnel, the door when it is lost | classes `wireguard-spoke`, `wireguard-fallback` |
| `mesh_peer` | the client of the site's mesh provider, enrolled once, forwarding where it routes | a `mesh-peer` service whose provider names `driver: netbird` (home-fix-b) |
| `dns_zone` | NSD serving the host's `dns-zone` services, filled by their sync jobs | a `dns-zone` service on the host |
| `unbound_stub_zones` | a stub zone per `dns-zone` in the site's Unbound | a converged host providing a `dns` service on a site with zones |
| `opnsense_config_repo` | the receiver of the appliance's export | class `firewall-config-repo` |
| `opnsense_bootstrap`, `opnsense_converge`, `opnsense_captive_portal` | the appliance | the playbooks below, never a converge |

| Playbook | Action | Variable |
|---|---|---|
| `opnsense_build.yml` | FreeBSD router VM to OPNsense, then the converge | `fundament_firewall` |
| `opnsense_converge.yml` | policy from the model, `--check` first | `fundament_firewall` |
| `opnsense_portal.yml` | upload the portal templates | `fundament_firewall` |
| `vpn_client_cert.yml` | An IKEv2 client certificate from the site CA for a person's CSR | `person`, `csr`, `dest` |

Filters: `opnsense.py` (comparing intended policy with what the API reports, takeover), `ptp.py`. Derivations live in `fundament_model.netconfig` and `fundament_model.opnsense`.

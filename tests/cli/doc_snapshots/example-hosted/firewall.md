<!-- firewall/desk1.md -->
# Firewall: desk1

The inbound rule set of the host [desk1](../hosts/desk1.md) as `policy.flows_to` derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | From | To | Order | Source |
|---|---|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any | 192.0.2.0/26 | 192.0.2.20/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any | 2001:db8:3:10::/64 | 2001:db8:3:10::20/128 | normal | explicit |
<!-- firewall/docs.md -->
# Firewall: docs

The inbound rule set of the host [docs](../hosts/docs.md) as `policy.flows_to` derives it for
every host firewall (fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the
renderer has them.

| Flow | Action | Family | Proto | From | To | Order | Source |
|---|---|---|---|---|---|---|---|
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 4 | any | 192.0.2.0/26 | 192.0.2.10/32 | normal | explicit |
| [admin-ssh](../flows/general.md#flow-admin-ssh) | allow | 6 | any | 2001:db8:3:10::/64 | 2001:db8:3:10::10/128 | normal | explicit |

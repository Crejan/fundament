<!-- firewall/desk1.md -->
# Firewall: desk1

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | From | To | Order | Source |
|---|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any | 192.0.2.0/26 | 192.0.2.20/32 | normal | explicit |
| admin-ssh | allow | 6 | any | 2001:db8:3:10::/64 | 2001:db8:3:10::20/128 | normal | explicit |
<!-- firewall/docs.md -->
# Firewall: docs

The host's inbound rule set as `policy.flows_to` derives it for every host firewall
(fundament.linux.ufw_base); ICMP stays with the firewall's own defaults where the renderer has them.

| Flow | Action | Family | Proto | From | To | Order | Source |
|---|---|---|---|---|---|---|---|
| admin-ssh | allow | 4 | any | 192.0.2.0/26 | 192.0.2.10/32 | normal | explicit |
| admin-ssh | allow | 6 | any | 2001:db8:3:10::/64 | 2001:db8:3:10::10/128 | normal | explicit |

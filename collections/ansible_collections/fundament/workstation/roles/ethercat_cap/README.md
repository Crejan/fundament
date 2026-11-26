# ethercat_cap

Gives one group CAP_NET_RAW through `ethercat-shell` and `ethercat-run`, and ethtool's setters and
link up or down on the fieldbus ports, without a password.

Inputs: `ethercat_cap_group`, bound from the entitlement `fieldbus` of the class `realtime` (group
`ent-fieldbus`, or the site's mapped group); `ethercat_cap_port_glob`, a class value.

Traps: the group's membership is the directory's or the person rows'; a realm's own sudo rule, if
the site keeps one, must say the same. A wildcard after `ip link set <port>` would also allow
rename and netns, so the two words are spelled out.

# ethercat_cap

Gives a group CAP_NET_RAW through `ethercat-shell` and `ethercat-run`, and ethtool's setters and
link up or down on the fieldbus ports, without a password.

Inputs: `ethercat_cap_groups`, bound from the entitlement `fieldbus-use` of the class `realtime`
on every host that runs the role: its group (`ent-fieldbus-use`, or the site's mapped group)
and, on a directory or hosted directory site, the roles that hold it, each with the same lines;
`ethercat_cap_port_glob`, a class value.

Traps: the group's membership is the directory's or the person rows'; a realm's own sudo rule, if
the site keeps one, must say the same. A site with no host of the class `realtime` has no
`fieldbus-use` in force, and the binding refuses its hosts until a site entitlement brings the
right.
A wildcard after `ip link set <port>` would also allow rename and netns, so the two words are
spelled out.

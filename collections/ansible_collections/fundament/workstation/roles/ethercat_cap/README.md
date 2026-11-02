# ethercat_cap

Gives one group CAP_NET_RAW through `ethercat-shell` and `ethercat-run`, and ethtool's setters and
link up or down on the fieldbus ports, without a password.

Inputs: `ethercat_cap_group`, `ethercat_cap_port_glob`; class values.

Traps: the group's membership is curated in the directory; a realm's own sudo rule, if the site
keeps one, must say the same. A wildcard after `ip link set <port>` would also allow rename and
netns, so the two words are spelled out.

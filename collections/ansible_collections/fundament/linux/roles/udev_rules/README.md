# udev_rules

A slot: `udev_rules_files` maps a file name under `/etc/udev/rules.d` to its content, set on
a class or a hardware row, empty by default. Device rules are the site's data.

Traps: a name not ending in `.rules` is never read by udev (refused). A file dropped from the
input stays on the host. A rule added takes effect through `udevadm trigger`, which replays
add events on every device.

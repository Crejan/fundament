# convenience

`/etc/profile.d/sudo-aliases.sh`: `ls` as a long listing by time, and sudo-prefixed admin
commands for the logins in `convenience_sudo_logins` (class value, empty by default).

Trap: the product's converge logs in as root, so no product account wants the sudo aliases;
a site that keeps a sudo login names it here.

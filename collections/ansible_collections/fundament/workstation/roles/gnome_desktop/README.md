# gnome_desktop

GNOME under GDM on Xorg, Firefox and optionally Chrome: the session DCV's console captures.

Inputs: `gnome_desktop_profile` (`full`, `minimal`), `gnome_desktop_chrome`; class values.

Traps: `custom.conf` is written whole, with Wayland off and autologin off; a change restarts gdm,
which ends the console session (`dcvserver` is `PartOf=gdm3`) and, on an autologin node, drops the
autologin the seat helper set.

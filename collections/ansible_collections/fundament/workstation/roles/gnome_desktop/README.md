# gnome_desktop

GNOME on Xorg, Firefox and optionally Chrome: the session DCV's console captures. Before Ubuntu
26.04 that is GNOME under GDM; from 26.04 GNOME Flashback with Metacity under LightDM and
`lightdm-gtk-greeter`, X sessions only, the user list hidden.

Inputs: `gnome_desktop_profile` (`full`, `minimal`), `gnome_desktop_chrome`; class values. The
display manager follows the host's release, no input.

Traps: `custom.conf` (GDM) is written whole, with Wayland off and autologin off; a change restarts
gdm, which ends the console session (`dcvserver` is `PartOf=gdm3`) and, on an autologin node, drops
the autologin the seat helper set. On 26.04 `lightdm.conf` is written whole and holds no autologin:
the seat helpers keep that in a drop-in of their own. GDM stays installed there (the metapackage
needs it), disabled. A session of a 26.04 seat is a file under `/usr/share/xsessions`;
`gnome-flashback-metacity` is the one this role installs, and 24.04 has no such file unless a site
installs the package.

The Chrome repository's key is refused unless its text has the sha256 the role pins
(`gnome_desktop_chrome_key_sha256`). Google adds a signing subkey to the file about once a year, so
the pin moves then: the run stops with both hashes, and the new text is pinned after its primary
fingerprint is compared with the vendor's page, never by switching the check off.

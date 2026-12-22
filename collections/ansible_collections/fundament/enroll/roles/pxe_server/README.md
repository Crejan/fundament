# pxe_server

Proxy-DHCP, TFTP and HTTP for autoinstall PXE on the provider of the `pxe` service. `tasks_from`
`arm` and `disarm` are the actions `pxe_install`, `pxe_disarm` and `enroll` run for one host
(`pxe_server_target`). The `user-data*.j2` templates and `files/install_finish.py` are also what
the `fundament iso` builder renders.

One medium per Ubuntu release the site has an iso row for (`pxe_server_ubuntu_media`); `arm` takes
the host's, `pxe_server_installable` maps each host to its release.

Inputs: bound `pxe_server_*` (meta/fundament.yml) from the `pxe` service, the iso image rows and
the machines' interfaces; class values `pxe_server_keyboard`, `pxe_server_grub_timeout`,
`pxe_server_rescue_user`.

Traps: proxy mode answers only an arch with a `pxe-service` line, so arch 7 and 9 both have one;
HTTP Boot needs `HTTPClient` in the vendor list and option 60 echoed; `[ -f ]` on an HTTP path is
false in GRUB, so the armed file is sourced unconditionally; a CIDR in GRUB's HTTP host fails every
fetch, so the address is bare; an armed host installs at every network boot until enrolment; the
per-host user-data holds the install passphrase and root hash, readable on the segment until
disarm (accepted, replaced at enrolment). The hypervisor ISO is keyed on the file, not its version.
The bare-metal user-data wipes the largest disk, which may be a data disk. From 26.04 the install
names `clevis-dracut`, never `clevis-initramfs`, which would replace dracut. memtest86+ 8 ships
one image, served under both names. The installer's `geoip` is false: the stated archive is the
primary and no country mirror is chosen; the installer still asks the distribution's geolocation
service once for the time zone, which no setting stops.

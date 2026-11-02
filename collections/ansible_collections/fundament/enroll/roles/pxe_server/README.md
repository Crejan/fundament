# pxe_server

Proxy-DHCP, TFTP and HTTP for autoinstall PXE on the provider of the `pxe` service. `tasks_from`
`arm` and `disarm` are the actions `pxe_install`, `pxe_disarm` and `enroll` run for one host
(`pxe_server_target`). The `user-data*.j2` templates and `files/install_finish.py` are also what
the `fundament iso` builder renders.

Inputs: bound `pxe_server_*` (meta/fundament.yml) from the `pxe` service, the iso image rows and
the machines' interfaces; class values `pxe_server_keyboard`, `pxe_server_grub_timeout`,
`pxe_server_rescue_user`.

Traps: proxy mode answers only an arch with a `pxe-service` line, so arch 7 and 9 both have one;
HTTP Boot needs `HTTPClient` in the vendor list and option 60 echoed; `[ -f ]` on an HTTP path is
false in GRUB, so the armed file is sourced unconditionally; a CIDR in GRUB's HTTP host fails every
fetch, so the address is bare; an armed host installs at every network boot until enrolment; the
per-host user-data holds the install passphrase and root hash, readable on the segment until
disarm (accepted, replaced at enrolment). The hypervisor ISO is keyed on the file, not its version.

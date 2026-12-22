# nvidia_desktop

The vendor's NVIDIA driver (open module, DKMS, signed with `dkms_signing`'s MOK), the NVENC and FBC
session limit patches, nvtop, and Xorg's configuration or, on a laptop, `prime-select`.

Inputs: `nvidia_desktop_driver_version`, `_driver_url`, `_driver_sha256`, `_seat_force`, `_prime`, `_customedid`,
`_customedid_targets`; hardware values.

Traps: the installer is refused unless its file has the sha256 the role pins for the driver version
(a table in `vars/main.yml`, one row for each version the product vouches for: the default one), or
that `nvidia_desktop_driver_sha256` states, which a site sets for another version or a file at
another URL that is not the vendor's. A version with neither is fetched unchecked: the download warns
and `fundament check` lists a finding. A file that does not match stops the download, before the
distribution's driver is purged. The URL is checked as https at
load. The source rebooted here. The product never does: while nouveau holds the GPU the role raises
the reboot flag and ends, and the converge after the reboot installs. A driver change ends the
console session: on a busy seat (`fundament.workstation.seat_probe`) the role reports and ends
unless `nvidia_desktop_seat_force`. CustomEDID only where every output is a
dummy plug. `/root/dkms-mok` is `dkms_signing`'s, which runs first. A change of `xorg.conf` or the EDID restarts the
seat's display manager (gdm3, lightdm from Ubuntu 26.04), which ends the console session. The pinned driver
is untested on a 26.04 kernel here: its build and its X module are the hand test's.

The patch scripts are upstream's, pinned in `files/nvidia-patch.lock.json` (repository, commit,
sha256 of each); a test fails `make check` when a script differs from its digest, so never edit
them by hand. `make vendor/nvidia-patch` reports the newest upstream commit; `make
vendor/nvidia-patch COMMIT=<sha>` fetches both scripts there, shows the diff, writes them and the
pin. The accepted driver versions are the ones both pinned scripts list, read from them at run
time; any other is refused before the first change. The marker in `/var/log/nvidia-patch.log`
holds the driver version, a digest of that version's patch and the commit: a new driver patches, a
pin whose patch for this driver changed restores the backup and patches again, any other pin
update runs nothing.

# nvidia_desktop

The vendor's NVIDIA driver (open module, DKMS, signed with `dkms_signing`'s MOK), the NVENC and FBC
session limit patches, nvtop, and Xorg's configuration or, on a laptop, `prime-select`.

Inputs: `nvidia_desktop_driver_version`, `_driver_url`, `_prime`, `_customedid`,
`_customedid_targets`; hardware values.

Traps: the source rebooted here. The product never does: while nouveau holds the GPU the role raises
the reboot flag and ends, and the converge after the reboot installs. Pick a driver version both
patch scripts list, and refresh them from upstream together. CustomEDID only where every output is a
dummy plug. `/root/dkms-mok` is `dkms_signing`'s, which runs first.

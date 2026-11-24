# dkms_module

Out-of-tree kernel modules a board needs (a NIC driver the kernel lacks) as third-party DKMS
packages: fetched by URL, checked by digest, installed with `dpkg`, built for every installed
generic kernel and signed on build with the MOK `dkms_signing` enrols; the in-tree driver that
claims the device first is blacklisted. Runs where the hardware row lists `modules`.

Inputs: bound `dkms_module_modules` (the hardware row's `modules`); `dkms_module_packages` (per
module `{dkms, version, url, sha256, blacklist}`, a hardware row's `params` beside the module).

Traps: the version test is a substring of `dkms status`; a listed module without a package row
is a finding at load (the binding refuses the host) and fails the run; the headers of every
installed kernel are installed so a pending reboot never leaves a kernel without the module; the
package stays in apt's archive directory.

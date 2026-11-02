# boot

The one owner of a host's kernel packages and boot command line, and of the serial gettys. Runs
on every host that owns its kernel. Reboots nothing: it raises `/var/run/reboot-required`.

Inputs, bound by `bind_boot`: `boot_line`, `boot_machine`, `boot_consoles`, `boot_hypervisor`,
`boot_kernel`, `boot_isolated_cpus`, `boot_encrypted`, `boot_wol_interface`, `boot_wol_pinned`
(the board's `wol` on the default route's port: a drop-in of the product's `.link` pin where
there is one, else an ethtool oneshot bound to the device). Class or hardware values:
`boot_console_speed`, `boot_grub_gfxmode`, `boot_grub_timeout`. A site writes `kernel:` on a host,
class, CPU or hardware row (`doc/linux.md#boot`).

Traps: `/etc/default/grub` is the package's, never edited on the Debian family. The boot tool's
file is merged, not written: it holds `root=`; `/var/lib/fundament/boot-line` records what the
role added, so a token leaves only if the role put it there. No versioned kernel is ever removed
(that would purge the running kernel's modules), only the other flavours' metas. A newer kernel
of another flavour fails the host: GRUB boots the newest, a reboot would not help. RedHat is
untested.

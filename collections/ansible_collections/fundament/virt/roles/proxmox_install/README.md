# proxmox_install

Proxmox VE 9 on the Debian 13 a provider ships, by the vendor's page "Install Proxmox VE on Debian 13
Trixie": the key (pinned by checksum), the `pve-no-subscription` repository, `proxmox-default-kernel`, one
reboot into it, `proxmox-ve` and `postfix` (local only), then the Debian kernel and `os-prober` removed.
Runs on a `cloud_vm` of class `hypervisor`, which is also `cloud-hub`: phase identity, the first after the
hub's firewall in phase access, so no Proxmox listener exists before it stands. The baseline
`fundament.virt.proxmox` follows it.

Inputs: bound from the model (`bind_proxmox_install`), see `meta/argument_specs.yml`.

Traps:

- The host has no console; every refusal comes before the first change: not Debian 13 amd64, hostname not the
  node's name, the name resolves to loopback only, Secure Boot on, cloud-init managing `/etc/hosts`, Incus
  installed, the IPv4 input policy not DROP (IPv6 too where the host has a global address: the hub firewall sets
  that policy as well), the default route's interface not configured by systemd-networkd.
- The provider's interface is never written: no interfaces file, no `networking` restart (it detaches every
  guest), no netplan apply. `ifupdown2` reloads `/etc/network/interfaces` once on its first install; the file
  holds loopback only. The role compares address and gateway before and after and fails if they moved.
- The reboot happens only while `pve-manager` is not installed, so only a host with no guest. A host that has
  Proxmox and runs the Debian kernel gets `/var/run/reboot-required` and no reboot.
- A host that states a subscription is installed from `pve-no-subscription` all the same (the tool that sets
  the key is a package of the install); once Proxmox is installed this role writes no repository, and the
  baseline holds the enterprise one.
- The key is placed while the package `proxmox-archive-keyring` is absent; the package then owns the path and
  ships another file there (three releases' keys), so the pinned checksum is the first install's alone.
- Packages install without recommends: `grub-pc` (a second boot loader), `proxmox-firewall` (the nftables
  backend, where the node firewall of the product is the classic one), `zfsutils-linux`, `frr`, `skopeo`.
- A dry run of a first run cannot read the firewall nor the repository; it says so and the real run decides.

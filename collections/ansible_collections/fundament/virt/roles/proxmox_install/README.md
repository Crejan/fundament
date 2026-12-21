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
  node's name, the name resolves to loopback only (in a dry run: the address base writes for it, the model's, is loopback or none), Secure Boot on, cloud-init's merged configuration managing the name or `/etc/hosts` (see below), Incus
  installed, the IPv4 input policy not DROP (IPv6 too where the host has a global address: the hub firewall sets
  that policy as well), the default route's interface not configured by systemd-networkd.
- The file base places in `/etc/cloud/cloud.cfg.d` (`preserve_hostname`, `manage_etc_hosts: false`) keeps cloud-init from
  renaming the host or rewriting `/etc/hosts` at the reboot. cloud-init merges `cloud.cfg`, then that directory in
  the order of the names (a later file wins, `*.cfg` only), then the instance's cloud-config (user-data,
  vendor-data), which wins over all of it. So the file has the last name (`zz-`), a provider's image may ship
  a file that sorts after any name, and the role reads cloud-init's own merge before the reboot
  (the module `fundament.linux.cloud_init_names`, over the distribution's `cloudinit` module) and refuses with the files that sort after
  its own; what only the VM's order can change (user-data) is refused the same way. A file of the image is never
  edited or deleted. A dry run has not placed the file and does not read the merge.
- The node's name is judged twice: before the first change, and again after the reboot, before `proxmox-ve`. A
  hosts line cloud-init took back stops the run there, naming `/etc/hosts` and its first line, not at the first
  `pvesh` call of a later role.
- A host that came back with the name unresolvable has `pve-cluster` failed ("Start request repeated too quickly")
  and the units after it with it; systemd starts none again, and the postinst that makes the skeleton of `/etc/pve`
  (`pvecm updatecerts`) ignored its failure. A rerun resets every failed unit among
  `pve-cluster pve-firewall pve-ha-crm pve-ha-lrm pvescheduler pvestatd`; only where `pve-cluster` was failed it
  starts the failed ones that are enabled, `pve-cluster` first (a unit that failed for its own reason on a healthy
  node is reset, not started). Then, by the state alone, `pvecm updatecerts` runs wherever
  `/etc/pve/nodes/<node>/pve-ssl.pem` is missing, so a rerun that stopped after the start still makes the skeleton,
  and the run fails where the file is still missing afterwards (`--silent` ignores Proxmox's own errors). A dry run
  names what the real run resets, starts and makes; the roles after this one end their dry run with a line while
  `/etc/pve` is not a mount.
- The input policy is read twice: before the first change, and again after the reboot, directly before
  `proxmox-ve`. The rules of the new boot come from the file the firewall role saved; a host that came back without
  them stops the run before the packages that listen on every address.
- The provider's interface is never written: no interfaces file, no `networking` restart (it detaches every
  guest), no netplan apply. `ifupdown2` reloads `/etc/network/interfaces` once on its first install; the file
  holds loopback only. The role compares address and gateway before and after and fails if they moved.
- The reboot happens only while `pve-manager` is not installed, so only a host with no guest. A host that has
  Proxmox and runs the Debian kernel gets `/var/run/reboot-required` and no reboot.
- A host that states a subscription is installed from `pve-no-subscription` all the same (the tool that sets
  the key is a package of the install); once Proxmox is installed this role writes no repository, and the
  baseline holds the enterprise one.
- `pve-manager` brings the enterprise source enabled, and a refresh of the lists answers 401 on it. A node without
  a subscription has it turned off in the pass that installs the packages, before anything refreshes; so a pass
  that stopped after the install does not fail at the hub firewall's refresh on the next run.
- The key is placed while the package `proxmox-archive-keyring` is absent; the package then owns the path and
  ships another file there (three releases' keys), so the pinned checksum is the first install's alone.
- Packages install without recommends: `grub-pc` (a second boot loader), `proxmox-firewall` (the nftables
  backend, where the node firewall of the product is the classic one), `zfsutils-linux`, `frr`, `skopeo`.
- A dry run of a first run cannot read the firewall nor the repository; it says so and the real run decides.

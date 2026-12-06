---
id: ubuntu-26-04-server-joins-the-catalogue-beside-24-04
title: Ubuntu 26.04 server joins the catalogue beside 24.04, and each role follows the host's release
date: 2026-12-06
status: accepted
---

# Ubuntu 26.04 server joins the catalogue beside 24.04, and each role follows the host's release

## Context

The operator's direction of 2026-12-04, after the findings on NFS over TLS
([../storage.md#nfs_tls](../storage.md#nfs_tls)): the product gets no mechanism for a server whose
tlshd cannot enforce revocation or ignores the site's trust store, and no package of its own; a
site that needs both moves to Ubuntu 26.04, whose ktls-utils is newer. This record says what that
takes. Its facts and tables describe the product before anything of it was built. The seats'
remote desktop and `cset` were the operator's to choose ([What was weighed](#what-was-weighed)).

### How the facts were read

All on 2026-12-04. The roles were read at commit f6967065; what landed up to 0cf79a11 touches
`ldap_client`, `meshcentral` and pages, nothing release-bound. No host was touched and no Ubuntu
26.04 system was booted.

| Mark | Source |
|---|---|
| I | package indexes of `noble` and `resolute` (`main`, `universe`, with `-updates` and `-security`; `restricted` for NVIDIA) from `archive.ubuntu.com`, each `InRelease` verified with the Ubuntu archive keyring, each index against its checksum there. `resolute` is dated 2026-04-23, `resolute-updates` 2026-12-04 13:49 UTC |
| C | `Contents-amd64` of `resolute` and `resolute-updates` |
| P | files of a binary or source package downloaded from the archive and checked against the index (a source package's files against its `.dsc`) |
| R | run: a 26.04 program from such packages, unprivileged on a build machine with its own kernel, on what a role writes or calls. Evidence about that program, not about a 26.04 system |
| T | the role, page or code of this tree |
| V | a vendor's page or repository, named where used |

### Catalogue

| Place | Today | For `ubuntu-26.04-server` |
|---|---|---|
| `python/model/src/fundament_model/catalogue/os.yml` | `ubuntu-22.04-server`, `ubuntu-24.04-server` of family `ubuntu` | one row, `{family: ubuntu, release: "26.04", variant: server}`; the family is unchanged |
| `catalogue/kernels.yml` | `hwe` is keyed by `22.04` and `24.04`; `lowlatency` and `realtime` apply to `any` | `hwe` gains `26.04` (`linux-image-generic-hwe-26.04`, `linux-headers-generic-hwe-26.04`); `lowlatency` names `22.04` and `24.04` instead of `any`; `generic`, `realtime`, `metas` and `release` unchanged [I] |
| `catalogue/classes.yml`, `catalogue/profiles.yml` | a class states a flavour; rows select by family | nothing |
| OS gate, `core/playbooks/converge.yml` | the host's `distribution_version` starts with the row's release | nothing |
| `linux/roles/boot/tasks/kernel-debian.yml` | looks up architecture, release, `any` | nothing |
| a site's `catalogue/os.yml` | may define `ubuntu-26.04-server` itself | such a site is refused at load once the product has the row, as is one defining the same family, release and variant under another key [T]. The fixture site `example` defines it, and `tests/model/test_model_os.py` and [../model/catalogue.md](../model/catalogue.md) use it as their example: they take another key |

Other places outside the tests that name a release or read a release fact [T]:

| Place | What | For 26.04 |
|---|---|---|
| `base` (`fundament.sources.j2`, `tasks/packages.yml`), `proxmox` | the codename comes from `distribution_release` | nothing |
| `unattended_updates/vars/main.yml` | origins by `${distro_codename}`; a comment names an `hwe-22.04` kernel | nothing |
| `sshd_service` plugin | chooses by the `os-release` ID | nothing |
| `fundament_host.package_inventory`, `fundament_host.vulns` | `os-release` goes to the scanner | whether the pinned Grype has data for 26.04: not verified |
| `identity_client/vars/main.yml` | a comment lists the releases whose `sss` PAM profile has the `pam_localuser` line | 26.04's has the same profile [P]; the comment gains the name |
| `ssh_host_key/tasks/main.yml`, [../linux.md](../linux.md) | "Ubuntu 22.04+" | true as written |
| `ptp/templates/ptp4l.conf.j2` | a comment on 24.04's linuxptp 4.0 | 26.04 has 4.4 [I]; the comment |
| `dcv_server` (`defaults`, `argument_specs`) | the bundle URL names `ubuntu2404` | [Seats](#seats) |
| `verda_image_info`, `verda_instance` | image names as examples | nothing |
| [../storage.md#nfs_tls](../storage.md#nfs_tls), the `nfs_tls` README | what tlshd reads per release | a row for 26.04 |
| `fundament_model.netboot`, `pxe_server`, `fundament iso` | one iso row of family `ubuntu` | [The way from 24.04](#the-way-from-2404) |

### What differs under several roles

| Subject | 26.04 | Consequence | Source |
|---|---|---|---|
| sudo | `sudo` and `sudo-rs` are both in the minimal system; by alternative priority `/usr/bin/sudo` and `visudo` are sudo-rs 0.2.13, classic sudo 1.9.17 is `sudo.ws` | sudo-rs's `visudo` refuses `Defaults!<alias> !authenticate`, which a site's grant options write through `admin_keys`, refuses `log_output`, and refuses a command argument such as `eth* *`; it accepts a port glob such as `eth[0-9]` in the rules `ethercat_cap` writes, but its manual matches arguments literally, so such a rule would never apply. `visudo.ws` accepts all of them | P, R (`visudo` only; sudo itself not run) |
| coreutils | `date`, `sort`, `stat`, `timeout`, `cut`, `od` and others are uutils; `cp`, `mv`, `rm`, `df` stay GNU | the `date`, `sort`, `timeout` and `stat` calls of the product's host scripts gave the same output as GNU | P, R |
| initramfs | the default is dracut; `initramfs-tools` conflicts with it | `clevis-initramfs` would replace dracut; `clevis-dracut` (universe) exists; dracut ships its own `update-initramfs` | I, P |
| desktop sessions | no X11 session of GNOME or Ubuntu, only Wayland; X11 sessions come from `plasma-session-x11` (universe), Xfce or GNOME Flashback; the Xorg server is still packaged | [Seats](#seats) | C |
| time | `chrony` 4.8 ships Ubuntu's pools with `nts` in `/etc/chrony/sources.d`. In chrony's default mode an unauthenticated source counts only while an authenticated one can be selected and agrees | a host that cannot reach NTS never synchronises to the model's own time server: with an unreachable `nts` pool beside a reachable plain server no synchronisation happened; with `authselectmode ignore` it did | P, R |
| `/tmp` | a tmpfs of half the memory | nothing the roles keep lives there; large files of users or site roles do not belong there | P |
| SSSD | 2.12 runs as user `sssd`; its unit sets `/etc/sssd` to `root:sssd`, group-readable, at every start | `ldap_client` and `identity_client` write `sssd.conf` as `root:root` 0600: every converge would report it changed and restart SSSD. Whether Debian 13's package does the same was not read | P, T |
| OpenSSH | 10.2p1 logs a session as `sshd-session`, not `sshd`. The drop-ins the roles write parse with its `sshd`. GSSAPI is still in `openssh-server`; Debian has announced its move to `openssh-server-gssapi` and `openssh-client-gssapi` | `syslog_client` forwards by `$programname == 'sshd'` and would miss the logins | P, R |
| Python | 3.14 on the host | the repository's own tests already run on 3.14; `apt_source`'s tests pass against 26.04's `python3-debian` 1.0.1 | I, R |

### Every role

"Same": every package the role installs is in the 26.04 indexes under that name, and nothing read
changes what it writes; not run on 26.04. "Differs": the role or its page has to change. "Not
known": a new major version or behaviour that only a run settles.

| Role | What depends on the release | 26.04 | Source |
|---|---|---|---|
| `linux.base` | packages, apt sources, chrony, needrestart | differs: chrony; sudo (selection). Sources, `DAEMON_OPTS`, the rest same | I, P, R |
| `linux.admin_keys`, `linux.local_accounts` | sudoers drop-ins, sshd drop-in | differs: sudo | P, R |
| `linux.ldap_client` | `sssd`, sudoers drop-in, PAM profile | differs: `sssd.conf` ownership, sudo. Profile and client key group same | I, P, T |
| `linux.identity_client` | FreeIPA client 4.13.1, `sssd`, `pam-auth-update`, GSSAPI | differs: `sssd.conf` ownership. Join and sudo rules from the directory: not known | I, P, T |
| `linux.login_gate` | `pam_exec` in sshd, `sshd -T` | same; the second factor on a real login is a hand check | R |
| `linux.ssh_server`, `linux.sshd` | sshd drop-in, `ssh` unit and socket | same | P, R |
| `linux.fail2ban` | fail2ban 1.0.2 to 1.1.0 (universe), journal backend | not known; its sshd filter and journal match name `sshd-session` | I, P |
| `linux.auditd` | auditd 3.1 to 4.1; the rules are loaded by a unit of their own, `audit-rules.service`, which `auditd.service` wants | not known: that a restart reloads changed rules follows from the units, not run | I, P |
| `linux.boot` | kernel packages by catalogue, GRUB drop-in, `ethtool` | same; the kernel is 7.0 | I |
| `linux.disk_encryption` | clevis packages, initramfs | differs: `clevis-dracut` | I, P |
| `linux.dkms_module`, `linux.dkms_signing` | DKMS 3.0.11 to 3.2.2, headers, MOK | same framework variables; a site's own module against kernel 7.0: not known | P |
| `linux.host_kit`, `linux.host_tls` | `step-cli` from the vendor's suite `debs`; the kit's Python is uv's own | same; the repository's signature passes 26.04's `sqv` under apt's policy | I, R, V |
| `linux.apt_source` | `python3-debian` private deb822 API, vendor repositories | same; the vendor repositories of netbird, Grafana, Chrome, VS Code and NodeSource pass the same signature check | R, V |
| `linux.ufw_base` | `ufw` 0.36.2 on both, output parsed | same | I |
| `linux.performance` | `linux-tools-generic` | same | I |
| `linux.site_role` | `ansible-core` 2.16 to 2.20 (universe) | not known: a site's own content under it | I |
| `linux.ssh_host_key`, `linux.ticket_sync`, `linux.unattended_updates`, `linux.user_scratch` | sshd include, `/tmp`, origins, the system Python | same | I, P, T |
| `network.network_interfaces` | NetworkManager 1.46 to 1.54, netplan 1.0/1.1 to 1.2, `isc-dhcp-client` (universe on both) | not known | I |
| `network.interface_pinning` | `.link` files, `update-initramfs` | not known: that dracut applies the pinned names | P |
| `network.dns_zone`, `network.unbound_stub_zones` | NSD 4.8 to 4.14, Unbound 1.19 to 1.24 (universe) | not known: configuration not parsed | I |
| `network.ptp` | linuxptp 4.0 to 4.4 | same; comment | I |
| `network.workstation_network` | polkit 124 to 127, JavaScript rules | same | I |
| `network.mesh_peer`, `network.lldp`, `network.wireguard_spoke`, `network.wg_fallback_ssh` | NetBird's suite `stable`, `lldpd`, WireGuard, `ufw` output | same | I, V |
| `observability.syslog_client`, `observability.log_aggregator` | rsyslog 8.2312 to 8.2512, program names | differs: `sshd-session`. Whether `sudo.ws` logs as `sudo`: not verified | I, P |
| `observability.smart_exporter` | disables `smartd.service` where its unit file exists | differs: 26.04 ships `smartmontools.service` only, so the daemon stays on | P |
| `observability.alertmanager`, `prometheus`, `node_exporter`, `loki`, `promtail`, `grafana`, `nvidia_gpu_exporter`, `psu_exporter`, `package_inventory`, `log_pull`, `pull_source` | pinned releases, Grafana's suite `stable`, `rsync`, `rrsync` | same; the NFS and ZFS alert rules rest on kernel counters: not known | I, C, V |
| `observability.nut` | NUT 2.8.1 to 2.8.4, diverted `nutshutdown` | same | I, C |
| `observability.vuln_scan` | pinned Grype | not known: its data for 26.04 | T |
| `observability.diag` | sudoers drop-in | same with classic sudo | T |
| `storage.nfs_tls` | tlshd | differs: [tlshd](#tlshd) | P |
| `storage.nfs_server` | nfs-utils 2.6.4 to 2.8.5; `nfs-server.service` now starts `nfsdctl autostart`, else `rpc.nfsd` | not known: that `nfsdctl` honours the role's `vers3 = n` | I, P |
| `storage.nfs_client` | `nfs-common`, the role's own idmapd unit | same | I, P |
| `storage.zfs_pool`, `storage.nfs_scratch` | OpenZFS 2.2.2 to 2.4.1 | same; 26.04 has the 2.3 that scratch deduplication needs | I, T |
| `storage.backup`, `storage.pack` | pinned restic, sanoid 2.2 to 2.3, `zpool status` parsed, `zfs send` between hosts | not known: the parsing under 2.4; a stream from 2.4 into a 2.2 pool | I |
| `edge.nginx_reverse_proxy`, `edge.docs_portal` | nginx 1.24 to 1.28 | not known: configuration not parsed; no deprecated `http2` form is written | I, T |
| `edge.acme_issuer`, `edge.cert_receive` | `acme.sh` pinned, `openssl`, sudoers | same with classic sudo | I |
| `edge.zulip` | Zulip 12.1's installer | same: tag 12.1 lists Ubuntu 26.04 | V (`zulip/zulip`) |
| `identity.keycloak` | `openjdk-21` (now universe), PostgreSQL 16 to 18 | not known: the pinned Keycloak on PostgreSQL 18 | I |
| `identity.approval_broker`, `identity.porter` | `openssh-client`, sudoers, `ssh-keygen` output | porter's rule parses under both sudos; OpenSSH 10.2 output and the broker's release: not known | I, R |
| `identity.step_ca` | the vendor's suite `debs` | same | R, V |
| `enroll.pxe_server` | the installed system's packages, memtest86+ 7 to 8 | differs: memtest86+ 8 ships `/boot/mt86+x64` only, so the copy of `memtest86+x64.bin` and `.efi` fails on a 26.04 boot host; the user-data installs `clevis-initramfs`, edits `INIT_SYSTEM` and names `dnsutils` (now only provided by `bind9-dnsutils`). `ds=nocloud-net` under the new cloud-init: not verified | C, I, T |
| `enroll.meshcentral` | NodeSource's suite `nodistro` | same | R, V |
| `virt.incus_host`, `virt.incus_container` | Incus 6.0.0 to 6.0.5 (universe) | not known | I |
| `virt.lxc_container` | a guest's template and bootstrap | same commands; `pve-container` records 26.04 from 6.0.12, and Proxmox offers `ubuntu-26.04-standard` 26.04-1 | P, V (`download.proxmox.com`) |
| `virt.cloudinit_seed` | network config with `gateway4`, read by the guest | not known | T |
| `virt.qnetd` | `corosync-qnetd` | same | I |
| `cloud.booking`, `cloud.node_anchor`, `cloud.cloud_hub_firewall` | `openssh-client`, WireGuard, `iptables-persistent`, sudoers | same with classic sudo | I |
| `cloud.verda_provision`, `cloud.cloud_node_image` | the provider's base image; GDM, an Xorg drop-in, a unit ordered after `cloud-init.service` | differs: [Seats](#seats). The provider's 26.04 image, and `cloud-init.service` (not among the units the 26.04 `Contents` index lists): not verified | C, T |
| `workstation.dcv_server`, `workstation.gnome_desktop`, `workstation.desktop_kiosk`, `workstation.kde_desktop`, `workstation.nvidia_desktop`, `workstation.place` | console session on Xorg; GNOME 46 to 50, Plasma 5.27 to 6.6; GNOME Online Accounts 3.58 no longer reads the `whitelisted-providers` key the kiosk sets (dropped in 3.56); NVIDIA's installer against the kernel; `place`'s session ids | differs: [Seats](#seats). The pinned driver 580.178.04 against kernel 7.0: not known (the archive's 580 package is 580.196.07) | C, I, V |
| `workstation.dcv_license_server` | the licence manager's tarball | not known | T |
| `workstation.seat_manager` | builds `gssapi` on the host | not known: under Python 3.14 | I |
| `workstation.realtime_tuning` | `cpuset` 1.6.2, `cpufrequtils` (universe) | differs: `cset` mounts the cgroup v1 `cpuset` filesystem and knows nothing else, and the 26.04 kernels are built without `CONFIG_CPUSETS_V1`, so it cannot work ([Decision](#decision)) | P (not run) |
| `workstation.ethercat_cap` | sudoers rules with globs in arguments | same with classic sudo | P, R |
| `workstation.user_proxy` | Squid 6.14 to 7.7, `date` in its exporter | same: the example configuration parses; `date` reads the same input | I, R |
| `workstation.developer`, `gige_camera`, `rt_tools`, `workstation_tools`, `realtime_limits` | packages (`libglu1-mesa-dev` is now universe), vendor repositories | same | I, R |
| the host programs (`fundament_host`) | `apt-check` and `apt-get -s`, `needrestart`, `clevis` and `zfs` output | not known | T |

Nothing release-bound: `linux.app_updates`, `ca_trust`, `group_limits`, `monitored_job`, `release_archive`,
`resolver_file`, `udev_rules`, `ssh_host_cert`, `identity.directory_person`, `ipa_cert`,
`ipa_group_pubkeys`, `edge.acme_cert`, `acme_run_timer`, `enroll.bmc_setup`,
`network.netbird_inventory`, `observability.topology_exporter`, `cloud.hetzner_dns_record`,
`hetzner_dns_zone`, `ionos_dns_record`, `ionos_dns_zone`, `workstation.dcv_exporter`, `seat_probe`.

No Ubuntu host runs them: `identity.freeipa_server`, `ipa_access_exporter` (RHEL family);
`network.roaming_uplink`, `workstation.player` (Debian); `virt.proxmox`, `proxmox_cluster`,
`proxmox_vm`, `proxmox_firewall`, `proxmox_backup_job`, `container_state_datasets` (Proxmox);
`network.opnsense_*` (OPNsense).

Every word that names a `noble` package in the collections' task, default, variable, template and
YAML files and in the YAML and templates of the model and host packages was looked up in
`resolute`: three are absent, `linux-image-lowlatency`, `linux-headers-lowlatency` and `dnsutils`
as a package of its own; two moved from `main` to `universe`, `openjdk-21-jre-headless` and
`libglu1-mesa-dev` [I]. A name that is built from a variable, or that a site states, is not
covered.

### tlshd

ktls-utils is 1.3.0-2, in `resolute/universe` only, with nothing in `-updates` or `-security`.
Read in the source package, its files checked against the `.dsc`; Debian's patches touch the build
configuration only.

- It reads `/etc/tlshd/config`; without `-c` it still reads `/etc/tlshd.conf` where that exists and
  logs that it should move. The package moves the old conffile.
- It reads `x509.truststore` and `x509.crl` of `[authenticate.client]` and `[authenticate.server]`.
  Where the truststore key is missing or the file cannot be read, it takes the system trust store.
  The role's file states the truststore in both sections and the CRL in the server's.
- The same GnuTLS calls made with 26.04's GnuTLS 3.8.12 tools: with the site's root as the only
  trust and a CRL signed by the signer's intermediate, a revoked client certificate was refused
  and another was accepted; with the intermediate added to the trust file the revoked one was
  refused too; an expired CRL let a certificate it does not name pass and still refused the one it
  names [R].
- The drop-in `InaccessiblePaths=/etc/ssl/certs`: GnuTLS loads its system trust from there, and
  loaded no certificate with the directory hidden, so the drop-in does what it does on Debian 13
  [R, in a user namespace, not as a unit].
- The unit is `tlshd.service` and needs the kernel's handshake upcall, which 7.0 has.

Not verified: tlshd itself, which only a kernel upcall exercises; a CRL fetched from a running
signer; a handshake from a container.

The two ends of a mount:

| Server | Client | Result by the sources |
|---|---|---|
| 26.04 | 26.04 | works; the server refuses a revoked client certificate |
| 26.04 | Debian 13 (1.0.0) | works; the server refuses a revoked client certificate; the client checks no revocation of the server |
| Debian 13 | 26.04 | works as today; no revocation at the server |
| 26.04 | 24.04 (0.9) | no handshake: the 24.04 end ignores the truststore, and the drop-in leaves it none. A new server does not help an old client |

A client checks no revocation of its server on any release: the role writes the CRL in the
server's section only.

### Realtime kernel

| | 24.04 | 26.04 |
|---|---|---|
| Flavour `realtime`: `linux-image-realtime`, `linux-headers-realtime`, `linux-tools-realtime` | `noble-updates/universe` only, one version, 6.8.1-1015.16, published 2025-03-10 (Launchpad); nothing in `-security` | `main`: 7.0.0-14.14.1 at release, 7.0.0-44.44.1 in `-updates` and `-security`, source `linux-realtime` |
| `CONFIG_PREEMPT_RT` | y | y (`PREEMPT_LAZY` y, no `PREEMPT_DYNAMIC`) |
| `HZ`, `NO_HZ_FULL`, `RCU_NOCB_CPU`, `CPU_ISOLATION` | 1000, y, y, y | 1000, y, y, y |
| `MODULE_SIG_FORCE` | not set | not set |
| `CPUSETS_V1` | no such switch | not set |
| Compiler | gcc 13.3 | gcc 15.2; no Rust in the realtime flavour |

Read from the `.config` of each `linux-headers` package [P]. The generic 7.0 kernel has
`PREEMPT_DYNAMIC` and `PREEMPT_LAZY` and no `PREEMPT_RT`.

- How a host gets it, on both: a class states `kernel: {flavour: realtime}`; `boot` installs the
  catalogue's packages; the product derives the isolation arguments. Nothing changes for 26.04.
- A subscription: none is needed for the 26.04 packages. The public archive has no update of
  24.04's realtime kernel beyond the version above; Ubuntu Pro's archive was not read.
- `linux-image-lowlatency` is gone. `resolute` has `lowlatency-kernel`, which only adds
  `preempt=full rcu_nocbs=all` to GRUB for the generic kernel.
- `hwe`: 24.04's `linux-image-generic-hwe-24.04` is already 7.0.0-44 in `noble-updates`, so an
  `hwe` host keeps its kernel line. 26.04's is `linux-image-generic-hwe-26.04`.
- DKMS and MOK: DKMS 3.2.2 takes `mok_signing_key` and `mok_certificate` from
  `framework.conf.d`, which `dkms_signing` writes, and `sign-file` is in the headers package.
  Neither DKMS version reads the `sign_tool` line the role also writes. Every out-of-tree module
  must build against 7.0 and `PREEMPT_RT` with gcc 15: a site's packages and NVIDIA's installer
  are not verified. Loading a signed module under Secure Boot is a hand check.
- 26.04 also has `linux-image-realtime-hwe-26.04`, today the same 7.0.0-44.44.1; 24.04 has no
  such package. The catalogue names `linux-image-realtime` only, which is enough.

### What a site's hosts take

One site's model was read for the product roles its 24.04 hosts get. Its own roles are not part of
this record. Every 24.04 group gets `base`, `admin_keys`, `ldap_client`, `sshd`, `ssh_server`
(not the hub), `ssh_host_cert`, `fail2ban`, `host_kit`, `udev_rules`, `unattended_updates`,
`node_exporter`, `package_inventory`, `pull_source`, `syslog_client` and `diag`: of these `base`,
`admin_keys`, `ldap_client` and `syslog_client` differ, `fail2ban` is not known.

| Group | Beyond the common set | State on 26.04 |
|---|---|---|
| service containers | booking, ACME, proxy, docs, netboot, monitoring and logs, seat web front, remote console | `pxe_server` differs; nginx, `seat_manager`, `vuln_scan` not known |
| file server, a privileged container | `host_tls`, `nfs_server`, `nfs_tls`, `nfs_scratch` | `nfs_tls` differs, `nfs_server` not known; tlshd in a container is a hand check |
| bastion container | `host_tls`, `user_scratch`, `nfs_client`, `nfs_tls` | `nfs_tls` differs |
| cloud VM, chat | Zulip, `cert_receive`, `auditd`, `boot`, `ufw_base`, `wireguard_spoke`, `backup` | `auditd`, `backup` not known |
| cloud VM, hub | `cloud_hub_firewall`, `node_anchor`, Incus, `wg_fallback_ssh`, `auditd`, `boot` | Incus and `auditd` not known |
| licence container | `dcv_license_server` | not known |
| realtime hosts | `boot`, `dkms_signing`, `realtime_tuning`, `realtime_limits`, `ethercat_cap`, `rt_tools`, `ptp`, `network_interfaces`, NFS client with TLS, `developer` and others | `realtime_tuning` differs (`cset`); the rest same or not known |
| realtime development host | as above without NFS | the same |
| camera hosts (`hwe` kernel) | `dcv_server`, `gnome_desktop`, `kde_desktop`, `desktop_kiosk`, `gige_camera`, NFS client with TLS and others | held by [Seats](#seats) |
| GPU workstations | as camera hosts without `gige_camera`, with `nvidia_desktop`, `nvidia_gpu_exporter`, `psu_exporter`, `dkms_module` | held by [Seats](#seats) |
| cloud node image | `cloud_node_image`, `dcv_server`, `gnome_desktop`, `desktop_kiosk`, tools | held by [Seats](#seats) and the provider's image |

What only the seats need: the desktops (`gnome_desktop`, `kde_desktop`, `desktop_kiosk`), the GPU
driver (`nvidia_desktop`, `nvidia_gpu_exporter`), the remote desktop (`dcv_server`,
`dcv_exporter`, `seat_probe`, with the licence server and the seat front elsewhere). `place` is
another front for the same seats; the site read does not use it.

### Seats

- The product's seat is a DCV console session on the real Xorg server, which alone gets NVENC and
  frame capture; the claim helpers switch GDM to Xorg and require a session file under
  `/usr/share/xsessions` [T].
- 26.04 ships no X11 session of GNOME or Ubuntu [C].
- Amazon DCV 2026.0 (2026-10-13; build 25174 of 2026-10-28) adds Ubuntu 26.04 "(virtual sessions)
  based on Wayland"; "With Wayland, Amazon DCV supports virtual sessions only", with GNOME and GDM
  only; its Linux install index lists 26.04 under Wayland alone and 24.04 under X11. None of
  those pages offers a console session on 26.04 [V:
  [release notes](https://docs.aws.amazon.com/dcv/latest/adminguide/doc-history-release-notes.html),
  [install index](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux.html),
  [Wayland prerequisites](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-wayland-prerequisites.html)].

### The way from 24.04

The product installs a machine and has no release upgrade: no role runs `do-release-upgrade`, and
nothing tests a host that came that way. So a host moves by a reinstall
([../operate/replace-host.md](../operate/replace-host.md)), a container by a new guest from the
26.04 template, a cloud VM by a new instance.

| | |
|---|---|
| Lost | the system disk: local homes and scratch on it, service data under it (metrics, logs, dashboards, a database, chat data, a CA's database), anything installed by hand. A container loses its volumes, not the node's directories mounted into it |
| Restored by a converge | packages and configuration, local accounts and grants, the host key from its slot (`--rekey` once), keys and certificates from their slots, the DKMS signing key from its slot |
| By hand | `enroll` (passphrase, TPM binding, MOK queue), a realm member's host entry, a restore of service data where `backups.yml` holds it |
| Trap | the bare-metal user-data wipes the largest disk: on a host whose data disk is larger than its system disk, that is the data disk [T] |

Whether the firmware's MOK list survives the install, so that the same key needs no new
enrollment: not verified.

Both releases in one site: the model states `os` per host, the gate, rows and kernel packages
follow it, so a site can run both. In the way:

- The boot service serves one Ubuntu medium (`netboot`: two iso rows of family `ubuntu` are
  refused), and arming refuses a host of another `os`. While the one row says 26.04, no 24.04
  machine can be reinstalled.
- A 24.04 host cannot mount over TLS at all ([tlshd](#tlshd)).
- A ZFS stream from a 26.04 pool into a 24.04 pool may be refused, depending on its features: not
  verified.

### How it is checked

Today for 24.04: `make check` runs on the controller against fixture sites (model, bindings, role
surfaces, the host programs on Python 3.14) and runs no role on a system of the release it serves;
there is no image or VM test. What proves a role is the converge of the acceptance site and the hand checks of
the pages. The same proof for 26.04 is: the catalogue row and each new branch covered where a
criterion below is confirmed; a converge of 26.04 guests (VM and container) of the acceptance
site, run a second time with no change; and the hand checks.

Only a real host shows, so these become hand checks:

1. Autoinstall by network and by medium on a machine with TPM and Secure Boot: boot chain, LUKS
   unlock through dracut and clevis, boot order.
2. A DKMS module signed with the slot's MOK loads under Secure Boot, generic and realtime kernel.
3. The realtime kernel boots on the realtime hardware with the derived arguments; latency measured
   against the same machine on 24.04.
4. NFS with `xprtsec=mtls` between two 26.04 hosts and from a Debian 13 client; a revoked client
   certificate is refused; the same with a server in a privileged container.
5. The product's and the site's sudo grants work as written, and sudo's and sshd's log lines
   arrive at the aggregator.
6. A directory login, the second factor, and a second converge that restarts nothing.
7. A host without a way to NTS synchronises to the model's time server.
8. Pinned interface names survive a reboot.
9. With the seats: the GPU driver builds and a session starts on the hardware.

### What was weighed

**Seats on 26.04.** DCV supports on 26.04 only virtual sessions on Wayland with GNOME; the
product's seat is a console session on Xorg.

| Option | Consequence |
|---|---|
| A. Seats stay on 24.04; everything else may move | nothing to design now; the seats mount no NFS share over TLS until they move. 24.04's standard support ends 2029-05-31 (`distro-info-data`) |
| B. Seats move, as virtual Wayland sessions | vendor-supported; no console session, GNOME only (the KDE and Xfce choice goes); the seat protocol is designed anew; applications that need X11 run under Xwayland or not at all |
| C. Seats move, with a console session on an X11 desktop from `universe` (Plasma X11 or Xfce) | keeps the seat protocol's shape; no GNOME seat; the vendor does not list it for 26.04, and only a real workstation shows whether it works |

**`cset` on 26.04 realtime hosts.** `realtime_tuning` installed `cpuset` and let every login run
`cset` through sudo. It cannot work on the 26.04 kernels.

| Option | Consequence |
|---|---|
| A. Drop it on 26.04: `chrt`, `taskset` and the boot-time isolation stay | smallest; a script that calls `cset` fails there |
| B. Put a replacement in its place over cgroup v2 (for instance systemd's `AllowedCPUs` on a slice) | a new mechanism, with the use it must cover stated by the site |

## Decision

Accepted by the operator on 2026-12-06. What reading decides:

1. `ubuntu-26.04-server` is a product row of family `ubuntu`, beside 24.04. No profile row is
   chosen by release; a role that differs branches on the host's facts, as
   [os-is-a-declared-model-fact](os-is-a-declared-model-fact.md) has it.
2. On 26.04 `base` selects classic sudo (`sudo.ws`) before any role writes a sudoers file. One
   grant means the same on both releases, and a site's grant options are open, so rewriting the
   product's own files would not be enough. This lasts only as long as Ubuntu ships `sudo.ws`.
3. dracut stays; clevis comes as `clevis-dracut`.
4. Where the model gives a host a time source, `base`'s chrony drop-in says
   `authselectmode ignore`, which keeps 24.04's behaviour: the model's server counts without NTS.
5. SSSD's files belong to group `sssd` where that user exists, as the client key already does.
6. On 26.04 `nfs_tls` writes `/etc/tlshd/config`. For 24.04 nothing is built (the operator's
   direction); the page keeps stating the limit.
7. The `realtime` flavour is the archive's kernel, with no further source or subscription.
   `lowlatency` is not offered on 26.04 until a site asks for it.
8. A host moves by reinstall. The boot service serves one medium per Ubuntu release the site has
   an iso row for, and arming takes the host's.

`cset` is dropped on 26.04. In the operator's words: "Q3 A, cset goes on 26.04."

The seats get a record of their own before anything is built for them. The operator's direction,
a console session on Xorg from an X11 desktop of `universe`, GNOME if at all possible, decided by
a hand test, in their words: "Q2 C, with GNOME if at all possible: DCV needs X11 (the console
session on the real Xorg server). [...] The hand test on one workstation decides, as a script with
one log, once the 26.04 install is built."

## Consequences

### The build

In order, each a small unit. A guest of family `ubuntu` is bound for `lxc_container` and
`incus_container`, whose bootstrap maps only the Debian and RHEL families, today on 24.04 as well:
that is mended first, apart from this record.

| # | Unit | Done when |
|---|---|---|
| 1 | Catalogue: the OS row, `hwe` for 26.04, `lowlatency` by release; the fixture's own OS renamed; catalogue page | a fixture host of `ubuntu-26.04-server` loads and binds the `hwe` and `realtime` packages; `lowlatency` on it is refused |
| 2 | `base`: classic sudo, chrony's `authselectmode` | on a 26.04 guest `sudo` and `visudo` are classic and the converge's second run changes nothing |
| 3 | SSSD ownership in `ldap_client` and `identity_client` | a second converge of a 26.04 member reports no change and no restart |
| 4 | `syslog_client` forwards `sshd-session`; `smart_exporter` disables `smartmontools.service` | a login on 26.04 arrives at the aggregator; the daemon is off |
| 5 | `nfs_tls` path, the support table and README | hand check 4 passes |
| 6 | Install path: user-data and ISO builder for 26.04, `clevis-dracut` in `disk_encryption`, memtest86+ 8, one medium per release | a 26.04 VM installs and converges; hand check 1 passes |
| 7 | `realtime_tuning` without `cset` on 26.04 | a converge of a 26.04 realtime host succeeds and installs nothing that cannot work |
| 8 | Converge the non-seat hosts of the acceptance site on 26.04; mend what breaks, settle the "not known" rows, write the hand checks into the pages | each "not known" row outside the seats has a result |
| 9 | Seats: a record of their own before any build | the record is accepted |

### Durable criteria

Confirmed by the operator on 2026-12-06, in their words: "Q4: all four criteria durable."

- `a_model_time_source_counts_without_nts`: where the model gives a host a time source, the chrony
  configuration the product writes lets it be selected with no authenticated source reachable.
- `sudo_grants_mean_the_same_on_every_release`: every sudoers file the product writes is read by
  classic sudo on every release of the catalogue.
- `a_second_converge_changes_nothing` on a 26.04 directory member
  ([hand check](../linux.md#hand-check-a-second-converge-of-a-2604-directory-member)).
- `a_revoked_client_certificate_is_refused` by a 26.04 NFS server
  ([hand check](../storage.md#hand-check-a-2604-nfs-server-refuses-a-revoked-client-certificate)).

### Not verified

- No role was converged and no program of 26.04 ran on a 26.04 system.
- tlshd, sudo itself, `nfsdctl`, `audit-rules.service`, dracut with clevis, `cset`.
- Every row "not known" above.
- Ubuntu Pro's archive; DCV on any 26.04 host; the cloud provider's images.
- Third-party binaries on 26.04 beyond their repositories' signatures.

## Corrections

- 2026-12-06: decision 5 takes the `sssd` user's existence to mean that SSSD runs as it. The
  packages create that user also where SSSD runs as root (the `sssd-common` scripts of 24.04 and
  Debian 13), and 24.04's SSSD 2.9.4 refuses an `sssd.conf` that is not `root:root` 0600. The files
  therefore follow the release's SSSD and its unit, the client key with them
  ([the table](../linux.md#sssd-files-by-release)). Debian 13's unit, not read when this record
  was written, gives them back to `root:root`, group-readable.
- 2026-12-06, the tlshd section: the CRL that a 26.04 server reads is no longer the online
  signer's. The signer sits under the VPN CA and serves persons alone
  ([persons-vpn-certificates-have-a-ca-of-their-own](persons-vpn-certificates-have-a-ca-of-their-own.md)),
  so the list is the site CA's own, which the controller signs from the serials revoked in the
  site and the role writes as `x509.crl`; it covers every host certificate, the controller's
  included, and a host renews at a converge. The GnuTLS run above used a list signed by the
  signer's intermediate and its two results do not depend on who signs. "A CRL fetched from a
  running signer" is not the case any more: the hand check names the CRL the role writes. Read in
  ktls-utils 1.3.0 and GnuTLS 3.8.12: tlshd skips a configured CRL file that does not exist, without
  a word (a revoked certificate is then accepted), and fails every handshake on one it cannot
  parse; the role's unit refuses to start without the file.

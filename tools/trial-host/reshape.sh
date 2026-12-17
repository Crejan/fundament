#!/bin/sh
# Runs on the machine as root, after the installer's first boot: the shape of Debian's own cloud
# image, which is what a rented machine is made from. No ifupdown and no /etc/network/interfaces,
# the network by cloud-init through netplan and systemd-networkd, cloud-init present with its
# data from a NoCloud seed on the disk (the root key the provider injects is the seed's).
# The address is static, as a provider's order states it (QEMU's restricted network offers no
# gateway by DHCP anyway); the nameserver is an address with no route, so a lookup fails at
# once instead of hanging (iptables -L waits on reverse lookups): names are the proxy's business. The kernel is the cloud one (the generic one goes in the second pass, once the
# machine runs the cloud one: reshape-kernel.sh). The apt sources are Debian's cloud image's: one deb822 file over mirror lists.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get install -y cloud-init netplan.io systemd-resolved
seed=/var/lib/cloud/seed/nocloud
mkdir -p "$seed"
printf 'instance-id: $HOSTNAME-1\nlocal-hostname: $HOSTNAME\n' > "$seed/meta-data"
cat > "$seed/user-data" <<'DATA'
#cloud-config
disable_root: false
ssh_authorized_keys:
  - $KEY
DATA
cat > "$seed/network-config" <<'NET'
version: 2
ethernets:
  eth0:
    addresses: [10.0.2.15/24]
    mtu: 1500
    nameservers: {addresses: [192.0.2.53]}
    routes:
      - {to: default, via: 10.0.2.2, mtu: 1500}
      - {to: 192.0.2.53/32, type: unreachable}
NET
printf 'datasource_list: [ NoCloud ]\n' > /etc/cloud/cloud.cfg.d/90-trial-datasource.cfg
# A provider's image ships a file of its own in cloud.cfg.d that has cloud-init write /etc/hosts
# at every boot; it sorts after the names a role may choose for its file, and cloud-init merges
# the directory in the order of the names. The machine has it so that a role that does not
# outrank it stops here, as it does on a rented host, and not only there.
printf 'manage_etc_hosts: true\n' > /etc/cloud/cloud.cfg.d/image-manages-hosts.cfg
systemctl enable systemd-networkd systemd-resolved
apt-get purge -y ifupdown
rm -f /etc/network/interfaces
mkdir -p /etc/apt/mirrors
echo 'http://deb.debian.org/debian' > /etc/apt/mirrors/debian.list
echo 'http://deb.debian.org/debian-security' > /etc/apt/mirrors/debian-security.list
cat > /etc/apt/sources.list.d/debian.sources <<'SRC'
Types: deb deb-src
URIs: mirror+file:///etc/apt/mirrors/debian.list
Suites: trixie trixie-updates trixie-backports
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp

Types: deb deb-src
URIs: mirror+file:///etc/apt/mirrors/debian-security.list
Suites: trixie-security
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.pgp
SRC
printf '# See /etc/apt/sources.list.d/debian.sources\n' > /etc/apt/sources.list
apt-get update
apt-get install -y linux-image-cloud-amd64
# pveam ignores the environment's proxy and reads http_proxy from the datacenter's file, which pmxcfs
# serves only once Proxmox runs: this unit writes it when pve-cluster is up, so a run needs no step.
cat > /etc/systemd/system/trial-datacenter-proxy.service <<'UNIT'
[Unit]
Description=Trial machine: the egress proxy in the datacenter file for pveam
After=pve-cluster.service
StartLimitIntervalSec=0

[Service]
Type=oneshot
# pve-cluster is up before pmxcfs serves /etc/pve/local: the start waits for it, and writes nothing
# where it never comes (a file in the bare directory under the mount keeps pmxcfs from mounting).
# A node whose skeleton a rerun makes only later has /etc/pve/local late: the unit tries again.
Restart=on-failure
RestartSec=10
ExecStart=/bin/sh -c 'for i in $(seq 60); do [ -d /etc/pve/local ] && break; sleep 1; done; [ -d /etc/pve/local ] || exit 1; grep -q "^http_proxy:" /etc/pve/datacenter.cfg 2>/dev/null || echo "http_proxy: http://10.0.2.100:3128" >> /etc/pve/datacenter.cfg'

[Install]
WantedBy=pve-cluster.service
UNIT
systemctl enable trial-datacenter-proxy.service
cloud-init clean --logs

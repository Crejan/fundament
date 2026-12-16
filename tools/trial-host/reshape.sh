#!/bin/sh
# Runs on the machine as root, after the installer's first boot: the shape of Debian's own cloud
# image, which is what a rented machine is made from. No ifupdown and no /etc/network/interfaces,
# the network by cloud-init through netplan and systemd-networkd, cloud-init present with its
# data from a NoCloud seed on the disk (the root key the provider injects is the seed's).
# The nameserver is an address nobody answers: names are the proxy's business. QEMU's restricted
# network offers no gateway by DHCP, so the route to its gateway address is stated.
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
    dhcp4: true
    dhcp4-overrides: {use-dns: false}
    nameservers: {addresses: [192.0.2.53]}
    routes: [{to: default, via: 10.0.2.2}]
NET
printf 'datasource_list: [ NoCloud ]\n' > /etc/cloud/cloud.cfg.d/90-trial-datasource.cfg
systemctl enable systemd-networkd systemd-resolved
apt-get purge -y ifupdown
rm -f /etc/network/interfaces
cloud-init clean --logs

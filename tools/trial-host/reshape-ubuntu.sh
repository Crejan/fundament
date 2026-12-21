#!/bin/sh
# Runs on the machine as root after the cloud image's first boot. Ubuntu's own image is already
# what a provider ships (cloud-init, netplan, systemd-networkd and systemd-resolved, its own
# apt sources and kernel): nothing of it is changed. What a provider's data adds and the seed
# of the first boot cannot (cloud-init reads cloud.cfg.d before it runs), the machine gets here:
# the file that has cloud-init manage /etc/hosts, as on a rented host. Then the first boot is
# done again from the seed, so the snapshot `fresh` is a machine that booted with it.
set -eu
# Status 2 is a recoverable warning: the first boot cannot rename an interface that is up, the
# next boot (below) names it by the netplan file.
cloud-init status --wait || [ $? -eq 2 ]
printf 'manage_etc_hosts: true\n' > /etc/cloud/cloud.cfg.d/image-manages-hosts.cfg
cloud-init clean --logs

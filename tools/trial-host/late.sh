#!/bin/sh
# Runs in the installer after the system is on /target: the root key, the proxy for what
# the play fetches later, a serial console so the machine can be read without a screen, and
# eth0 as the interface's name, which is the name a rented machine's model states.
set -e
mkdir -p /target/root/.ssh
echo '$KEY' > /target/root/.ssh/authorized_keys
chmod 700 /target/root/.ssh
chmod 600 /target/root/.ssh/authorized_keys
for var in http_proxy https_proxy HTTP_PROXY HTTPS_PROXY; do
    echo "$$var=http://$PROXY/" >> /target/etc/environment
done
echo 'no_proxy=localhost,127.0.0.1' >> /target/etc/environment
printf 'Acquire::http::Proxy "http://%s/";\nAcquire::https::Proxy "http://%s/";\n' \
    '$PROXY' '$PROXY' > /target/etc/apt/apt.conf.d/90trial-proxy
sed -i 's/^GRUB_CMDLINE_LINUX=.*/GRUB_CMDLINE_LINUX="net.ifnames=0 console=tty0 console=ttyS0,115200n8"/' \
    /target/etc/default/grub
in-target update-grub

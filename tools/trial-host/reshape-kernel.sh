#!/bin/sh
# Second pass of the reshape, on the cloud kernel: Debian's cloud image carries no generic kernel.
set -eu
export DEBIAN_FRONTEND=noninteractive
case "$(uname -r)" in
    *-cloud-amd64) ;;
    *) echo "reshape-kernel: the machine does not run the cloud kernel: $(uname -r)" >&2; exit 1 ;;
esac
generic=$(dpkg-query -W -f='${binary:Package}\n' 'linux-image-*' | grep -v -e cloud -e unsigned || true)
[ -z "$generic" ] || apt-get purge -y $generic
update-grub

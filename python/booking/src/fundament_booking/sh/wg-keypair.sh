#!/bin/bash
# Ensure the node's WireGuard keypair and print the public key.
#
# Run on a booked node by the booking service, piped to `bash -s`. The private
# key is born here and never travels; an existing one is reused, so a retry
# cannot invalidate a peer entry the license VM already holds.
set -euo pipefail
umask 077
install -d -m0700 /etc/cloud-node
[ -s /etc/cloud-node/wg.privkey ] || wg genkey >/etc/cloud-node/wg.privkey
wg pubkey </etc/cloud-node/wg.privkey

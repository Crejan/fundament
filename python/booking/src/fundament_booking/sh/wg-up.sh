#!/bin/bash
# Bring the licensing tunnel up and prove it carries traffic.
#
# Run on a booked node by the booking service, piped to `bash -s`, after the
# caller has written /etc/wireguard/wg0.conf and set LICENSE_IP and NODE_IP.
# The conf is overwritten wholesale, including any legacy gateway-spoke one:
# there is one tunnel with one peer, the license VM.
#
# On failure this reports WHICH step failed and the WireGuard and routing
# state, so a stranded booking says why instead of "no output".
set -uo pipefail

: "${LICENSE_IP:?LICENSE_IP is not set}"
: "${NODE_IP:?NODE_IP is not set}"

systemctl enable wg-quick@wg0 >/dev/null 2>&1 || true
if ! systemctl restart wg-quick@wg0 2>&1; then
  echo "wg-quick@wg0 did not start:"
  systemctl --no-pager -l status wg-quick@wg0 2>&1 | tail -n 20
  exit 1
fi

# Prove the tunnel by the WireGuard HANDSHAKE, not by ICMP: a ping can be
# firewalled while the tunnel and RLM's TCP ports are fine. Nudge a handshake
# with one packet (result ignored), then confirm it actually completed.
ping -c1 -W2 "$LICENSE_IP" >/dev/null 2>&1 || true
sleep 2
hs=$(wg show wg0 latest-handshakes 2>/dev/null | awk 'NR==1{print $2+0}')
if [ "${hs:-0}" -eq 0 ]; then
  echo "no WireGuard handshake with the license VM (check endpoint/pubkey/reachability):"
  wg show 2>&1 || true
  ip route get "$LICENSE_IP" 2>&1 || true
  exit 1
fi
echo "license tunnel up as $NODE_IP (handshake ok)"

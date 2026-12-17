#!/bin/sh
# Runs once as root at the instance's first boot. The key it places was made for this one instance
# by the controller and is trusted only until the first converge installs the host's own key; it
# is worth nothing after that. The script removes every copy of itself and of the key it can reach.
set -eu
umask 077
keys=/etc/ssh
rm -f -- "$keys"/ssh_host_*_key "$keys"/ssh_host_*_key.pub
cat > "$keys/ssh_host_ed25519_key" <<'THROWAWAY_KEY_END'
@THROWAWAY_KEY@
THROWAWAY_KEY_END
chmod 0600 "$keys/ssh_host_ed25519_key"
ssh-keygen -y -f "$keys/ssh_host_ed25519_key" > "$keys/ssh_host_ed25519_key.pub"
chmod 0644 "$keys/ssh_host_ed25519_key.pub"
systemctl restart ssh.service || systemctl restart sshd.service

# One line of the key's body finds every plain copy; the script itself and the provider's copy of
# the first boot's user data are among them where the image keeps one.
marker=$(sed -n 2p "$keys/ssh_host_ed25519_key")
rm -f -- "$0"
find /var/lib/cloud /run/cloud-init /var/tmp /tmp /root /home /usr/local \
    -xdev -type f -exec grep -lF -- "$marker" {} + 2>/dev/null | while read -r copy; do
  rm -f -- "$copy"
done
exit 0

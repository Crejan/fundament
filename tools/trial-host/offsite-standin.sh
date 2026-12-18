#!/bin/sh
# Runs as root on the trial machine (`trial_host.py ssh sh -s < offsite-standin.sh KEYLINE`): a
# stand-in for an off-site provider's sftp account. A second sshd in a network namespace of its own,
# so that it listens on port 22 at 10.99.0.2 as the provider does, sftp only, one chrooted account
# `chat` (the account the site's repository names), a host key of its own.
# The site's trial copy states host 10.99.0.2 and, for the repository, the `known_hosts` line this
# prints; KEYLINE (argument 1) is the repository key's public half, which the provider would hold.
set -eu
KEYLINE=${1:?the repository key public half}
ACCOUNT=chat
getent passwd "$ACCOUNT" >/dev/null ||
    useradd --system --home-dir "/srv/standin/$ACCOUNT" --no-create-home --shell /usr/sbin/nologin "$ACCOUNT"
# `*`, not the locked `!`: sshd refuses a locked account before it looks at the key.
usermod -p '*' "$ACCOUNT"
install -d -m 0755 /srv/standin "/srv/standin/$ACCOUNT" /etc/ssh/standin /etc/ssh/standin/keys
install -d -m 0755 -o "$ACCOUNT" -g "$ACCOUNT" "/srv/standin/$ACCOUNT/$ACCOUNT"
[ -f /etc/ssh/standin/ssh_host_ed25519_key ] ||
    ssh-keygen -q -t ed25519 -N '' -f /etc/ssh/standin/ssh_host_ed25519_key
# sshd reads the file as the account: the directory must be readable by it.
printf '%s\n' "$KEYLINE" > "/etc/ssh/standin/keys/$ACCOUNT"
chmod 0644 "/etc/ssh/standin/keys/$ACCOUNT"
cat > /etc/ssh/standin/sshd_config <<CFG
Port 22
ListenAddress 10.99.0.2
HostKey /etc/ssh/standin/ssh_host_ed25519_key
PidFile /run/sshd-standin.pid
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
AllowUsers $ACCOUNT
AuthorizedKeysFile /etc/ssh/standin/keys/%u
Subsystem sftp internal-sftp
Match User $ACCOUNT
    ChrootDirectory /srv/standin/$ACCOUNT
    ForceCommand internal-sftp
    AllowTcpForwarding no
    X11Forwarding no
CFG
cat > /usr/local/sbin/standin-net <<'NET'
#!/bin/sh
set -eu
ip netns list | grep -q '^standin' || ip netns add standin
ip link show veth-host >/dev/null 2>&1 || ip link add veth-host type veth peer name veth-stand
ip link set veth-stand netns standin 2>/dev/null || true
ip addr show dev veth-host | grep -q 10.99.0.1 || ip addr add 10.99.0.1/30 dev veth-host
ip link set veth-host up
ip -n standin addr show dev veth-stand | grep -q 10.99.0.2 || ip -n standin addr add 10.99.0.2/30 dev veth-stand
ip -n standin link set veth-stand up
ip -n standin link set lo up
NET
chmod 0755 /usr/local/sbin/standin-net
cat > /etc/systemd/system/sshd-standin.service <<'UNIT'
[Unit]
Description=Off-site backup stand-in (trial only)
After=network.target
[Service]
ExecStartPre=/usr/local/sbin/standin-net
ExecStart=/usr/sbin/ip netns exec standin /usr/sbin/sshd -D -e -f /etc/ssh/standin/sshd_config
[Install]
WantedBy=multi-user.target
UNIT
mkdir -p /run/sshd
/usr/sbin/sshd -t -f /etc/ssh/standin/sshd_config
systemctl daemon-reload
systemctl enable sshd-standin >/dev/null 2>&1
systemctl restart sshd-standin
echo "10.99.0.2 $(cut -d' ' -f1,2 /etc/ssh/standin/ssh_host_ed25519_key.pub)"

#!/bin/sh
# The hosted directory's LDAP face, inside one container of the trial machine: Debian's slapd (an
# established server, not our own code) serves the tree `directory_standin.py ldif` rendered, on
# the container's loopback over TLS, and the provider's server name resolves to it there. The
# container's own directory client (sssd) then asks it as it would ask the provider.
#
#   sh ldap-standin.sh DIR BASE_DN NAME
#
# DIR holds tree.ldif, trial.schema, ca.pem, leaf.pem and leaf.key (what `directory_standin.py`
# made); NAME is the server name the model's `uri` states. Run it as root in the container, with
# the container's apt reaching the archive (`trial_host.py guest-proxy`). Idempotent: a second run
# loads the tree again and restarts the server.
set -eu
dir=$1
base=$2
name=$3
conf=/etc/trial-ldap
data=/var/lib/trial-ldap

export DEBIAN_FRONTEND=noninteractive
dpkg -s slapd >/dev/null 2>&1 || { apt-get update -q && apt-get install -y --no-install-recommends slapd ldap-utils ca-certificates; }
# The package starts its own instance on the default sockets; this one is a second, so the
# packaged one stays stopped and cannot answer for the provider.
systemctl disable --now slapd >/dev/null 2>&1 || true

mkdir -p "$conf" "$data"
cp "$dir/tree.ldif" "$dir/trial.schema" "$dir/ca.pem" "$dir/leaf.pem" "$dir/leaf.key" "$conf/"
# The provider takes a client certificate as the credential (SASL EXTERNAL). The trial's clients are
# throwaway self-signed certificates the role already placed, so each one is a trust anchor here.
cat "$conf/ca.pem" /etc/sssd/ldap/client.crt > "$conf/clients.pem" 2>/dev/null || cp "$conf/ca.pem" "$conf/clients.pem"
cat > "$conf/slapd.conf" <<EOF
include /etc/ldap/schema/core.schema
include /etc/ldap/schema/cosine.schema
include /etc/ldap/schema/nis.schema
include /etc/ldap/schema/inetorgperson.schema
include $conf/trial.schema
modulepath /usr/lib/ldap
moduleload back_mdb
TLSCACertificateFile $conf/clients.pem
TLSVerifyClient try
TLSCertificateFile $conf/leaf.pem
TLSCertificateKeyFile $conf/leaf.key
database mdb
suffix "$base"
directory $data
# The stand-in answers every client, with or without a certificate, and says nothing about who it is.
access to * by * read
EOF
# Like the provider's server, offer the client certificate as the one SASL mechanism: ldapsearch -Q
# takes the first it is offered, and GSSAPI would be tried first with no ticket.
mkdir -p /etc/ldap/sasl2
echo "mech_list: EXTERNAL" > /etc/ldap/sasl2/slapd.conf
chown -R openldap:openldap "$data" "$conf"
chmod 0640 "$conf/leaf.key"

systemctl stop trial-ldap >/dev/null 2>&1 || true
rm -rf "${data:?}"/*
su -s /bin/sh openldap -c "slapadd -f $conf/slapd.conf -l $conf/tree.ldif" >/dev/null
cat > /etc/systemd/system/trial-ldap.service <<EOF
[Unit]
Description=The trial's stand-in for the hosted directory (slapd on the loopback)
After=network.target

[Service]
RuntimeDirectory=trial-ldap
ExecStart=/usr/sbin/slapd -d 0 -f $conf/slapd.conf -h ldaps://127.0.0.1:636/ -u openldap -g openldap

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now trial-ldap >/dev/null 2>&1

# The provider's name resolves to the loopback here, and the trial's CA is a root of this container
# only: the client verifies the server as it does the provider's.
grep -qE "^127\.0\.0\.1[[:space:]].*[[:space:]]$name( |\$)" /etc/hosts || echo "127.0.0.1 $name" >> /etc/hosts
cp "$conf/ca.pem" /usr/local/share/ca-certificates/trial-directory.crt
update-ca-certificates >/dev/null
echo "ldap-standin: $name answers on 127.0.0.1:636 for $base"

"""The listener check of a cloud hub fails on what listens beyond the public set."""

from __future__ import annotations

from fundament_host.listeners import offenders, parse, public_ports

SS = """\
udp UNCONN 0 0 0.0.0.0%eth0:68 0.0.0.0:* users:(("systemd-network",pid=410,fd=18))
udp UNCONN 0 0 0.0.0.0:51820 0.0.0.0:*
tcp LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=701,fd=3))
tcp LISTEN 0 4096 198.51.100.65:8006 0.0.0.0:* users:(("pveproxy",pid=900,fd=6))
tcp LISTEN 0 100 127.0.0.1:25 0.0.0.0:* users:(("master",pid=800,fd=13))
tcp LISTEN 0 4096 0.0.0.0:111 0.0.0.0:* users:(("rpcbind",pid=1,fd=4))
tcp LISTEN 0 100 [::]:25 [::]:* users:(("master",pid=800,fd=14))
tcp LISTEN 0 4096 [::1]:85 [::]:* users:(("pvedaemon",pid=860,fd=6))
"""


def test_a_listener_on_a_public_address_outside_the_public_set_fails_the_check():
    """A wildcard bind of a port the model does not make public, here rpcbind and postfix on
    the IPv6 wildcard, is named; the tunnel address, loopback and the public ports pass."""
    found = offenders(parse(SS), {"198.51.100.65"}, public_ports(
        ["tcp/22", "udp/51820", "udp/68", "udp/546"]))
    assert [str(item) for item in found] == [
        "tcp/111 on the wildcard (rpcbind)", "tcp/25 on the wildcard (master)"]

"""a_persons_login_on_a_host_does_not_follow_their_address: the SSSD configuration the
ldap_client role writes reads the login from the attribute that carries the POSIX username, not
from the one that follows the primary address (Google's Secure LDAP schema, read 2026-12-18:
`uid` is the username portion of the email address, `posixUid` the POSIX username)."""

from __future__ import annotations

import re
from pathlib import Path

import jinja2

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/ldap_client"


def test_a_persons_login_on_a_host_does_not_follow_their_address():
    template = jinja2.Environment(undefined=jinja2.StrictUndefined).from_string(
        (ROLE / "templates/sssd.conf.j2").read_text())
    names = {"ldap_client_domain": "example.org", "ldap_client_access_groups": ["team"],
             "ldap_client_uri": "ldaps://ldap.example.org", "ldap_client_search_base": "dc=x",
             "ldap_client_user_base": "ou=Users,dc=x", "ldap_client_group_base": "ou=Groups,dc=x",
             "ldap_client_cacert": "/etc/ssl/ca.pem", "ldap_client_min_id": 2000,
             "ldap_client_max_id": 59999, "ldap_client_cache_timeout": 600,
             "ldap_client_offline_days": 30, "ldap_client_infopipe_readers": []}
    conf = template.render(**names)
    assert re.findall(r"(?m)^ldap_user_name = (\S+)$", conf) == ["posixUid"]
    assert "ldap_user_name = uid" not in conf

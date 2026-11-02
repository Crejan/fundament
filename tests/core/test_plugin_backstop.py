"""The inventory plugin's backstop on a hand-built Inventory.
Nothing the projection did not record reaches Ansible: every `_` key, every magic name,
every unrecorded ansible_* (become passwords included), a loopback or unspecified
address, a host named like the implicit localhost. The guiding review's `r-plugin`
reproduction is the first test.
"""

from __future__ import annotations

import pytest

from fundament_model.inventory import Inventory


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


def through(hosts: dict, lookups: dict | None = None) -> list:
    from ansible_collections.fundament.core.plugins.inventory.site import host_variables

    inv = Inventory(hosts=hosts, groups={}, all_vars={}, unreachable={}, lookups=lookups or {})
    return list(host_variables(inv))


def refused(key: str, value: object, match: str) -> None:
    from ansible.errors import AnsibleParserError

    with pytest.raises(AnsibleParserError, match=match):
        through({"h1": {key: value}})


@pytest.mark.parametrize(("key", "value", "reason"), [
    ("ansible_ssh_common_args", "-o ProxyCommand=touch /tmp/x",
     "the projection writes no such connection variable"),
    ("ansible_python_interpreter", "/tmp/evil",
     "the projection writes no such connection variable"),
    ("ansible_become_password", "plain-not-recorded",
     "only as the lookup the projection recorded"),
    ("_ansible_ansiballz_debugpy_config", {"host": "192.0.2.9", "port": 5678},
     "a leading _ names an Ansible internal variable"),
    ("_ansible_coverage_remote_output", "/tmp/cov",
     "a leading _ names an Ansible internal variable"),
    ("ansible_host", "fe80::1%en0", "is a loopback, unspecified, link-local or multicast"),
])
def test_r_plugin_every_case_is_refused(key, value, reason):
    refused(key, value, reason)


def test_what_the_projection_writes_passes():
    out = through({"h1": {"ansible_host": "192.0.2.10", "ansible_user": "root",
                          "ansible_become": True, "ansible_become_method": "sudo",
                          "fundament_host": "h1", "host_kit_uv_bin": "/usr/local/bin/uv"}})
    assert len(out) == 6



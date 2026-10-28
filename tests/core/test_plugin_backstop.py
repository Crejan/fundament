"""Decision 48, rulings 2 and 4: the inventory plugin's backstop on a hand-built Inventory.
Nothing the projection did not record reaches Ansible: every `_` key, every magic name,
every unrecorded ansible_* (become passwords included), a loopback or unspecified
address, a host named like the implicit localhost. The guiding review's `r-plugin`
reproduction is the first test.
"""

from __future__ import annotations

import pytest

from fundament_model.inventory import RESERVED_HOSTS, Inventory, lookup_expression
from fundament_model.rolespecs import MAGIC

BECOME = "host/h1/become-password"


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


def test_an_unrecorded_become_password_is_refused_even_in_the_lookup_shape():
    refused("ansible_become_password", lookup_expression(BECOME),
            "only as the lookup the projection recorded")


def test_the_recorded_become_password_is_the_one_trusted_value():
    from ansible.template import is_trusted_as_template

    out = through({"h1": {"ansible_become_password": lookup_expression(BECOME),
                          "host_kit_uv_bin": lookup_expression(BECOME)}},
                  {"h1": {"ansible_become_password": BECOME}})
    trusted = {k for _h, k, v in out if is_trusted_as_template(v)}
    assert trusted == {"ansible_become_password"}


@pytest.mark.parametrize("key", ["_x", "_ansible_no_log", "__class__", "_"])
def test_every_leading_underscore_key_is_refused(key):
    refused(key, "x", "a leading _ names an Ansible internal variable")


@pytest.mark.parametrize("key", sorted(MAGIC))
def test_every_magic_name_is_refused(key):
    refused(key, "x", "a magic variable is Ansible's")


@pytest.mark.parametrize("address", ["127.0.0.1", "127.0.1.1", "::1", "0.0.0.0", "::",
                                     "169.254.0.1", "fe80::1"])
def test_a_loopback_or_unspecified_address_is_refused(address):
    refused("ansible_host", address, "loopback, unspecified, link-local or multicast")


@pytest.mark.parametrize("name", sorted(RESERVED_HOSTS))
def test_a_host_named_like_the_controller_is_refused(name):
    from ansible.errors import AnsibleParserError

    with pytest.raises(AnsibleParserError, match="a name Ansible reads as the controller"):
        through({name: {"ansible_host": "192.0.2.10"}})


def test_the_reserved_names_cover_ansibles_localhost():
    from ansible import constants as C

    assert set(C.LOCALHOST) <= RESERVED_HOSTS


def test_what_the_projection_writes_passes():
    out = through({"h1": {"ansible_host": "192.0.2.10", "ansible_user": "root",
                          "ansible_become": True, "ansible_become_method": "sudo",
                          "fundament_host": "h1", "host_kit_uv_bin": "/usr/local/bin/uv"}})
    assert len(out) == 6


def test_the_plugin_refuses_before_it_adds_a_host():
    import inspect

    from ansible_collections.fundament.core.plugins.inventory import site

    source = inspect.getsource(site.InventoryModule.parse)
    assert source.index("list(host_variables(inv))") < source.index("add_host")

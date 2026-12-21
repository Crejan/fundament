"""One port per off-site provider: every connection the product makes to it, a Mac's included,
uses it."""

from __future__ import annotations

import pytest

from fundament_model import ModelError
from fundament_model.backup_plan import settings
from fundament_model.bindings import bind_backup
from fundament_model.mac_backup import target

HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIqI4910CfGV/VLbLTy6XXLKZwm/HZQSG/N0iAG0D29c"


def _provider_at(copy, port: int | None):
    """example-two with its zfs-host provider at `port`, a quota probe and carol's Mac backed up
    there."""
    stated = f"    port: {port}\n" if port else ""
    copy.replace("site.yml", "    admin_login: admin\n", f"""    admin_login: admin
{stated}    telemetry_command: zfs-telemetry
    person_backups:
      account: "mac-{{login}}"
      path: restic
      host_key: "{HOST_KEY}"
      fresh_within_hours: 72
      stale_after_hours: 168
""")
    copy.replace("persons.yml", "  login: key+password\n  root: true\n",
                 "  login: key+password\n  root: true\n  mac_backup: {}\n")


@pytest.mark.parametrize("port, expected", [(2222, 2222), (None, 22)])
def test_every_connection_to_an_offsite_provider_uses_the_providers_port(
        copy_two, port, expected):
    _provider_at(copy_two, port)
    site = copy_two.load()
    command = settings(site, "hv1", "/m", True)["backups"]["family"]["sftp_command"]
    assert (" -p 2222 " in command) is (port == 2222) and "-p 22 " not in command
    assert bind_backup(site, "hv1")["backup_quota"]["port"] == expected
    assert target(site, site.persons["carol"])["port"] == expected


def test_the_person_block_states_no_port_of_its_own(copy_two):
    _provider_at(copy_two, 2222)
    copy_two.replace("site.yml", "      path: restic\n", "      path: restic\n      port: 23\n")
    with pytest.raises(ModelError, match="port is the provider's own `port`"):
        copy_two.load()

"""What the node is told to mount.

The plan is the only thing a booted node consults, so these pin its two halves:
the block lines the runner matches against disk serials, and the NFS lines it
mounts. The share source is parsed out of the API's mount command rather than
executed, which is the part worth a test - a command we cannot read must leave
no line behind, not a mount attempt built from a guess.
"""

from __future__ import annotations

import base64

import pytest

from fundament_booking.model import MountIntent
from fundament_booking.shell import installer, share_mount


def _file(script: str, name: str) -> str:
    """The body the installer writes to /var/lib/fundament-booking/<name>."""
    head = f"base64 -d >/var/lib/fundament-booking/{name}.new <<'FUNDAMENTB64'\n"
    blob = script.split(head)[1].split("\nFUNDAMENTB64")[0]
    return base64.b64decode(blob).decode()


@pytest.mark.parametrize("command, source, options", [
    ("mount -t nfs 10.1.2.3:/exports/share1 /mnt/share1",
     "10.1.2.3:/exports/share1", ""),
    ("sudo mount -t nfs -o nfsvers=4.1,nolock nfs-fin01.verda.net:/exp /mnt/x",
     "nfs-fin01.verda.net:/exp", "nfsvers=4.1,nolock"),
    ("mount -onfsvers=4 10.1.2.3:/exp /mnt/x", "10.1.2.3:/exp", "nfsvers=4"),
    ("", "", ""),
    ("please mount the share by hand", "", ""),
    ("mount -t nfs https://portal.example/share /mnt/x", "", ""),
])
def test_share_mount_reads_only_what_it_understands(command, source, options):
    assert share_mount(command) == (source, options)


def test_installer_writes_both_plans():
    plan = [
        MountIntent(kind="volume", target_id="vol-1", mount_point="/home/alice"),
        MountIntent(kind="share", target_id="vol-2", mount_point="/mnt/data",
                    export_path="/exports/data",
                    mount_command="mount -t nfs -o nfsvers=4 "
                                  "10.1.2.3:/exports/data /mnt/data"),
    ]
    script = installer("alice", "j1", "#!/bin/bash\n", plan)
    assert _file(script, "volumes") == "vol-1\t/home/alice\n"
    assert _file(script, "shares") == \
        "10.1.2.3:/exports/data\t/mnt/data\tnfsvers=4\n"


def test_installer_skips_a_share_whose_mount_command_does_not_parse():
    plan = [MountIntent(kind="share", target_id="vol-2", mount_point="/mnt/x",
                        export_path="/exports/x", mount_command="ask an admin")]
    script = installer("alice", "j1", "#!/bin/bash\n", plan)
    assert _file(script, "shares") == ""

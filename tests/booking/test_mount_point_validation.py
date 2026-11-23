"""What a volume's mount_point may say.

The validator exists to keep two things working: the flat layout under
/mnt/, and the TAB-delimited, newline-terminated plan file the node runner
reads. So it rejects only what would break one of those - a nested path, the
plan's own separators, a bare "." or "..", the overlong name - and accepts
everything else, hyphens and spaces included.
"""

from __future__ import annotations

import pytest

from fundament_booking.errors import RequestError
from fundament_booking.request import load_request

BASE = '''
[[hardware]]
type = "CPU.4V.16G"

[[volumes]]
name = "vol"
mount_point = "{mp}"
'''


@pytest.mark.parametrize("mp", [
    "/mnt/maria-datasets",    # a hyphen is just a character now
    "/mnt/my project",        # a space survives the runner's read and quoting
    "/mnt/scratch_ml",        # underscore still works
    "/mnt/" + "a" * 64,       # exactly the 64-char cap
])
def test_accepted_flat_mount_points(mp):
    req = load_request(BASE.format(mp=mp))
    assert req.volumes[0].mount_point == mp


@pytest.mark.parametrize("mp", [
    "/mnt/a/b",           # a second / turns a flat name into a nested path
    "/mnt/.",             # a bare . is not a name
    "/mnt/..",            # a bare .. is not a name
    "/mnt/" + "a" * 65,   # over the 64-char cap
])
def test_rejected_flat_mount_points(mp):
    with pytest.raises(RequestError):
        load_request(BASE.format(mp=mp))


def test_tab_in_mount_point_rejected():
    # A real TAB (via the TOML \t escape) would shift the plan's fields.
    with pytest.raises(RequestError):
        load_request(BASE.format(mp="/mnt/foo\\tbar"))


def test_newline_in_mount_point_rejected():
    # A real newline (via the TOML \n escape) would split the plan into an
    # extra, malformed line.
    with pytest.raises(RequestError):
        load_request(BASE.format(mp="/mnt/foo\\nbar"))

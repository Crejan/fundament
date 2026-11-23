"""`job toml`: the default mount point a bare reference gets.

The owner's home volume - `home` or `home-<anything>` after the `<owner>-`
prefix, or typed bare - mounts at /home/<owner>; everything else lands flat
under /mnt; an explicit NAME:MOUNT is taken as given; a share is never a home.
The skeleton must also stay a valid, submittable request.
"""

from __future__ import annotations

import tomllib

import pytest

from fundament_booking.request import request_skeleton


def _mounts(text: str, block: str) -> dict[str, str]:
    doc = tomllib.loads(text)
    return {e.get("name") or e.get("id"): e["mount_point"] for e in doc.get(block, [])}


@pytest.mark.parametrize("ref, expected", [
    ("home", "/home/maria"),
    ("maria-home", "/home/maria"),
    ("maria-home-2", "/home/maria"),
    ("home-old", "/home/maria"),
    ("scratch", "/mnt/scratch"),
    ("maria-scratch-ml", "/mnt/maria-scratch-ml"),
    ("homework", "/mnt/homework"),
])
def test_volume_default_mount_point(ref, expected):
    text = request_skeleton(vol=[ref], owner="maria")
    assert _mounts(text, "volumes") == {ref: expected}


def test_explicit_mount_point_wins():
    text = request_skeleton(vol=["home:/mnt/backup"], owner="maria")
    assert _mounts(text, "volumes") == {"home": "/mnt/backup"}


def test_a_share_is_never_a_home():
    text = request_skeleton(share=["maria-home"], owner="maria")
    assert _mounts(text, "shares") == {"maria-home": "/mnt/maria-home"}


def test_without_an_owner_the_prefix_still_names_the_home():
    text = request_skeleton(vol=["maria-home", "home"])
    assert _mounts(text, "volumes") == {"maria-home": "/home/maria",
                                        "home": "/mnt/home"}

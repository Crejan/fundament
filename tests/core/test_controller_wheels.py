"""controller_wheels: what a site pins is what is installed, and only from where it says."""

from __future__ import annotations

import hashlib

import pytest


@pytest.fixture(scope="module")
def plugin():
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.action import controller_wheels

    return controller_wheels


def test_a_wheel_is_taken_only_as_pinned(plugin, tmp_path):
    wheel = tmp_path / "binding-0-py3-none-any.whl"
    wheel.write_bytes(b"wheel")
    pin = hashlib.sha256(b"wheel").hexdigest()
    assert plugin.release_wheel({"path": str(wheel), "sha256": pin}) == (wheel.name, b"wheel")
    for release, why in (
            ({"path": str(wheel), "sha256": "0" * 64}, "the release pins"),
            ({"url": "http://example.org/binding-0-py3-none-any.whl", "sha256": pin}, "https"),
            ({"path": str(wheel), "url": "https://example.org/a.whl", "sha256": pin},
             "exactly one"),
            ({"url": "https://example.org/a%2F..%2Fbinding.tar", "sha256": pin}, "no wheel")):
        with pytest.raises(ValueError, match=why):
            plugin.release_wheel(release)

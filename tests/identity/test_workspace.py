"""google-sso: the uid a hosted directory hands out next (module_utils/workspace.py)."""

import pytest
from ansible_collections.fundament.identity.plugins.module_utils.workspace import next_uid


def test_the_next_uid_follows_the_highest_and_never_reuses_a_retired_one():
    assert next_uid(set(), 10000, 10010, []) == 10000
    assert next_uid({10000, 10003, 99999}, 10000, 10010, [10004]) == 10005


def test_a_full_range_is_refused():
    with pytest.raises(ValueError, match="is full"):
        next_uid({10010}, 10000, 10010, [])

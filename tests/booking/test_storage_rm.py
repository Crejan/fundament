"""Storage names, who owns them, and their removal.

`create` names a user's storage `<owner>-<name>`, the form every ownership rule
reads (`_mine`); root's is named as given. A bare name means the caller's own
volume wherever a name is accepted, a plain name is reached only with -p or, for
reading (mount plan, cp source), as a fallback. `rm` and `mv` touch only what
carries the caller's prefix unless the caller is root, so a user cannot remove
the lab's dataset by naming it.

`rm` goes to the trash by default, `-f` deletes for good and reaches into the
trash. The fake account keeps a trash, so the tests assert where a volume ends
up, not which SDK call was made.
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest
from booking_fakes import FakeVerda

from fundament_booking import accounts
from fundament_booking.client import VerdaError, resolve_named
from fundament_booking.errors import RequestError
from fundament_booking.model import UserRecord
from fundament_booking.storageops import StorageOps

UID = 10001
ROOT = 0


@pytest.fixture
def ops():
    accounts.USERS.clear()
    accounts.USERS["maria"] = UserRecord(uid=UID, gid=9000, gecos="Maria",
                                         pubkeys=[])
    verda = FakeVerda()
    verda.add_volume("maria-home", region="FIN-01")
    verda.add_volume("datasets", region="FIN-01")
    svc = SimpleNamespace(lock=threading.Lock(), require_cache=lambda: None,
                          volumes=verda.volumes(), client=verda,
                          state=SimpleNamespace(moves=[]),
                          catalog=SimpleNamespace(locations={"FIN-01", "FIN-02"}))
    return StorageOps(svc), verda, svc


def _names(volumes):
    return sorted(v.name for v in volumes)


# --- naming -----------------------------------------------------------------

def test_create_prefixes_the_owner(ops):
    storage, _, _ = ops
    created = storage.op_vol_create(UID, {"name": "scratch", "size": 10,
                                          "region": "FIN-01"})["volume"]
    assert created["name"] == "maria-scratch"


def test_create_keeps_an_already_prefixed_name(ops):
    storage, _, _ = ops
    created = storage.op_vol_create(UID, {"name": "maria-scratch", "size": 10,
                                          "region": "FIN-01"})["volume"]
    assert created["name"] == "maria-scratch"


def test_a_user_cannot_create_plain_name_storage(ops):
    storage, verda, _ = ops
    with pytest.raises(RequestError):
        storage.op_share_create(UID, {"name": "shared", "size": 10,
                                      "region": "FIN-01", "plain_name": True})
    assert "shared" not in _names(verda.volumes())


def test_root_creates_plain_names_as_given(ops):
    storage, _, _ = ops
    created = storage.op_share_create(ROOT, {"name": "shared", "size": 10,
                                             "region": "FIN-01"})["volume"]
    assert created["name"] == "shared"


def test_a_bare_name_means_the_owners_volume(ops):
    storage, verda, _ = ops
    storage.op_vol_rm(UID, {"ref": "home"})
    assert _names(verda.trashed_volumes()) == ["maria-home"]
    assert "datasets" in _names(verda.volumes())


def test_resolve_named_owner_first_then_plain_only_for_reading():
    verda = FakeVerda()
    plain = verda.add_volume("home")
    owned = verda.add_volume("maria-home")
    shared = verda.add_volume("datasets")
    vols = verda.volumes()
    assert resolve_named(vols, name="home", owner="maria").id == owned.id
    assert resolve_named(vols, name="home", owner="maria", plain=True).id == plain.id
    with pytest.raises(VerdaError, match="-p"):
        resolve_named(vols, name="datasets", owner="maria")
    assert resolve_named(vols, name="datasets", owner="maria", fallback=True).id == shared.id
    with pytest.raises(VerdaError):
        resolve_named(vols, name="nope", owner="maria", fallback=True)


# --- ownership --------------------------------------------------------------

def test_a_user_cannot_remove_plain_name_storage(ops):
    storage, verda, _ = ops
    with pytest.raises(VerdaError, match="-p"):
        storage.op_vol_rm(UID, {"ref": "datasets"})
    with pytest.raises(RequestError, match="not yours"):
        storage.op_vol_rm(UID, {"ref": "datasets", "plain_name": True})
    assert "datasets" in _names(verda.volumes())


def test_root_removes_plain_name_storage(ops):
    storage, verda, _ = ops
    storage.op_vol_rm(ROOT, {"ref": "datasets", "plain_name": True})
    assert _names(verda.trashed_volumes()) == ["datasets"]


def test_a_user_cannot_rename_plain_name_storage(ops):
    storage, verda, _ = ops
    with pytest.raises(RequestError, match="not yours"):
        storage.op_vol_mv(UID, {"ref": "datasets", "name": "mine",
                                "plain_name": True})
    assert "datasets" in _names(verda.volumes())


def test_rename_keeps_the_owner_prefix(ops):
    storage, verda, _ = ops
    note = storage.op_vol_mv(UID, {"ref": "home", "name": "scratch"})["note"]
    assert note.endswith("maria-scratch")
    assert "maria-scratch" in _names(verda.volumes())


# --- removal ----------------------------------------------------------------

def test_rm_moves_the_volume_to_the_trash(ops):
    storage, verda, _ = ops
    note = storage.op_vol_rm(UID, {"ref": "maria-home"})["note"]
    assert "trash" in note
    assert _names(verda.trashed_volumes()) == ["maria-home"]


def test_rm_force_skips_the_trash(ops):
    storage, verda, _ = ops
    note = storage.op_vol_rm(UID, {"ref": "maria-home", "permanent": True})["note"]
    assert "gone for good" in note
    assert _names(verda.trashed_volumes()) == []


def test_rm_force_purges_a_volume_already_in_the_trash(ops):
    storage, verda, svc = ops
    storage.op_vol_rm(UID, {"ref": "maria-home"})
    svc.volumes = verda.volumes()  # the next poll no longer lists it
    note = storage.op_vol_rm(UID, {"ref": "home", "permanent": True})["note"]
    assert "purged" in note
    assert _names(verda.trashed_volumes()) == []


def test_plain_rm_does_not_look_in_the_trash(ops):
    storage, verda, svc = ops
    storage.op_vol_rm(UID, {"ref": "maria-home"})
    svc.volumes = verda.volumes()
    with pytest.raises(VerdaError):
        storage.op_vol_rm(UID, {"ref": "maria-home"})
    assert _names(verda.trashed_volumes()) == ["maria-home"]

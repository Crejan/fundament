"""Creating, renaming, moving, copying and deleting volumes and shares.

Split from handlers.py because it is the half that CHANGES storage, as opposed
to the half that answers questions about bookings - and because these are the
only handlers that make a live API call, which is why they run without the
state lock.

A share and a block volume are the same object to Verda, told apart by type
alone, so every operation here takes `want_share` rather than existing twice.
"""

from __future__ import annotations

import logging

from . import client as vc
from .accounts import username_for
from .errors import CloneBusy, RequestError
from .logfmt import fields
from .model import VolumeCopy, VolumeMove
from .request import looks_like_image_id
from .wire import VerdaVolume

log = logging.getLogger("fundament-booking")


class StorageOps:
    def __init__(self, svc) -> None:
        self.svc = svc

    def _check_new_name(self, name: str) -> None:
        if not name or len(name) > 64 or any(ord(c) < 32 for c in name):
            raise RequestError(f"{name!r} is not a usable volume name")
        if name.startswith("_"):
            raise RequestError("names starting with _ are reserved for the "
                               "booking service's own objects")
        with self.svc.lock:
            taken = [v for v in self.svc.volumes if v.name == name]
        if taken:
            raise RequestError(f"a volume named {name!r} already exists "
                               f"({taken[0].id}); names must stay unique or "
                               "requests cannot reference them")

    def _storage_ref(self, ref: str, want_share: bool, owner: str = "",
                     plain: bool = False, fallback: bool = False) -> VerdaVolume:
        """One volume record from an id or a name, of the asked-for kind and
        not one of the service's own objects. Name rules: vc.resolve_named."""
        with self.svc.lock:
            self.svc.require_cache()
            vol = vc.resolve_named(
                self.svc.volumes,
                volume_id=ref if looks_like_image_id(ref) else "",
                name="" if looks_like_image_id(ref) else ref, owner=owner,
                plain=plain, fallback=fallback)
        if vol.name.startswith("_"):
            raise RequestError(f"{vol.name!r} belongs to the booking "
                               "service (a template or warm clone)")
        with self.svc.lock:
            moving = any(m.source_id == vol.id or m.clone_id == vol.id
                         for m in self.svc.state.moves)
        if moving:
            raise RequestError(f"{vol.name!r} is part of a region move that "
                               "is still underway")
        if vol.is_share != want_share:
            actual = "an NFS share" if vol.is_share else "a block volume"
            wanted = "share" if want_share else "vol"
            other = "vol" if want_share else "share"
            raise RequestError(f"{vol.name!r} is {actual}; use "
                               f"`fundament-booking {other}`, not `{wanted}`")
        return vol

    # Ownership: `<owner>-` is what every listing reads it from (`_mine`).
    # A user's storage carries it, always; plain names are the lab's, and
    # only root creates, renames or removes them.
    def _named_for(self, uid: int, name: str, plain: bool) -> str:
        if uid == 0:
            return name
        if plain:
            raise RequestError("plain-name storage (no <you>- prefix) is the "
                               "admin's to create; ask them, or drop -p")
        owner = username_for(uid)
        return name if name.startswith(owner + "-") else f"{owner}-{name}"

    def _require_owned(self, uid: int, vol: VerdaVolume) -> None:
        owner = username_for(uid)
        if uid != 0 and not vol.name.startswith(owner + "-"):
            raise RequestError(f"{vol.name!r} is not yours (no {owner}- "
                               "prefix); only an admin removes or renames "
                               "plain-name storage")

    def _storage_create(self, uid: int, request: dict, want_share: bool) -> dict:
        name = self._named_for(uid, str(request.get("name", "")),
                               bool(request.get("plain_name")))
        size = request.get("size")
        region = str(request.get("region", ""))
        self._check_new_name(name)
        if not isinstance(size, int) or not 1 <= size <= 65536:
            raise RequestError("size must be a whole number of GB, 1-65536")
        with self.svc.lock:
            self.svc.require_cache()
            if region not in self.svc.catalog.locations:
                raise RequestError(f"region {region!r} is not known; "
                                   f"available: {sorted(self.svc.catalog.locations)}")
        vtype = vc.SHARE_VOLUME_TYPE if want_share else "NVMe"
        created = self.svc.client.create_volume(name, size, vtype, region)
        log.info(fields(event="storage-created", user=username_for(uid),
                         name=name, volume=created.id, type=vtype,
                         size=size, region=region))
        return {"volume": created.model_dump(mode="json")}

    def _trashed_ref(self, ref: str, want_share: bool, owner: str,
                     plain: bool) -> VerdaVolume | None:
        """The same reference looked up in the Verda trash, for a permanent
        rm of something already trashed. The service's own `_` objects are
        the reaper's, never resolved here."""
        by_id = looks_like_image_id(ref)
        trashed = [v for v in self.svc.client.trashed_volumes()
                   if v.is_share == want_share and not v.name.startswith("_")]
        try:
            return vc.resolve_named(trashed, volume_id=ref if by_id else "",
                                    name="" if by_id else ref, owner=owner,
                                    plain=plain)
        except vc.VerdaError:
            return None

    def _storage_rm(self, uid: int, request: dict, want_share: bool) -> dict:
        ref = str(request.get("ref", ""))
        permanent = bool(request.get("permanent"))
        plain = bool(request.get("plain_name"))
        owner = username_for(uid)
        from_trash = False
        try:
            vol = self._storage_ref(ref, want_share, owner, plain)
        except vc.VerdaError:
            vol = (self._trashed_ref(ref, want_share, owner, plain)
                   if permanent else None)
            if vol is None:
                raise
            from_trash = True
        self._require_owned(uid, vol)
        if vol.attached_to:
            raise RequestError(
                f"{vol.name!r} is attached to instance {vol.attached_to}; "
                "rm the booking first")
        self.svc.client.delete_volume(vol.id, permanent=permanent)
        log.info(fields(event="storage-deleted", user=username_for(uid),
                         name=vol.name, volume=vol.id, permanent=permanent,
                         from_trash=from_trash))
        if permanent:
            where = "purged from the Verda trash" if from_trash else "deleted"
            return {"note": f"{where} {vol.name} ({vol.id}) - gone for good"}
        return {"note": f"deleted {vol.name} ({vol.id}) - it sits in the "
                        "Verda trash, not gone for good yet; `rm -f` purges it"}

    def _storage_mv(self, uid: int, request: dict, want_share: bool) -> dict:
        plain = bool(request.get("plain_name"))
        vol = self._storage_ref(str(request.get("ref", "")), want_share,
                                username_for(uid), plain)
        self._require_owned(uid, vol)
        name = str(request.get("name", ""))
        if name:
            name = self._named_for(uid, name, plain)
        region = str(request.get("region", ""))
        if not name and not region:
            raise RequestError("give a new name, a --region, or both")
        if region:
            with self.svc.lock:
                if region not in self.svc.catalog.locations:
                    raise RequestError(
                        f"region {region!r} is not known; "
                        f"available: {sorted(self.svc.catalog.locations)}")
        if not region or region == vol.region:
            if not name:
                raise RequestError(f"{vol.name!r} is already in {region}")
            self._check_new_name(name)
            self.svc.client.rename_volume(vol.id, name)
            log.info(fields(event="storage-renamed", user=username_for(uid),
                             volume=vol.id, old=vol.name, new=name))
            return {"note": f"renamed {vol.name} -> {name}"}
        # A region move: there is no move call, so it is a clone into the
        # target plus deleting the source - but only once the copy is COMPLETE,
        # which takes minutes and is therefore the poll's job, not this
        # handler's. The name settles last, so a reference never turns
        # ambiguous mid-move.
        if vol.attached_to:
            raise RequestError(
                f"{vol.name!r} is attached to instance {vol.attached_to}; "
                "rm the booking first")
        final = name or vol.name
        if name:
            self._check_new_name(name)
        # The copy is a service object while in flight: `_MV_<final>`, hidden
        # from listings like every other `_` name. The source keeps its name
        # and shows as `moving` until the copy completes.
        try:
            clone = self.svc.pool.clone_from(vol.id, f"_MV_{final}", region)
        except CloneBusy:
            raise RequestError(
                f"{vol.name} is already being copied; a volume serves one copy "
                "at a time. Wait for that one to land and ask again.") from None
        with self.svc.lock:
            self.svc.state.moves.append(VolumeMove(
                source_id=vol.id, clone_id=clone.id, region=region,
                final_name=final, requester=username_for(uid)))
            self.svc.save()
        log.info(fields(event="storage-move-started", user=username_for(uid),
                         source=vol.id, clone=clone.id, region=region))
        return {"note": f"moving {vol.name} to {region}; it shows as "
                        "`moving` in the listing until the copy completes"}

    def _storage_cp(self, uid: int, request: dict, want_share: bool) -> dict:
        # -p names the SOURCE (copying a lab dataset is a read); the copy is
        # the caller's and is named like anything they create.
        vol = self._storage_ref(str(request.get("ref", "")), want_share,
                                username_for(uid),
                                plain=bool(request.get("plain_name")),
                                fallback=True)
        name = self._named_for(uid, str(request.get("name", "")), plain=False)
        region = str(request.get("region", ""))
        self._check_new_name(name)
        if region:
            with self.svc.lock:
                if region not in self.svc.catalog.locations:
                    raise RequestError(
                        f"region {region!r} is not known; "
                        f"available: {sorted(self.svc.catalog.locations)}")
        try:
            created = self.svc.pool.clone_from(vol.id, name, region)
        except CloneBusy:
            raise RequestError(
                f"{vol.name} is already being copied; a volume serves one copy "
                "at a time. Wait for that one to land and ask again.") from None
        # Verda accepts the clone at once but copies the data in its own time,
        # so remember it: run_copies tells the requester when it is usable.
        # Not for our own `_` objects - warm clones and move copies are churn
        # nobody asked for.
        if not name.startswith(vc.HIDDEN_PREFIX):
            with self.svc.lock:
                self.svc.state.copies.append(VolumeCopy(
                    clone_id=created.id, name=name,
                    region=created.region or region,
                    requester=username_for(uid)))
                self.svc.save()
        log.info(fields(event="storage-copy-started", user=username_for(uid),
                         source=vol.id, volume=created.id, name=name,
                         region=created.region))
        return {"volume": created.model_dump(mode="json")}

    def op_vol_create(self, uid, request):
        return self._storage_create(uid, request, want_share=False)

    def op_vol_rm(self, uid, request):
        return self._storage_rm(uid, request, want_share=False)

    def op_vol_mv(self, uid, request):
        return self._storage_mv(uid, request, want_share=False)

    def op_vol_cp(self, uid, request):
        return self._storage_cp(uid, request, want_share=False)

    def op_share_create(self, uid, request):
        return self._storage_create(uid, request, want_share=True)

    def op_share_rm(self, uid, request):
        return self._storage_rm(uid, request, want_share=True)

    def op_share_mv(self, uid, request):
        return self._storage_mv(uid, request, want_share=True)

    def op_share_cp(self, uid, request):
        return self._storage_cp(uid, request, want_share=True)

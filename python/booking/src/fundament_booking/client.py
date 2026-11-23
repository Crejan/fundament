"""A thin wrapper over the vendor SDK (PyPI `verda`).

Every Verda call the service makes goes through here. The SDK returns
dataclasses under its own field names; this maps them into the wire models of
`model.py`, which own defaults and validation. `module_utils/verda.py` is
untouched and stays the Ansible side's dependency-free client.
"""

from __future__ import annotations

import socket

import requests.api
import urllib3.util.connection
import verda
from verda.exceptions import APIException

from .wire import SHARE_VOLUME_TYPE, InstanceTypeFact, VerdaInstance, VerdaVolume

__all__ = ["SHARE_VOLUME_TYPE"]  # handlers and storageops read it through this module

# Verda-side objects of ours are named with a leading underscore (a golden
# template is `_T_...`). They are not user data, so a listing hides them.
HIDDEN_PREFIX = "_"


class VerdaError(RuntimeError):
    """Any backend failure. The SDK's APIException drops the HTTP status, so
    there is nothing to classify on and the scheduler treats every failure the
    same way: try the next candidate."""


_ipv4_forced = False


def force_ipv4() -> None:
    """Resolve API hostnames to IPv4 only.

    A booking host may hold a global IPv6 address whose outbound path gets no
    SYN-ACK while the API resolves to a v6 address and Python prefers v6: the
    connect then sits in SYN-SENT forever. `allowed_gai_family` is urllib3's
    own hook and covers every call the SDK makes without touching the SDK.

    A workaround for a network defect, not a property of the API: the provider's
    `ipv4_only` switch in the model turns it on.
    """
    global _ipv4_forced
    if _ipv4_forced:
        return
    urllib3.util.connection.allowed_gai_family = lambda: socket.AF_INET
    _ipv4_forced = True


_timeout_installed = False


def install_timeout(connect: float, read: float) -> None:
    """Give every SDK call a deadline.

    `requests` has no default timeout, so one unresponsive endpoint blocks
    forever. The SDK offers no seam to pass one: its services call
    `requests.get`/`post` with no timeout and forward no kwargs, and
    `AuthenticationService` fires during `VerdaClient()` construction, before any
    object exists to configure. `requests.api.request` is the one funnel all of
    them pass through, including the auth calls.
    """
    global _timeout_installed
    if _timeout_installed:
        return
    original = requests.api.request

    def with_timeout(method, url, **kwargs):
        kwargs.setdefault("timeout", (connect, read))
        return original(method, url, **kwargs)

    requests.api.request = with_timeout
    _timeout_installed = True


# The adapters only RENAME the SDK's fields; the wire models own defaults,
# None-handling and validation.
def _flatten_instance(inst) -> VerdaInstance:
    return VerdaInstance.model_validate({
        "id": inst.id,
        "name": inst.hostname,
        "instance_type": inst.instance_type,
        "region": inst.location,
        "status": inst.status,
        "ip": inst.ip,
        "description": getattr(inst, "description", None),
    })


def _flatten_volume(vol) -> VerdaVolume:
    return VerdaVolume.model_validate({
        "id": vol.id,
        "name": vol.name,
        "region": vol.location,
        "size": vol.size,
        "type": vol.type,
        "status": vol.status,
        "attached_to": vol.instance_id,
        "is_os_volume": getattr(vol, "is_os_volume", None),
        "pseudo_path": vol.pseudo_path,
        "mount_command": vol.mount_command,
    })


class Client:
    def __init__(self, client_id: str, client_secret: str, api_base: str,
                 connect_timeout: float = 10.0, read_timeout: float = 30.0) -> None:
        install_timeout(connect_timeout, read_timeout)
        self._credentials = (client_id, client_secret, api_base)
        self._client = None

    @property
    def _sdk(self):
        """Built on first use, not at startup. Constructing the SDK client
        authenticates, and a Verda outage must not stop the socket coming up."""
        if self._client is None:
            client_id, secret, api_base = self._credentials
            try:
                self._client = verda.VerdaClient(client_id, secret,
                                                 base_url=api_base)
            except Exception as exc:
                raise VerdaError(f"cannot authenticate to Verda: "
                                 f"{type(exc).__name__}: {exc}") from exc
        return self._client

    def instance_types(self) -> list[InstanceTypeFact]:
        out = []
        for t in self._call(lambda: self._sdk.instance_types.get()):
            gpu = t.gpu if isinstance(t.gpu, dict) else {}
            cpu = t.cpu if isinstance(t.cpu, dict) else {}
            out.append(InstanceTypeFact.model_validate({
                "instance_type": t.instance_type,
                "gpus": gpu.get("number_of_gpus"),
                "gpu_model": t.model,
                "cpu_cores": cpu.get("number_of_cores"),
            }))
        return out

    def locations(self) -> list[str]:
        return [
            loc.get("code") or loc.get("location_code")
            for loc in self._call(lambda: self._sdk.locations.get())
            if loc.get("code") or loc.get("location_code")
        ]

    def availability(self) -> list[dict]:
        return self._call(lambda: self._sdk.instances.get_availabilities())

    def volumes(self) -> list[VerdaVolume]:
        return [_flatten_volume(v) for v in self._call(lambda: self._sdk.volumes.get())]

    def volume(self, volume_id: str) -> VerdaVolume:
        """One volume's current record - polls a fresh clone until it is detached
        (a create refuses an OS volume that is not yet detached)."""
        return _flatten_volume(self._call(
            lambda: self._sdk.volumes.get_by_id(volume_id)))

    def instances(self) -> list[VerdaInstance]:
        return [_flatten_instance(i) for i in self._call(lambda: self._sdk.instances.get())]

    def create_volume(self, name: str, size: int, vtype: str,
                      location: str) -> VerdaVolume:
        """POST /volumes: a fresh block volume (NVMe) or share (NVMe_Shared)."""
        return _flatten_volume(self._call(lambda: self._sdk.volumes.create(
            type=vtype, name=name, size=size, location=location)))

    def rename_volume(self, volume_id: str, name: str) -> None:
        self._call(lambda: self._sdk.volumes.rename(volume_id, name))

    def delete_volume(self, volume_id: str, permanent: bool = False) -> None:
        """To the Verda trash by default - the recovery window for USER data.
        Trash counts toward the storage quota, so the service's own objects
        pass permanent=True."""
        self._call(lambda: self._sdk.volumes.delete(volume_id,
                                                    is_permanent=permanent))

    def trashed_volumes(self) -> list[VerdaVolume]:
        return [_flatten_volume(v) for v in
                self._call(lambda: self._sdk.volumes.get(status="deleted"))]

    def instance_action(self, instance_id: str, action: str,
                        volume_ids: list[str] | None = None,
                        permanent: bool = False) -> None:
        """PUT /instances {id, action, volume_ids}: start, shutdown or delete.

        On delete, `volume_ids` names what dies WITH the instance; every
        volume not named is left attached to nothing and untouched.
        `permanent` skips the trash - which counts toward the storage quota,
        so service-owned volumes go for good.
        """
        self._call(lambda: self._sdk.instances.action(
            id_list=[instance_id], action=action, volume_ids=volume_ids,
            delete_permanently=permanent))

    def clone_volume(self, volume_id: str, name: str,
                     location: str = "") -> VerdaVolume:
        """Clone a template volume so an instance has something to boot from.

        The REST action takes `location_code` ("Target location code if cloning
        the volume") but the SDK's typed `clone()` never sends it, so this goes
        through the SDK's own http client - same auth, same timeouts - with the
        full payload. The caller still checks where the clone actually landed
        rather than trusting the ask.
        """
        payload = {"id": volume_id, "action": "clone", "name": name}
        if location:
            payload["location_code"] = location

        def _clone():
            ids = self._sdk.volumes._http_client.put("/volumes",
                                                     json=payload).json()
            return self._sdk.volumes.get_by_id(ids[0])
        return _flatten_volume(self._call(_clone))

    def create_instance(self, *, instance_type: str, location: str, image: str,
                        hostname: str, description: str,
                        existing_volumes: list[str]) -> VerdaInstance:
        # No startup_script_id and no ssh_key_ids. We boot from an existing OS
        # volume (a clone of the golden template), and Verda then uses the script
        # and the keys of that volume: both fields are inert, so sending them
        # would only look like they did something.
        # No os_volume either - the clone IS the OS volume, and asking for a
        # second one is what made the first live create fail.
        # wait_for_status=None so a slow provision cannot stall the service loop.
        instance = self._call(lambda: self._sdk.instances.create(
            instance_type=instance_type,
            image=image,
            hostname=hostname,
            description=description,
            location=location,
            existing_volumes=existing_volumes or None,
            os_volume=None,
            wait_for_status=None,
        ))
        return _flatten_instance(instance)

    @staticmethod
    def _call(fn):
        try:
            return fn()
        except VerdaError:
            raise
        except APIException as exc:
            raise VerdaError(str(exc)) from exc
        except Exception as exc:
            raise VerdaError(f"{type(exc).__name__}: {exc}") from exc


def visible(volumes: list[VerdaVolume],
            show_all: bool = False) -> list[VerdaVolume]:
    if show_all:
        return list(volumes)
    return [v for v in volumes if not v.name.startswith(HIDDEN_PREFIX)]


def resolve_volume(volumes: list[VerdaVolume], volume_id: str = "",
                   name: str = "") -> VerdaVolume:
    """Turn a reference into exactly one volume record, or raise VerdaError."""
    if volume_id:
        for volume in volumes:
            if volume.id == volume_id:
                return volume
        raise VerdaError(f"no volume has id {volume_id!r}")
    matches = [v for v in volumes if v.name == name]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise VerdaError(
            f"no volume is named {name!r}; check it with `fundament-booking vol ls`")
    ids = ", ".join(sorted(m.id for m in matches))
    raise VerdaError(
        f"the name {name!r} is ambiguous: {len(matches)} volumes share it ({ids}). "
        "Quote the id you want instead."
    )


def resolve_named(volumes: list[VerdaVolume], volume_id: str = "",
                  name: str = "", owner: str = "", plain: bool = False,
                  fallback: bool = False) -> VerdaVolume:
    """A user's reference. A bare name means the caller's `<owner>-<name>`,
    the form `create` gives their storage; a plain name - somebody else's, or
    the lab's - is reached only by saying so (`plain`), or, where reading it
    is harmless (`fallback`: mounting, copying from), when no owned one exists.
    So `rm home` can never hit a shared `home` by accident."""
    if volume_id or plain or not owner or name.startswith(owner + "-"):
        return resolve_volume(volumes, volume_id, name)
    try:
        return resolve_volume(volumes, name=f"{owner}-{name}")
    except VerdaError as missing:
        exists = any(v.name == name for v in volumes)
        if fallback and exists:
            return resolve_volume(volumes, name=name)
        if exists:
            raise VerdaError(
                f"no volume is named {owner}-{name!s}; {name!r} exists as a "
                "plain-name volume - say -p to mean that one") from None
        raise missing

"""The Verda records that cross the booking socket.

Used by BOTH ends: client.py validates the SDK's answers into them, the service
dumps them as JSON, and the CLI parses them back with the same classes. Lenient
by design - an unknown field is ignored and a None falls back to the default -
so an SDK quirk, or a CLI newer than the running service, degrades instead of
crashing either side.

This module imports nothing of ours, which is the point: it is the bottom of
the stack, and both frontends and the service sit on it.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

# --- the wire: records shared by the service and the CLI --------------------
# The service validates SDK answers into these, dumps them as JSON over the
# socket, and the CLI parses them back with the same classes - the protocol
# is this schema, not scattered dict literals.

# VolumeTypes.SFS in the SDK. A share is a volume, so it has no endpoint of
# its own and is told apart by this type alone.
SHARE_VOLUME_TYPE = "NVMe_Shared"


class _Wire(BaseModel):
    """Lenient on purpose: unknown fields are dropped and a None falls back to
    the field default, so neither an SDK quirk nor a version skew between a
    running service and a freshly deployed CLI crashes either side."""

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def _none_means_absent(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return {k: v for k, v in data.items() if v is not None}
        return data


class VerdaVolume(_Wire):
    id: str = ""
    name: str = ""
    region: str = ""
    size: int = 0
    type: str = ""
    status: str = ""
    attached_to: str = ""
    is_os_volume: bool = False
    pseudo_path: str = ""
    mount_command: str = ""
    moving_to: str = ""  # set by the service on a region move's source

    # Computed, not stored: a model_copy(update=...) can therefore never
    # desynchronise it from `type`. It still rides in every dump.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_share(self) -> bool:
        return self.type == SHARE_VOLUME_TYPE


class VerdaInstance(_Wire):
    id: str = ""
    name: str = ""  # the hostname
    instance_type: str = ""
    region: str = ""
    status: str = ""
    ip: str = ""
    # What create_instance wrote; the reaper's ownership test reads it.
    description: str = ""


class InstanceTypeFact(_Wire):
    """What a type id means, from /instance-types: GPU count and model, or
    CPU cores."""

    instance_type: str = ""
    gpus: int = 0
    gpu_model: str = ""
    cpu_cores: int = 0


class HardwareRow(_Wire):
    """One row of `fundament-booking hardware`."""

    instance_type: str = ""
    count: int = 0
    processor: str = ""
    free_in: list[str] = Field(default_factory=list)

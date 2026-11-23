"""Reading the service's own configuration and credentials off disk."""

from __future__ import annotations

import os
import tomllib

from .model import BookingConfig

DEFAULT_CONFIG_PATH = "/etc/fundament-booking/config.toml"


def load_config(path: str | None = None) -> BookingConfig:
    path = path or os.environ.get("FUNDAMENT_BOOKING_CONFIG", DEFAULT_CONFIG_PATH)
    with open(path, "rb") as fh:
        return BookingConfig.model_validate(tomllib.load(fh))



def read_credentials(path: str, *keys: str) -> tuple[str, ...]:
    """Read the named keys from a KEY=VALUE file; every one must be present."""
    values: dict[str, str] = {}
    with open(path) as fh:
        for line in fh:
            key, sep, value = line.strip().partition("=")
            if sep and not key.startswith("#"):
                values[key.strip()] = value.strip().strip("'\"")
    out = tuple(values.get(k, "") for k in keys)
    if not all(out):
        raise RuntimeError(f"{path} does not carry {', '.join(keys)}")
    return out

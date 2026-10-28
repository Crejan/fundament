"""Controller-side glue of the secret plugins: the site's store, specs, error lines.

Every plugin reads the site from the play variable `fundament_site_dir` and the store
through `fundament_secrets`; no plugin writes a secret to the controller's disk.
"""

from __future__ import annotations

from typing import Any

import yaml

SITE_VAR = "fundament_site_dir"
_SPEC_KEYS = ("type", "required", "default", "choices", "elements", "no_log")


def site_dir(variables: dict[str, Any]) -> str:
    value = variables.get(SITE_VAR)
    if not value:
        raise ValueError(f"the play variable {SITE_VAR} (the site directory) is not set")
    return str(value)


def open_store(directory: str):
    from fundament_secrets import open_store as _open

    return _open(directory)


def store_for(variables: dict[str, Any]):
    return open_store(site_dir(variables))


def debug_refusal() -> str | None:
    """Why a secret plugin refuses to run, or None.

    Ansible's debug mode prints every module's arguments and output on the controller
    and into log_path, whatever no_log says: a secret_file content, a secret_put slurp,
    a looked-up value in a task's arguments.
    """
    from ansible import constants as C

    if C.DEFAULT_DEBUG:
        return ("refused under ANSIBLE_DEBUG: debug output prints module arguments and "
                "results regardless of no_log; run without it")
    return None


def argument_spec(documentation: str) -> dict[str, dict[str, Any]]:
    """The validator's spec from a plugin's DOCUMENTATION: one options dict, two readers."""
    options = yaml.safe_load(documentation)["options"]
    spec = {}
    for name, option in options.items():
        entry = {k: option[k] for k in _SPEC_KEYS if k in option}
        if entry.get("type") == "dict" and "suboptions" in option:
            entry["options"] = {
                sub: {k: v[k] for k in _SPEC_KEYS if k in v}
                for sub, v in option["suboptions"].items()}
        spec[name] = entry
    return spec


def exit_code(exc: Exception) -> dict[str, int]:
    """The converge's exit code for a store failure (the store CLI's), for the report:
    4 when the store is locked, denied or unreachable, 3 when a value is missing."""
    from fundament_secrets import SecretMissing, StoreDenied, StoreLocked, StoreUnreachable

    if isinstance(exc, StoreLocked | StoreDenied | StoreUnreachable):
        return {"fundament_exit": 4}
    if isinstance(exc, SecretMissing):
        return {"fundament_exit": 3}
    return {}


def describe(store, ref: str, exc: Exception) -> str:
    """The error line: the ref, what failed, and the state of the provider holding it."""
    try:
        provider = store.provider(ref)
        status = provider.status()
        state = f"{provider.type} {status.state}"
    except Exception:  # the store itself is the failure; the message already says so
        state = "provider state unknown"
    return f"{ref}: {exc} ({state})"

"""Controller-side glue of the secret plugins: the site's store, specs, error lines.

Every plugin reads the site from the play variable `fundament_site_dir` and the store
through `fundament_secrets`; no plugin writes a secret to the controller's disk.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import yaml

SITE_VAR = "fundament_site_dir"
# `fundament play`'s own variable; its `controller_refs` are the provider slots the play's
# controller tasks read (`fundament_model.controller_refs`). A converge sets none.
PLAY_VAR = "fundament_play"
# The converge's own; each names the `checkout` the run's snapshot was taken from.
RUN_VAR = "fundament_run"
CONTROLLER = "localhost"
# Where a site's public halves lie, under its directory.
PUBLIC = "public"
_SPEC_KEYS = ("type", "required", "default", "choices", "elements", "no_log")


def site_dir(variables: dict[str, Any]) -> str:
    value = variables.get(SITE_VAR)
    if not value:
        raise ValueError(f"the play variable {SITE_VAR} (the site directory) is not set")
    return str(value)


def open_store(directory: str, public_root: str | None = None, checkout: str | None = None):
    from fundament_secrets import open_store as _open

    return _open(directory, public_root=public_root, checkout=checkout)


def _checkout(variables: dict[str, Any]) -> str | None:
    """The checkout the runner names; a variable of that name that is no mapping is not the
    runner's and names none."""
    runs = (variables.get(name) for name in (RUN_VAR, PLAY_VAR))
    return next((run["checkout"] for run in runs
                 if isinstance(run, Mapping) and "checkout" in run), None)


def store_for(variables: dict[str, Any], public_root: str | None = None):
    """The site's store of a task. In a run the site loads from the read-only snapshot of
    the commit, so a public half a task writes goes to the checkout the operator commits."""
    checkout = _checkout(variables)
    if public_root is None and checkout is not None:
        public_root = str(Path(checkout) / PUBLIC)
    return open_store(site_dir(variables), public_root, checkout=checkout)


@cache
def _site(directory: str):
    """The site, loaded once per process: in a converge the directory is the run's
    read-only snapshot of the checked commit, so it cannot change under the cache."""
    from fundament_model import load_site

    return load_site(directory)


def scope_refusal(variables: dict[str, Any], ref: str) -> str | None:
    """Why `ref` may not be looked up for the task's host, or None: a slot is rendered only
    for a host it derives for (`host_slots`, decision 46 ruling 3), and on the controller only
    for a provider slot the run declares its controller tasks read."""
    from fundament_model import host_slots

    host = variables.get("inventory_hostname")
    if not host:
        return f"{ref}: no inventory_hostname; a secret is looked up for a host only"
    site = _site(site_dir(variables))
    # A controller play (the implicit localhost, which no model host may be named) calls a
    # provider's API with the slots `fundament play` declares for it; a converge declares none.
    if host == CONTROLLER:
        declared = (variables.get(PLAY_VAR) or {}).get("controller_refs") or ()
        if ref in declared:
            return None
        return (f"{ref}: not a provider slot this run's controller tasks read; a play on the "
                "controller reads only the slots fundament play declares for it "
                "(fundament_model.controller_refs), a converge none")
    if host not in site.hosts:
        return f"{ref}: {host} is not a model host; a secret is looked up for a host only"
    if ref not in host_slots(site, host):
        return (f"{ref}: not a slot of {host}; a slot is looked up only for the host it "
                "derives for (its own, its services', its command accounts')")
    return None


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

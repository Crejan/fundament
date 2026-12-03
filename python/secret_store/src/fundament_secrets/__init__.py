"""The secret store of fundament: one interface over the site's providers.

    store = open_store("sites/<site>")
    store.init("host/h1/ssh-host-key")      # the slot's generator; returns the public half
    store.get("service/idp/admin-password")

Exports, resolved lazily (importing the package loads no provider):

| name | module |
|---|---|
| Ref, parse_ref, parse_prefix, entity_check, NAMESPACES | refs |
| KINDS, encode, decode | kinds |
| Slot, DerivedSlot, GATES, parse_slot, slot_ref | slots |
| Generator, Public, generator | generators |
| Provider, Status, Limits, Unpushed, STATES, provider_class | provider |
| Route, StoreConfig, parse_config | routes |
| SiteView, load_view | site |
| load_settings | settings |
| secret_mode | modes |
| Store, Finding, GateResult, open_store, open_dir | store |
| SecretError, RefError, KindError, GeneratorError, SecretMissing, SecretExists | errors |
| StoreLocked, StoreDenied, StoreUnreachable, LimitExceeded | errors |
| TransactionConflict, NotPushed, LockBusy, SettingsError, ModeError | errors |
"""

from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

_EXPORTS: dict[str, str] = {
    "Ref": "refs",
    "parse_ref": "refs",
    "parse_prefix": "refs",
    "entity_check": "refs",
    "NAMESPACES": "refs",
    "KINDS": "kinds",
    "encode": "kinds",
    "decode": "kinds",
    "Slot": "slots",
    "DerivedSlot": "slots",
    "GATES": "slots",
    "parse_slot": "slots",
    "slot_ref": "slots",
    "Generator": "generators",
    "Public": "generators",
    "generator": "generators",
    "Provider": "provider",
    "Status": "provider",
    "Limits": "provider",
    "Unpushed": "provider",
    "STATES": "provider",
    "provider_class": "provider",
    "Route": "routes",
    "StoreConfig": "routes",
    "parse_config": "routes",
    "SiteView": "site",
    "load_view": "site",
    "load_settings": "settings",
    "secret_mode": "modes",
    "Store": "store",
    "Finding": "store",
    "GateResult": "store",
    "open_store": "store",
    "open_dir": "store",
    **{name: "errors" for name in (
        "SecretError", "RefError", "KindError", "GeneratorError", "SecretMissing",
        "SecretExists", "StoreLocked", "StoreDenied", "StoreUnreachable", "LimitExceeded",
        "TransactionConflict", "NotPushed", "LockBusy", "SettingsError", "ModeError")},
}
__all__ = list(_EXPORTS)

try:
    __version__ = version("fundament-secrets")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"


def __getattr__(name: str):
    try:
        module_name = _EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None
    value = getattr(import_module(f"{__name__}.{module_name}"), name)
    globals()[name] = value
    return value

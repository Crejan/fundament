"""The product's collections for in-process plugin tests (a helper module: every test
directory has a conftest, so `from conftest import` resolves to whichever loaded first)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def init_collections() -> None:
    """Point ansible's collection loader at the product's collections, once per process:
    a second call only warns, since the finder stays configured."""
    import warnings

    from ansible.plugins.loader import init_plugin_loader

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        init_plugin_loader([str(ROOT / "collections")])

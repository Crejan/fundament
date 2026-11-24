"""docslint's extension (`extensions` in docslint.toml): the pages `fundament_cli.doc` renders
into the generated home. docslint imports it with the repository root on sys.path; it needs
the project environment, so `make docs/check` runs docslint there."""

from functools import cache
from pathlib import Path

from fundament_cli.doc import checkout_reference

ROOT = Path(__file__).resolve().parent


@cache
def _pages(root: Path) -> dict[str, str]:
    return checkout_reference(root.resolve())


def _render(path: str):
    return lambda ctx: _pages(ctx.root)[path]


PAGES = {path: _render(path) for path in _pages(ROOT)}

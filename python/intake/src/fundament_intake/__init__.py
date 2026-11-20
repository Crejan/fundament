"""A new machine into the site, as a library a CLI or a graphical front end calls.

Every operation returns a typed result and raises `IntakeError` with a stable code; none
prompts, prints or exits. Long operations report progress through an `emit` callable as
`Event`s. A model write is a `Plan` first (the files' old and new text, the secret moves)
and applied by `apply_plan` in a second step. Entry points: `names.report`, `names.next_name`,
`names.plan_park`, `names.plan_retire`, `discover.discover`, `adopt.adopt`, `apply_plan`,
`boot.boot`; the `fundament names|discover|adopt|boot` commands are thin layers over them.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from .errors import IntakeError
from .events import Event
from .plan import Plan, apply_plan

try:
    __version__ = version("fundament-intake")
except PackageNotFoundError:  # imported from the source tree before `uv sync`
    __version__ = "0+source"

__all__ = ["Event", "IntakeError", "Plan", "apply_plan"]

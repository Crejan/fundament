"""Progress of a long operation, as data: the CLI prints each as a line, or as a JSON line
under --json; a front end shows them as they come."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Event:
    kind: str  # a stable word: bmc, waiting, identified, note, facts-record, ...
    message: str
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"event": self.kind, "message": self.message, "data": self.data}


Emit = Callable[[Event], None]


def silent(_event: Event) -> None:
    """The default sink: a caller that wants no progress passes nothing."""

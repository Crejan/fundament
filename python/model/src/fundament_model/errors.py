"""The one error the model raises."""

from __future__ import annotations

from collections.abc import Iterable


class ModelError(Exception):
    """Every problem found, raised together so one run shows the whole repair.

    Each problem is one line that names where it is (the file, segment, owner,
    service or flow), so the failing entry is found without a traceback.
    """

    def __init__(self, problems: Iterable[str]):
        self.problems = list(dict.fromkeys(problems))
        super().__init__(f"{len(self.problems)} problem(s)\n  " + "\n  ".join(self.problems))

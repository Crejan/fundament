"""The backup freshness ledger: every (source, target) pair carried forward across runs.

Publishing only this run's successes drops a failed pair and a series that disappears
cannot age into an alert. The ledger reads back what it published last, a never-succeeded
pair ages from its first attempt, a run that ended early fails every source it did not
reach, and a pair leaves only through `retain` on an answered listing or `drop_targets` when its
target is no longer declared. The run's own
verdict is not here; it is the job outcome hook's.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable

from .metrics import Metric, metric, parse_metrics, write_metrics
from .names import METRIC_PREFIX

_log = logging.getLogger(__name__)

LAST_SUCCESS = METRIC_PREFIX + "backup_last_success_timestamp_seconds"
LAST_ADDED_BYTES = METRIC_PREFIX + "backup_last_added_bytes"
FIRST_ATTEMPT = METRIC_PREFIX + "backup_first_attempt_timestamp_seconds"
_HELP = {
    LAST_SUCCESS: "When the last backup of source to target succeeded",
    LAST_ADDED_BYTES: "Bytes the last successful backup of source to target added",
    FIRST_ATTEMPT: "When a source that never succeeded to target was first attempted",
}
Pair = tuple[str, str]


class Ledger:
    def __init__(self, path: str):
        self.path = path
        self.success: dict[Pair, tuple[float, int]] = {}
        self.first_attempt: dict[Pair, float] = {}
        self._touched: set[Pair] = set()

    def _load(self, samples: Iterable[Metric]) -> None:
        for sample in samples:
            if sample.value is None:
                continue
            pair = (sample.labels.get("source", ""), sample.labels.get("target", ""))
            if sample.name == LAST_SUCCESS:
                at, added = self.success.get(pair, (0.0, 0))
                self.success[pair] = (float(sample.value), added)
            elif sample.name == LAST_ADDED_BYTES:
                at, _added = self.success.get(pair, (0.0, 0))
                self.success[pair] = (at, int(sample.value))
            elif sample.name == FIRST_ATTEMPT:
                self.first_attempt[pair] = float(sample.value)

    def succeeded(self, source: str, target: str, at: float, added_bytes: int) -> None:
        pair = (source, target)
        self.success[pair] = (float(at), int(added_bytes))
        self.first_attempt.pop(pair, None)
        self._touched.add(pair)

    def failed(self, source: str, target: str, at: float) -> None:
        """Record the first attempt of a pair that never succeeded; a success stands."""
        pair = (source, target)
        self._touched.add(pair)
        if pair not in self.success and pair not in self.first_attempt:
            self.first_attempt[pair] = float(at)

    def _drop(self, pairs: Iterable[Pair]) -> list[Pair]:
        dropped = sorted(pairs)
        for pair in dropped:
            self.success.pop(pair, None)
            self.first_attempt.pop(pair, None)
        return dropped

    def retain(self, target: str, sources: Iterable[str]) -> list[Pair]:
        """Keep only `sources` of `target`; return the dropped pairs. Call with an answered listing.

        Other targets are untouched: a target whose listing failed keeps every pair.
        """
        wanted = set(sources)
        return self._drop(pair for pair in set(self.success) | set(self.first_attempt)
                          if pair[1] == target and pair[0] not in wanted)

    def drop_targets(self, declared: Iterable[str]) -> list[Pair]:
        """Drop every pair of a target no longer declared (a renamed target would age forever)."""
        kept = set(declared)
        return self._drop(pair for pair in set(self.success) | set(self.first_attempt)
                          if pair[1] not in kept)

    def close(self, target: str, sources: Iterable[str], at: float) -> None:
        """Fail every declared source the run did not reach, then write."""
        for source in sources:
            if (source, target) not in self._touched:
                self.failed(source, target, at)
        self.write()

    def metrics(self) -> list[Metric]:
        out = [metric(name, _HELP[name], None) for name in _HELP]
        for (source, target), (at, added) in sorted(self.success.items()):
            labels = {"source": source, "target": target}
            out.append(metric(LAST_SUCCESS, _HELP[LAST_SUCCESS], at, labels))
            out.append(metric(LAST_ADDED_BYTES, _HELP[LAST_ADDED_BYTES], added, labels))
        for (source, target), at in sorted(self.first_attempt.items()):
            out.append(metric(FIRST_ATTEMPT, _HELP[FIRST_ATTEMPT], at,
                              {"source": source, "target": target}))
        return out

    def write(self) -> None:
        """Publish all three families, each declared even when empty."""
        write_metrics(self.path, self.metrics())


def ledger(path: str | os.PathLike) -> Ledger:
    """The ledger at `path`, read back from its last publication (none: first run)."""
    path = os.fspath(path)
    book = Ledger(path)
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        return book
    except OSError as exc:
        _log.warning("%s: %s; starting an empty ledger", path, exc)
        return book
    try:
        book._load(parse_metrics(text))
    except ValueError as exc:
        _log.warning("%s: unreadable: %s; starting an empty ledger", path, exc)
        book.success.clear()
        book.first_attempt.clear()
    return book

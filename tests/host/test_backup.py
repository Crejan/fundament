"""`backup.ledger`: pairs carried forward, first attempts, retain, close, three families."""

from __future__ import annotations

import logging

from fundament_host.backup import FIRST_ATTEMPT, LAST_ADDED_BYTES, LAST_SUCCESS, ledger
from fundament_host.metrics import parse_metrics
from fundament_host.names import METRIC_PREFIX


def test_metric_names_carry_the_product_prefix():
    assert LAST_SUCCESS == METRIC_PREFIX + "backup_last_success_timestamp_seconds"
    assert LAST_ADDED_BYTES == METRIC_PREFIX + "backup_last_added_bytes"
    assert FIRST_ATTEMPT == METRIC_PREFIX + "backup_first_attempt_timestamp_seconds"


def test_first_run_publishes_three_empty_families(tmp_path):
    path = tmp_path / "backup.prom"
    ledger(path).write()
    families = parse_metrics(path.read_text())
    assert [m.name for m in families] == [LAST_SUCCESS, LAST_ADDED_BYTES, FIRST_ATTEMPT]
    assert all(m.value is None and m.kind == "gauge" and m.help for m in families)


def test_pairs_are_carried_forward_across_writes(tmp_path):
    path = tmp_path / "backup.prom"
    book = ledger(path)
    book.succeeded("home", "offsite", 100.0, 5)
    book.failed("mail", "offsite", 150.0)
    book.write()
    book = ledger(path)
    book.failed("home", "offsite", 200.0)
    book.failed("mail", "offsite", 250.0)
    book.write()
    book = ledger(path)
    assert book.success == {("home", "offsite"): (100.0, 5)}
    assert book.first_attempt == {("mail", "offsite"): 150.0}
    book.succeeded("mail", "offsite", 300.0, 1)
    book.write()
    assert ledger(path).first_attempt == {}


def test_retain_touches_only_the_answered_target(tmp_path):
    book = ledger(tmp_path / "b.prom")
    book.succeeded("a", "t1", 1.0, 0)
    book.succeeded("b", "t1", 1.0, 0)
    book.failed("c", "t2", 1.0)
    assert book.retain("t1", ["a"]) == [("b", "t1")]
    # t2's listing did not answer: its pair ages on, it is not dropped.
    assert set(book.success) == {("a", "t1")} and book.first_attempt == {("c", "t2"): 1.0}
    assert book.retain("t3", []) == []


def test_drop_targets_removes_pairs_of_undeclared_targets(tmp_path):
    book = ledger(tmp_path / "b.prom")
    book.succeeded("a", "t1", 1.0, 0)
    book.failed("c", "renamed", 1.0)
    assert book.drop_targets(["t1", "t2"]) == [("c", "renamed")]
    assert set(book.success) == {("a", "t1")} and book.first_attempt == {}


def test_close_fails_every_source_the_run_did_not_reach(tmp_path):
    path = tmp_path / "b.prom"
    book = ledger(path)
    book.succeeded("a", "t", 10.0, 1)
    book.close("t", ["a", "b", "c"], at=20.0)
    again = ledger(path)
    assert again.success == {("a", "t"): (10.0, 1)}
    assert again.first_attempt == {("b", "t"): 20.0, ("c", "t"): 20.0}


def test_unreadable_ledger_warns_and_starts_empty(tmp_path, caplog):
    path = tmp_path / "b.prom"
    path.write_text("this is not a metric file\n")
    with caplog.at_level(logging.WARNING):
        book = ledger(path)
    assert book.success == {} and "unreadable" in caplog.text
    directory = tmp_path / "dir"
    directory.mkdir()
    with caplog.at_level(logging.WARNING):
        assert ledger(directory).success == {}

"""`metrics`: grouped rendering, Prometheus spellings, a strict and exact inverse."""

from __future__ import annotations

import math
import os
import stat

import pytest

from fundament_host.metrics import Metric, metric, parse_metrics, render_metrics, write_metrics


def test_render_groups_families_in_declaration_order():
    text = render_metrics([
        metric("a_total", "A", 1, {"x": "1"}, kind="counter"),
        metric("b", "B", 2),
        metric("a_total", "A", 3, {"x": "2"}, kind="counter"),
    ])
    assert text == (
        "# HELP a_total A\n# TYPE a_total counter\n"
        'a_total{x="1"} 1\na_total{x="2"} 3\n'
        "# HELP b B\n# TYPE b gauge\nb 2\n"
    )


def test_second_declaration_with_other_help_or_type_is_refused():
    with pytest.raises(ValueError):
        render_metrics([metric("a", "one", 1), metric("a", "two", 2)])
    with pytest.raises(ValueError):
        render_metrics([metric("a", "h", 1), metric("a", "h", 2, kind="counter")])


def test_values_are_spelled_for_prometheus():
    text = render_metrics([
        metric("t", "", True), metric("f", "", False), metric("i", "", 7),
        metric("n", "", math.nan), metric("p", "", math.inf), metric("m", "", -math.inf),
        metric("w", "", 3.0), metric("r", "", 0.1),
    ])
    values = [line.split()[-1] for line in text.splitlines() if not line.startswith("#")]
    assert values == ["1", "0", "7", "NaN", "+Inf", "-Inf", "3", "0.1"]


def test_validation_of_names_labels_and_values():
    metric("ok:name", "", 1, {"label_1": "v"})
    for name in ("1bad", "bad-name", "with space", ""):
        with pytest.raises(ValueError):
            metric(name, "", 1)
    with pytest.raises(ValueError):
        metric("a", "", 1, {"bad:label": "v"})
    with pytest.raises(ValueError):
        metric("a", "", 1, [("k", "v")])  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        metric("a", "", "1")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        metric("a", "", 1, kind="histogram")
    with pytest.raises(TypeError):
        metric("a", "", 1, k="v")  # type: ignore[call-arg]


def test_round_trip_with_escapes_braces_and_a_family_without_samples():
    original = [
        metric("fam", "help with \\ and\nnewline", None),
        metric("s", "S", 1.5, {"path": 'C:\\n"x"}', "nl": "a\nb"}),
        metric("empty", "", 2, {"l": ""}),
    ]
    text = render_metrics(original)
    assert '# HELP fam help with \\\\ and\\nnewline' in text
    assert 's{path="C:\\\\n\\"x\\"}",nl="a\\nb"} 1.5' in text
    parsed = parse_metrics(text)
    assert parsed == [
        Metric("fam", "help with \\ and\nnewline", None, {}, "gauge"),
        Metric("s", "S", 1.5, {"path": 'C:\\n"x"}', "nl": "a\nb"}, "gauge"),
        Metric("empty", "", 2, {"l": ""}, "gauge"),
    ]


def test_parse_is_strict_and_tolerates_comments_timestamps_and_undeclared():
    parsed = parse_metrics("# a comment\n\nraw 3 1700000000\n# TYPE c counter\nc 1\n")
    assert parsed == [Metric("raw", "", 3, {}, "untyped"), Metric("c", "", 1, {}, "counter")]
    assert math.isnan(parse_metrics("x NaN\n")[0].value)
    assert parse_metrics("x +Inf\n")[0].value == math.inf
    for bad in ("garbage line", "x{a=1} 2", 'x{a="1"', "x 1 2 3", "x abc", "# TYPE x weird",
                'x{a="1"b="2"} 2', "x 1_000", "x infinity", "x nan", "x inf", "x 0x10",
                "x 1e", "x ."):
        with pytest.raises(ValueError):
            parse_metrics(bad + "\n")


def test_value_grammar_is_the_exposition_formats():
    text = "a 1\nb -2\nc 1.5\nd -1e3\ne +.5\nf 2.\ng 1E-2\n"
    values = [m.value for m in parse_metrics(text)]
    assert values == [1, -2, 1.5, -1000.0, 0.5, 2.0, 0.01]
    assert isinstance(values[0], int) and isinstance(values[2], float)


def test_unescape_is_a_left_to_right_scan():
    parsed = parse_metrics('x{p="a\\\\nb"} 1\n')
    assert parsed[0].labels == {"p": "a\\nb"}


def test_write_metrics_is_0644_under_umask_077(tmp_path, umask_077):
    target = tmp_path / "m.prom"
    write_metrics(target, [metric("a", "A", 1)])
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o644
    assert parse_metrics(target.read_text()) == [Metric("a", "A", 1, {}, "gauge")]

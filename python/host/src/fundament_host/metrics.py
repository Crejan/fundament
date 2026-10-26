"""Textfile metrics: render a family-grouped exposition and read it back strictly.

Interleaved families or a duplicate HELP make the collector drop the whole file; Python's
`nan`/`inf` spelling makes it unparseable; a half-read file on the halt path must not
read as "no supply". Rendering groups by family and refuses a second declaration that
differs; the parser fails the whole file on any bad line. `value=None` declares a family
without a sample, so an alert sees an absent series instead of a sentinel number.
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .files import atomic_write

_NAME = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")
_LABEL = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")
_KINDS = ("gauge", "counter", "untyped")
_SAMPLE = re.compile(
    r"^(?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(?P<labels>.*)\})?\s+(?P<value>\S+)"
    r"(?:\s+(?P<ts>-?\d+))?\s*$")
_VALUE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_HELP = re.compile(r"^# HELP (?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*)(?: (?P<text>.*))?$")
_TYPE = re.compile(r"^# TYPE (?P<name>[a-zA-Z_:][a-zA-Z0-9_:]*) (?P<kind>\w+)$")


@dataclass(frozen=True)
class Metric:
    name: str
    help: str
    value: float | int | bool | None
    labels: dict[str, str] = field(default_factory=dict)
    kind: str = "gauge"


def metric(name: str, help: str, value: float | int | bool | None,
           labels: Mapping[str, str] | None = None, *, kind: str = "gauge") -> Metric:
    """One sample (or, with `value=None`, a family declared without a sample)."""
    if not _NAME.fullmatch(name):
        raise ValueError(f"metric name {name!r} is not valid")
    if labels is not None and not isinstance(labels, Mapping):
        raise ValueError("labels must be a mapping")
    if kind not in _KINDS:
        raise ValueError(f"metric kind {kind!r} is not one of {_KINDS}")
    if value is not None and not isinstance(value, int | float):
        raise ValueError(f"metric value {value!r} is not a number")
    clean: dict[str, str] = {}
    for key, text in (labels or {}).items():
        if not _LABEL.fullmatch(key):
            raise ValueError(f"label name {key!r} is not valid")
        clean[key] = str(text)
    return Metric(name, help, value, clean, kind)


def _escape_label(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _escape_help(text: str) -> str:
    return text.replace("\\", "\\\\").replace("\n", "\\n")


def _format_value(value: float | int | bool) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if math.isnan(value):
        return "NaN"
    if math.isinf(value):
        return "+Inf" if value > 0 else "-Inf"
    if value.is_integer():
        return str(int(value))
    return repr(value)


def render_metrics(metrics: Iterable[Metric]) -> str:
    """The exposition text, every sample under one HELP and one TYPE per family."""
    families: dict[str, tuple[str, str, list[Metric]]] = {}
    for sample in metrics:
        if sample.name in families:
            help_text, kind, samples = families[sample.name]
            if (help_text, kind) != (sample.help, sample.kind):
                raise ValueError(f"{sample.name}: declared twice with different help or type")
            samples.append(sample)
        else:
            families[sample.name] = (sample.help, sample.kind, [sample])
    lines: list[str] = []
    for name, (help_text, kind, samples) in families.items():
        lines.append(f"# HELP {name} {_escape_help(help_text)}")
        lines.append(f"# TYPE {name} {kind}")
        for sample in samples:
            if sample.value is None:
                continue
            labels = ",".join(f'{key}="{_escape_label(text)}"'
                              for key, text in sample.labels.items())
            lines.append(f"{name}{{{labels}}} {_format_value(sample.value)}" if labels
                         else f"{name} {_format_value(sample.value)}")
    return "".join(f"{line}\n" for line in lines)


def write_metrics(path: str | os.PathLike, metrics: Iterable[Metric]) -> None:
    atomic_write(path, render_metrics(metrics), mode=0o644)


def _unescape(text: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append({"n": "\n", '"': '"', "\\": "\\"}.get(nxt, "\\" + nxt))
            i += 2
            continue
        out.append(char)
        i += 1
    return "".join(out)


def _parse_labels(text: str) -> dict[str, str]:
    labels: dict[str, str] = {}
    pos = 0
    text = text.strip()
    while pos < len(text):
        match = _LABEL.match(text, pos)
        if not match:
            raise ValueError(f"bad label at {text[pos:]!r}")
        key = match.group()
        pos = match.end()
        if text[pos:pos + 2] != '="':
            raise ValueError(f"bad label value at {text[pos:]!r}")
        pos += 2
        start = pos
        while pos < len(text):
            if text[pos] == "\\":
                pos += 2
                continue
            if text[pos] == '"':
                break
            pos += 1
        if pos >= len(text):
            raise ValueError(f"unterminated label value at {text[start:]!r}")
        labels[key] = _unescape(text[start:pos])
        pos += 1
        if pos < len(text):
            if text[pos] != ",":
                raise ValueError(f"bad label separator at {text[pos:]!r}")
            pos += 1
    return labels


def _parse_value(text: str) -> float | int:
    if text == "NaN":
        return math.nan
    if text in ("+Inf", "Inf"):
        return math.inf
    if text == "-Inf":
        return -math.inf
    if not _VALUE.fullmatch(text):
        raise ValueError(f"bad value {text!r}")
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    return float(text)


def parse_metrics(text: str) -> list[Metric]:
    """The strict inverse of `render_metrics`; any line it cannot read fails the whole text."""
    helps: dict[str, str] = {}
    kinds: dict[str, str] = {}
    order: list[str] = []
    samples: dict[str, list[tuple[dict[str, str], float | int]]] = {}
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            if match := _HELP.match(line):
                name = match.group("name")
                helps[name] = _unescape(match.group("text") or "")
                if name not in order:
                    order.append(name)
            elif match := _TYPE.match(line):
                name, kind = match.group("name"), match.group("kind")
                if kind not in _KINDS:
                    raise ValueError(f"line {number}: unknown type {kind!r}")
                kinds[name] = kind
                if name not in order:
                    order.append(name)
            continue
        match = _SAMPLE.match(line)
        if not match:
            raise ValueError(f"line {number}: cannot parse {raw!r}")
        name = match.group("name")
        labels = _parse_labels(match.group("labels") or "")
        value = _parse_value(match.group("value"))
        if name not in order:
            order.append(name)
        samples.setdefault(name, []).append((labels, value))
    result: list[Metric] = []
    for name in order:
        help_text = helps.get(name, "")
        kind = kinds.get(name, "untyped")
        if name not in samples:
            result.append(Metric(name, help_text, None, {}, kind))
        for labels, value in samples.get(name, []):
            result.append(Metric(name, help_text, value, labels, kind))
    return result

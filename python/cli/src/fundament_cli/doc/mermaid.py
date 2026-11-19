"""Mermaid flowcharts as text: stable node ids, quoted labels, no layout of our own.

A diagram is built from nodes and edges and rendered sorted, so two builds of one model are
byte-equal and a diff of two builds shows what the model changed.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

_ID = re.compile(r"[^A-Za-z0-9_]")
# Mermaid reads these inside a quoted label; the entity keeps the text readable.
_ESCAPE = {'"': "#quot;", "<": "#lt;", ">": "#gt;"}
# An allowed edge is a plain arrow; a block ends in a cross and is dotted, so it reads apart
# from an allow in colour-blind print too.
ARROWS = {"allow": "-->", "deny": "-.-x", "reject": "-.-x", "link": "---"}
CLASSES = {
    "segment": "fill:#eef6ff,stroke:#3b82f6",
    "host": "fill:#f5f5f4,stroke:#57534e",
    "service": "fill:#ecfdf5,stroke:#059669",
    "group": "fill:#fefce8,stroke:#ca8a04",
    "external": "fill:#fdf2f8,stroke:#db2777,stroke-dasharray:4 2",
    "share": "fill:#f5f3ff,stroke:#7c3aed",
}


def node_id(kind: str, name: str) -> str:
    """`<kind>_<name>` with every other character an underscore; a digest keeps two names
    apart that would read alike."""
    base = f"{kind}_{_ID.sub('_', name)}"
    if _ID.sub("_", name) != name:
        base += "_" + hashlib.sha256(f"{kind}:{name}".encode()).hexdigest()[:6]
    return base


def label(*lines: str) -> str:
    text = "<br/>".join("".join(_ESCAPE.get(c, c) for c in line) for line in lines if line)
    return f'"{text}"'


@dataclass
class Diagram:
    direction: str = "LR"
    nodes: dict[str, tuple[str, str]] = field(default_factory=dict)  # id -> (spec, class)
    edges: set[tuple[str, str, str, str]] = field(default_factory=set)

    def node(self, kind: str, name: str, *lines: str, css: str | None = None) -> str:
        nid = node_id(kind, name)
        self.nodes.setdefault(nid, (f"{nid}[{label(*(lines or (name,)))}]", css or kind))
        return nid

    def edge(self, a: str, b: str, text: str = "", action: str = "allow") -> None:
        self.edges.add((a, b, action, text))

    def render(self) -> str:
        out = [f"flowchart {self.direction}"]
        out += [f"  {self.nodes[nid][0]}" for nid in sorted(self.nodes)]
        for a, b, action, text in sorted(self.edges):
            arrow = ARROWS[action]
            out.append(f"  {a} {arrow}|{label(text)}| {b}" if text else f"  {a} {arrow} {b}")
        used = sorted({css for _, css in self.nodes.values() if css in CLASSES})
        out += [f"  classDef {css} {CLASSES[css]}" for css in used]
        for css in used:
            members = sorted(n for n, (_, c) in self.nodes.items() if c == css)
            out.append(f"  class {','.join(members)} {css}")
        return "\n".join(out)

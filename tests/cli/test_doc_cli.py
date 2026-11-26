"""`fundament doc`: each generator's pages of the fixture sites equal their snapshot, every
Mermaid block is well formed, the appliance page is its converge plan, and the drift check
finds an input no role declares.

A changed model or template changes a snapshot on purpose: rebuild them with
`FUNDAMENT_DOC_SNAPSHOTS=update make test` and read the diff.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest

from fundament_cli import doc
from fundament_cli.check import check
from fundament_cli.doc import reference
from fundament_cli.doc.mermaid import label
from fundament_model import load_site
from fundament_model.bindings import bind_opnsense_converge

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
SNAPSHOTS = Path(__file__).resolve().parent / "doc_snapshots"
FIXTURES = ("example", "example-two", "example-hosted")
UPDATE = os.environ.get("FUNDAMENT_DOC_SNAPSHOTS") == "update"

_NODE = re.compile(r'^  ([A-Za-z0-9_]+)\["[^"]*"\]$')
_EDGE = re.compile(r'^  ([A-Za-z0-9_]+) (-->|-\.-x|---)(\|"[^"]*"\|)? ([A-Za-z0-9_]+)$')
_CLASS = re.compile(r'^  (classDef [a-z]+ [^"|]+|class [A-Za-z0-9_,]+ [a-z]+)$')


@pytest.fixture(scope="module")
def sites():
    return {name: load_site(SITES / name) for name in FIXTURES}


def _joined(pages: dict[str, str]) -> str:
    return "".join(f"<!-- {path} -->\n{text}" for path, text in sorted(pages.items()))


@pytest.mark.parametrize("generator", sorted(doc.GENERATORS))
@pytest.mark.parametrize("name", FIXTURES)
def test_a_generator_renders_its_snapshot(sites, name, generator):
    text = _joined(doc.GENERATORS[generator](doc.environment(), sites[name]))
    snapshot = SNAPSHOTS / name / f"{generator}.md"
    if UPDATE:
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(text)
    assert text == snapshot.read_text(), f"rebuild with FUNDAMENT_DOC_SNAPSHOTS=update: {snapshot}"


SOURCES = """| Ref | Source |
|---|---|
| `host/fw/root-password-hash` | Set at the appliance's console on delivery |
| `host/retired9/wifi-psk` | The old access point's label |
"""


@pytest.mark.parametrize("name", FIXTURES)
def test_the_handbook_renders_its_snapshot(sites, name, tmp_path):
    """The start page, secrets, operations and findings. `example` with the product's docs
    at hand, so its links are drawn, and two of its hand-written pages, from a copy outside
    git; the others from their checkout with plain names."""
    _, findings = check(SITES / name, None)
    site_dir = SITES / name
    if name == "example":
        site_dir = tmp_path / name
        shutil.copytree(SITES / name, site_dir)
        (site_dir / "doc").mkdir()
        (site_dir / "doc" / "handover.md").write_text("# Handover\n")
        (site_dir / "doc" / "secrets-sources.md").write_text(SOURCES)
    links = doc.handbook.Links(doc.handbook.product_pages() if name == "example" else None)
    text = _joined(doc.site_handbook(doc.environment(), sites[name], site_dir, findings,
                                     ROOT / "collections", links, []))
    snapshot = SNAPSHOTS / name / "handbook.md"
    if UPDATE:
        snapshot.write_text(text)
    assert text == snapshot.read_text(), f"rebuild with FUNDAMENT_DOC_SNAPSHOTS=update: {snapshot}"


def mermaid_problems(text: str) -> list[str]:
    """No Mermaid library parses in Python: the shape the generator promises, checked line
    by line, and every edge between declared nodes."""
    problems = []
    for block in re.findall(r"```mermaid\n(.*?)\n```", text, re.S):
        lines = block.splitlines()
        if lines[0] != "flowchart LR":
            problems.append(f"header {lines[0]!r}")
        nodes = {m.group(1) for line in lines if (m := _NODE.match(line))}
        for line in lines[1:]:
            if _NODE.match(line) or _CLASS.match(line):
                continue
            edge = _EDGE.match(line)
            if edge is None:
                problems.append(f"line {line!r}")
            elif not {edge.group(1), edge.group(4)} <= nodes:
                problems.append(f"edge to an undeclared node {line!r}")
    return problems


@pytest.mark.parametrize("name", FIXTURES)
def test_every_diagram_is_well_formed(sites, name):
    for generator in doc.GENERATORS.values():
        for path, text in generator(doc.environment(), sites[name]).items():
            assert mermaid_problems(text) == [], path


def test_a_block_is_drawn_apart_and_a_label_cannot_break_out(sites):
    flows = doc.flows(doc.environment(), sites["example"])["flows/general.md"]
    assert '-.-x|"DENY visitors-not-admin: any"| segment_admin' in flows
    quoted = label('a "quoted" <name>')
    assert mermaid_problems(f"```mermaid\nflowchart LR\n  a[{quoted}]\n```") == []


def test_the_appliance_page_is_its_converge_plan(sites):
    """Every rule item the binding derives, in its sequence, and nothing else."""
    site = sites["example"]
    items = bind_opnsense_converge(site, "fw")["opnsense_converge_items"]
    page = doc.firewall(doc.environment(), site)["firewall/fw.md"]
    rows = [line for line in page.split("## Rules", 1)[1].split("\n## ", 1)[0].splitlines()
            if re.match(r"^\| \d+ \|", line)]
    assert [r.split(" | ")[-1].rstrip(" |") for r in rows] == \
        [i["description"] for i in items["rule"]]


def test_the_command_writes_the_tree_and_the_navigation(tmp_path, capsys):
    site = tmp_path / "example"
    site.symlink_to(SITES / "example")
    assert doc.main([str(site), "--out", str(tmp_path / "out")]) == 0
    out = tmp_path / "out"
    config = (out / "zensical.toml").read_text()
    assert (out / "docs" / "product" / "converge" / "index.md").is_file()
    for page in ("index.md", "secrets.md", "operations.md", "hosts/fw.md", "firewall/fw.md",
                 "findings.md", "reference/roles/linux/base.md", "reference/drift.md"):
        assert (out / "docs" / page).is_file(), page
        assert f'"{page}"' in config, page
    assert "None." in (out / "docs" / "reference" / "drift.md").read_text()


def test_drift_names_an_input_no_role_declares(tmp_path):
    roles = reference.roles(ROOT / "collections")
    (tmp_path / "x.md").write_text(
        "## What a site provides\n\n| What |\n|---|\n| `fail2ban_bantime`, `fail2ban_nonesuch` |\n"
        "\n## Other\n\n| `fail2ban_elsewhere` |\n")
    assert reference.drift(tmp_path, roles) == [
        {"page": "x.md", "line": 5, "input": "fail2ban_nonesuch", "role": "fail2ban"}]

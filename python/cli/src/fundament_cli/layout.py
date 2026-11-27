"""The fixed layout of a site's hand-written pages: its `README.md` and the pages under
`<site>/doc/`, what only a human knows; and its `Makefile`, the release's text unchanged.
`fundament check` lists a file the site lacks, a Makefile that differs from the release's, a
`stop` slot `secrets-sources.md` gives no source and a row there that names no slot; never a
refusal. The definition: `doc/operate/site-pages.md`. No value is read and no store opened.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fundament_model import ModelError
from fundament_model.entities import Site
from fundament_model.secret_site import view

DIR = "doc"
SOURCES_FILE = "secrets-sources.md"
HANDOVER_FILE = f"{DIR}/handover.md"
# Each file by its path in the site directory.
LAYOUT = (("README.md", "What the site is, its basic commands, where things are and where "
           "state lives instead"),
          (HANDOVER_FILE, "Contacts, contracts, costs, the store custodian, physical facts, "
           "where controller state and the store key live"),
          (f"{DIR}/by-hand.md", "What is done by hand, outside any run"),
          (f"{DIR}/decisions.md", "The site's dated decisions"),
          (f"{DIR}/{SOURCES_FILE}", "Per slot where its value comes from, no values"))
# The definition, in the release's docs.
PAGE = "operate/site-pages.md#the-fixed-layout"
# The site's Makefile: one text for every site, the release's own.
MAKEFILE = "Makefile"
MAKEFILE_TEMPLATE = Path(__file__).with_name("site") / MAKEFILE
MAKEFILE_PAGE = "operate/site-pages.md#the-site-makefile"
TEMPLATE_OPTION = "--makefile-template"


def layout(site_dir: Path) -> list[dict[str, Any]]:
    """Each file of the layout, whether the site has it; `path` is its page in the tree."""
    return [{"name": name, "what": what, "path": f"site/{name}",
             "present": (site_dir / name).is_file()} for name, what in LAYOUT]


def makefile_problem(site_dir: Path) -> str | None:
    """Why the site's Makefile is not the release's, or None: missing, or another text."""
    path = site_dir / MAKEFILE
    fix = (f"`fundament check {TEMPLATE_OPTION} > {MAKEFILE}` in the site directory writes "
           f"the release's ({MAKEFILE_PAGE})")
    if not path.is_file():
        return f"{MAKEFILE} is missing: help, init, check, doc and slots for the site; {fix}"
    if path.read_bytes() != MAKEFILE_TEMPLATE.read_bytes():
        return f"{MAKEFILE} differs from the release's site Makefile; {fix}"
    return None


def sources(site_dir: Path) -> dict[str, str] | None:
    """`secrets-sources.md`: ref -> source, from the first two cells of each table row; None
    where the site has no such file. A header row (`Ref`) and the separator are skipped."""
    path = site_dir / DIR / SOURCES_FILE
    if not path.is_file():
        return None
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or len(cells) < 2:
            continue
        ref = cells[0].strip("`").strip()
        if not ref or ref.lower() == "ref" or set(ref) <= set("-: "):
            continue
        out[ref] = cells[1]
    return out


def problems(site: Site, site_dir: Path) -> list[str]:
    """One line per missing file, for a Makefile not the release's, per `stop` slot without
    a source row and per row that names no slot; the rows are compared only where the file is
    there."""
    out = [f"{f['name']} is missing: {f['what'][0].lower()}{f['what'][1:]} ({PAGE})"
           for f in layout(site_dir) if not f["present"]]
    if makefile := makefile_problem(site_dir):
        out.append(makefile)
    stated = sources(site_dir)
    if stated is None:
        return out
    where = f"{DIR}/{SOURCES_FILE}"
    try:
        slots = view(site, site_dir).slots
    except ModelError as exc:
        return out + [f"{where} not compared, the slots do not derive: {p}"
                      for p in exc.problems]
    out += [f"{where} has no row for slot {d.ref} (gate stop): where its value comes from "
            f"({PAGE})" for d in sorted(slots, key=lambda d: d.ref)
            if d.slot.gate == "stop" and d.ref not in stated]
    refs = {d.ref for d in slots}
    out += [f"{where} row {ref} names no slot of the site" for ref in sorted(stated)
            if ref not in refs]
    return out

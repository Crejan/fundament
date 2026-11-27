"""`note`: a model entry's text for the site's readers, a sentence or two of Markdown, or a link
to a longer page under the site's own `doc/`. Hosts, segments, services, source groups, flows
and persons take one; `fundament doc` shows it where the entry is shown, and nothing else
reads it. A relative link is written from the site directory (`doc/racks.md#row-b`) and names
a Markdown page under `doc/`; a URL stays as written.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import Path

from .entities import Site

# A Markdown link's target; the handbook's resolver reads links with the same pattern.
LINK = re.compile(r"\]\(([^)\s]+)\)")
URL = re.compile(r"[a-z][a-z0-9+.-]*:")
DOC = "doc/"


def relative_links(text: str) -> list[str]:
    """The link targets of a note that are no URL: paths from the site directory."""
    return [t for t in LINK.findall(text) if not URL.match(t)]


def _problem(site_dir: Path, target: str) -> str | None:
    path = posixpath.normpath(target.partition("#")[0] or ".")
    if target.startswith("/") or not path.startswith(DOC) or not path.endswith(".md"):
        return "outside the site's doc/; a note links a Markdown page under doc/ or a URL"
    if not (site_dir / path).is_file():
        return "no such page under the site's doc/"
    return None


def notes(site: Site) -> list[tuple[str, str]]:
    """(the entry as a problem names it, its note) of every entry with a note."""
    kinds = (("host", site.hosts), ("segment", site.segments), ("service", site.services),
             ("source group", site.groups), ("flow", {f.name: f for f in site.flows}),
             ("person", site.persons))
    return [(f"{kind} {name}", entry.note) for kind, entries in kinds
            for name, entry in sorted(entries.items()) if entry.note]


def check_notes(site: Site, site_dir: Path) -> list[str]:
    """Each relative link of a note that leaves the site's `doc/` or names no page there."""
    return [f"{where}: note links {target}: {problem}" for where, note in notes(site)
            for target in relative_links(note)
            if (problem := _problem(site_dir, target)) is not None]

"""Where each entry of the site has its page in the tree, and the link to it from another page:
every mention of an entry that has a page is a link, relative, so the tree works offline.

A host and a segment have a page of their own. A service, a person, a source group, an
identity group and a flow have a row, whose first cell carries the entry's anchor
(`<a id="flow-<name>"></a>`) on its home page. A flow's home is its category's page, else the
index's table of the covered flows, else the page of the implicit flows. A product role links
its reference page; a site role, class, type, profile and hardware row its entry on the
site catalogue page. A note's relative links, written from the site
directory, point at the site's pages the tree copies under `site/`.
"""

from __future__ import annotations

import posixpath
import re
from typing import Any

from fundament_model import all_flows, persons, product_catalogue, rendered_flows
from fundament_model.derived import implicit_flows
from fundament_model.entities import Catalogue, Ref, Site
from fundament_model.notes import LINK, URL

from .reference import NAMESPACE

SITE_TREE = "site/"
NETWORK = "network/"
FLOWS = "flows/"
FLOW_INDEX = f"{FLOWS}index.md"
IMPLICIT = f"{FLOWS}implicit.md"
# A flow without a `category` is drawn under its derivation's origin, a declared one here.
UNCATEGORISED = "general"
CATALOGUE_PAGE = "site-catalogue.md"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "page"


def anchor(kind: str, name: str) -> str:
    return f"{kind}-{slug(name)}"


def category(flow: Any) -> str:
    return flow.category or flow.origin or UNCATEGORISED


def site_markdown(text: str, page: str) -> str:
    """Markdown the site wrote (a note, an acknowledged finding's reason) as `page` shows it:
    a link written relative to the site directory (`doc/racks.md#row-b`) points at the copy
    under `site/`; a URL or an anchor stays as written."""
    here = posixpath.dirname(page) or "."

    def one(m: re.Match[str]) -> str:
        target = m.group(1)
        if target.startswith(("#", "/")) or URL.match(target):
            return m.group(0)
        path, sep, fragment = target.partition("#")
        return f"]({posixpath.relpath(SITE_TREE + path, here)}{sep}{fragment})"
    return LINK.sub(one, text)


def beneath(site: Site) -> Catalogue:
    """The catalogue beneath the site's own rows, which the tree's catalogue reference
    renders: its origin's (over the product's), else the product's."""
    return site.origin.catalogue if site.origin is not None else product_catalogue()


def catalogue_homes(site: Site) -> dict[tuple[str, str], str]:
    """The site's own class, type, profile, hardware row and site role, on the catalogue
    page: the entries the merged catalogue holds beyond the product's and its origin's."""
    own = site.catalogue
    base = beneath(site)
    out = {}
    for kind, mine, product in (("class", own.classes, base.classes),
                                ("type", own.service_types, base.service_types),
                                ("profile", own.profiles, base.profiles),
                                ("hardware", own.hardware, base.hardware)):
        out |= {(kind, n): f"{CATALOGUE_PAGE}#{anchor(kind, n)}" for n in mine
                if n not in product}
    return out | {("role", n): f"{CATALOGUE_PAGE}#{anchor('role', n)}"
                  for n, r in own.roles.items() if r.site and not r.origin}


def homes(site: Site) -> dict[tuple[str, str], str]:
    """(kind, name) -> the page, and the anchor on it, where the entry is shown."""
    out = {("host", h): f"hosts/{h}.md" for h in site.hosts}
    out |= {("segment", s): f"{NETWORK}{s}.md" for s in site.segments}
    out |= {("service", s): f"services.md#{anchor('service', s)}" for s in site.services}
    out |= {("person", p.login): f"people.md#{anchor('person', p.login)}" for p in persons(site)}
    out |= {("group", g): f"{FLOW_INDEX}#{anchor('group', g)}" for g in site.groups}
    out |= {("identity", g): f"people.md#{anchor('identity', g)}" for g in site.identity.groups}
    out |= catalogue_homes(site)
    rendered = rendered_flows(site)
    out |= {("flow", f.name): f"{FLOWS}{slug(category(f))}.md#{anchor('flow', f.name)}"
            for f in rendered}
    names = {f.name for f in rendered}
    out |= {("flow", f.name): f"{FLOW_INDEX}#{anchor('flow', f.name)}"
            for f in all_flows(site) if f.name not in names}
    for i in implicit_flows(site):
        out.setdefault(("flow", i.flow.name), f"{IMPLICIT}#{anchor('flow', i.flow.name)}")
    return out


class Entries:
    """The site's entries with a page; `at(page)` links from one page of the tree."""

    def __init__(self, site: Site | None):
        self.homes = homes(site) if site is not None else {}

    def at(self, page: str) -> Linker:
        return Linker(self.homes, page)


class Linker:
    """Links from one page to the entries' pages. `home` marks the row an entry's anchor
    stands in; any other mention is a link."""

    def __init__(self, homes: dict[tuple[str, str], str], page: str):
        self.homes = homes
        self.here = page
        self.placed: set[str] = set()

    def target(self, kind: str, name: str) -> str | None:
        if kind == "role":
            parts = name.split(".")
            if len(parts) == 3 and parts[0] == NAMESPACE:
                return f"reference/roles/{parts[1]}/{parts[2]}.md"
        return self.homes.get((kind, name))

    def __call__(self, kind: str, name: str, text: str | None = None) -> str:
        label = name if text is None else text
        target = self.target(kind, name)
        if target is None:
            return label
        path, _, fragment = target.partition("#")
        if path == self.here:
            return f"[{label}](#{fragment})" if fragment else label
        rel = posixpath.relpath(path, posixpath.dirname(self.here) or ".")
        return f"[{label}]({rel}{'#' if fragment else ''}{fragment})"

    def home(self, kind: str, name: str, text: str | None = None) -> str:
        """The entry's anchor and name where this page is its home, once; else a link."""
        target = self.target(kind, name) or ""
        path, _, fragment = target.partition("#")
        if path != self.here or not fragment or fragment in self.placed:
            return self(kind, name, text)
        self.placed.add(fragment)
        return f'<a id="{fragment}"></a>{name if text is None else text}'

    def page(self, path: str, text: str) -> str:
        """A link to another page of the tree, by its path there."""
        if path == self.here:
            return text
        return f"[{text}]({posixpath.relpath(path, posixpath.dirname(self.here) or '.')})"

    def many(self, kind: str, names: Any) -> str:
        return ", ".join(self(kind, n) for n in names)

    def ref(self, ref: Ref | None) -> str:
        """A flow's end as `views.ref_text` names it, its entry linked."""
        if ref is None:
            return "-"
        if ref.kind == "internet":
            return ref.name
        kind = {"segment": "segment", "portal": "segment", "host": "host",
                "service": "service", "group": "group"}.get(ref.kind)
        if kind is not None:
            return f"{ref.kind} {self(kind, ref.name)}"
        if ref.kind in ("address", "interface"):
            host, _, rest = ref.name.partition("/")
            tail = self("segment", rest) if ref.kind == "address" else rest
            return f"{ref.kind} {self('host', host)}/{tail}"
        return f"{ref.kind} {ref.name}"

    def note(self, text: str | None) -> str:
        return site_markdown(text, self.here) if text else ""

    def cell(self, kind: str, value: Any) -> Any:
        """A table cell's value by its column's kind: an entry or a list of them, `home:` an
        entry whose anchor the row carries, `ref` a flow's end, `note` the site's Markdown."""
        if kind == "ref":
            return self.ref(value)
        if kind == "note":
            return self.note(value)
        if kind.startswith("home:"):
            return self.home(kind.removeprefix("home:"), value)
        if isinstance(value, list | tuple):
            return self.many(kind, value)
        return self(kind, value)

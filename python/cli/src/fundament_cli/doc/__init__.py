"""`fundament doc [SITE_DIR] [--out DIR] [--build | --serve [--port N]]`: the site's
documentation from its model. `fundament doc --reference-only`: the product reference of the
installed release alone. `fundament doc --audience users`: the site's user guide (`users`), a
tree of its own, default `.cache/doc-users`.

Markdown pages with Mermaid diagrams into `DIR/docs`, a `zensical.toml` with the navigation
beside them, and with `--build` the static site into `DIR/site` (zensical, the `docs` extra
of fundament-cli). Never into the site's tracked files: the default is `.cache/doc` of the
working directory. `--serve` builds and serves the tree on localhost until Ctrl-C, by default
in the user's cache (`serve_dir`), outside every checkout. Each generator renders from the
loaded site alone, sorted, so a diff of two builds is a diff of two models. The start page
is the site's handbook (`handbook`): what the site is, its hosts by tier, the secret slots,
the operations and the findings by source. The site's own pages (every Markdown file beside
`site.yml`, and `doc/`) are copied as they are and linked from it; so are the release's own
docs under `product/` (`release.doc_root()`: the wheel carries them), their links pointed at
the tree's pages. With `--reference-only` no site is read: the roles, playbooks and catalogue
of the release, for a reader whose site does not load yet. Exit 0, 2 when the site does not
load, zensical is missing, or the build or the server fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment, PackageLoader, StrictUndefined

from fundament_model import ModelError, load_site, persons
from fundament_model.entities import Site
from fundament_model.firewalls import firewall_role
from fundament_model.origin import visitor_trust
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import site_directory

from .. import acknowledged
from ..check import check
from ..converge import play, release
from ..converge.errors import OK, USAGE
from ..layout import HANDOVER_FILE
from . import handbook, links, places, reach, reference, sitecatalogue, users, views
from .links import CATALOGUE_PAGE, Entries, Linker, slug

# The site's hand-written pages, copied under site/ as they are: every Markdown file beside
# site.yml (README, RUNBOOK, PRODUCT-GAPS and what they link) and its doc/ tree.
HANDWRITTEN_DIR = "doc"
DEFAULT_OUT = Path(".cache", "doc")
# Who reads the tree: the site's administrators (the handbook) or its users (the user guide).
AUDIENCES = ("admins", "users")
Pages = dict[str, str]


# A cell longer than this is a count; its text follows the table as a list item.
CELL_LIMIT = 300
_ANCHOR = re.compile(r'<a id="[^"]*"></a>')


def _cell(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else ""
    if isinstance(value, list | tuple):
        value = ", ".join(map(str, value))
    text = "" if value is None else str(value)
    return " ".join(text.split()).replace("|", "\\|")


def _table(rows: list[dict[str, Any]], columns: list[tuple[str, ...]],
           link: Linker | None = None) -> str:
    """Rows as a Markdown table; a column every row leaves empty is left out. A column's
    third element is the kind of entry its cells name, linked from `link`'s page
    (`Linker.cell`)."""
    def show(row: dict[str, Any], column: tuple[str, ...]) -> str:
        value = row.get(column[0])
        if len(column) > 2 and link is not None and value not in (None, "", [], ()):
            value = link.cell(column[2], value)
        return _cell(value)
    cols = [c for c in columns if any(_cell(r.get(c[0])) for r in rows)]
    if not rows or not cols:
        return "None."
    out = ["| " + " | ".join(c[1] for c in cols) + " |", "|" + "---|" * len(cols)]
    long: list[str] = []
    for row in rows:
        cells = [show(row, c) for c in cols]
        for i, text in enumerate(cells[1:], start=1):
            if len(text) > CELL_LIMIT:
                label = _ANCHOR.sub("", cells[0])
                long.append(f"- {label}, {cols[i][1]}: {text}")
                count = text.count(", ") + 1
                cells[i] = (f"{count} entries, " if count > 1 else "") + "listed below the table"
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out + ["", *long] if long else out)


def environment() -> Environment:
    env = Environment(loader=PackageLoader("fundament_cli.doc", "templates"),
                      undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True,
                      keep_trailing_newline=True, autoescape=False)
    env.filters.update(table=_table, cell=_cell, sentence=users.sentence)
    return env


def _render(env: Environment, template: str, **context: Any) -> str:
    return env.get_template(template).render(**context).rstrip("\n") + "\n"


# --- generators: site -> {path under docs/: page} -------------------------------------------

def network(env: Environment, site: Site) -> Pages:
    entries = Entries(site)
    index = entries.at(f"{links.NETWORK}index.md")
    pages = {f"{links.NETWORK}index.md": _render(
        env, "network.md.j2", segments=views.segments(site), link=index,
        segment_diagram=views.segment_diagram(site),
        tunnel_diagram=views.tunnel_diagram(site))}
    for name in sorted(site.segments):
        page = f"{links.NETWORK}{name}.md"
        link = entries.at(page)
        pages[page] = _render(env, "segment.md.j2", s=views.segment_page(site, name, link),
                              link=link)
    return pages


def flows(env: Environment, site: Site) -> Pages:
    entries = Entries(site)
    cats = views.flow_categories(site)
    pages = {}
    for name, members in cats.items():
        page = f"{links.FLOWS}{slug(name)}.md"
        link = entries.at(page)
        pages[page] = _render(
            env, "flows.md.j2", name=views.flow_title(name), what=views.flow_kind_line(name),
            link=link, diagrams=[
                (title, views.flow_diagram(site, part))
                for title, part in views.split_flows(members)],
            rows=views.flow_rows(site, members, link))
    link = entries.at(links.FLOW_INDEX)
    pages[links.FLOW_INDEX] = _render(
        env, "flow-index.md.j2", link=link,
        categories=[(link.page(f"{links.FLOWS}{slug(n)}.md", views.flow_title(n)), len(m),
                     views.flow_kind_line(n)) for n, m in cats.items()],
        rows=views.flow_rows(site, [f for m in cats.values() for f in m], link),
        covered=views.flow_rows(site, views.unrendered(site), link),
        groups=views.source_groups(site))
    link = entries.at(links.IMPLICIT)
    pages[links.IMPLICIT] = _render(env, "implicit.md.j2", link=link,
                                    **views.implicit_rows(site, link))
    return pages


def storage(env: Environment, site: Site) -> Pages:
    link = Entries(site).at("storage.md")
    return {"storage.md": _render(env, "storage.md.j2", diagram=views.storage_diagram(site),
                                  rows=views.storage_rows(site, link), link=link)}


def hosts(env: Environment, site: Site) -> Pages:
    entries = Entries(site)
    pages = {}
    for name in sorted(site.hosts):
        link = entries.at(f"hosts/{name}.md")
        pages[f"hosts/{name}.md"] = _render(env, "host.md.j2", h=views.host_page(site, name, link),
                                            link=link)
    pages["hosts/index.md"] = _render(env, "hosts.md.j2", rows=views.host_rows(site),
                                      retired=[{"name": n, "went": w} for n, w in
                                               sorted(site.names.retired.items())],
                                      trust=visitor_trust(site),
                                      link=entries.at("hosts/index.md"))
    return pages


def firewall(env: Environment, site: Site) -> Pages:
    entries = Entries(site)
    appliances, others = views.firewall_hosts(site)
    pages = {}
    for h in appliances:
        link = entries.at(f"firewall/{h}.md")
        pages[f"firewall/{h}.md"] = _render(env, "appliance.md.j2", host=h, link=link,
                                            plan=views.appliance_plan(site, h, link))
    for h in others:
        pages[f"firewall/{h}.md"] = _render(env, "hostfw.md.j2", host=h,
                                            link=entries.at(f"firewall/{h}.md"),
                                            renderer=firewall_role(site, h) or "no role",
                                            unenforced=views.firewall_state(site, h),
                                            rules=views.host_rules(site, h))
    return pages


def services(env: Environment, site: Site) -> Pages:
    entries = Entries(site)
    served, people = entries.at("services.md"), entries.at("people.md")
    return {"services.md": _render(env, "services.md.j2", link=served,
                                   rows=views.service_rows(site, served)),
            "people.md": _render(env, "people.md.j2", p=views.people(site, people),
                                 link=people, members=places.memberships(site, people))}


GENERATORS: dict[str, Callable[[Environment, Site], Pages]] = {
    "network": network, "flows": flows, "storage": storage, "hosts": hosts,
    "firewall": firewall, "services": services}


def product_reference(env: Environment, collections: Path, doc: Path | None,
                      site: Site | None = None, doc_at: str = handbook.PRODUCT) -> Pages:
    """`doc_at`: where the product docs lie from the tree's root, which the role pages link.
    With `site`, the catalogue is the one beneath the site's own rows, its origin's included,
    and the index points at the site catalogue page."""
    cat = links.beneath(site) if site is not None else None
    roles = reference.roles(collections, cat)
    contract = reference.contracts(doc, doc_at)
    pages = {f"reference/roles/{r['collection']}/{r['name']}.md": _render(
        env, "role.md.j2", r=r, contract=contract.get(r["fqcn"])) for r in roles}
    by_collection: dict[str, list[dict[str, Any]]] = {}
    for r in roles:
        by_collection.setdefault(r["collection"], []).append(r)
    pages["reference/roles/index.md"] = _render(env, "roles.md.j2", count=len(roles),
                                                collections=sorted(by_collection.items()))
    pages["reference/playbooks.md"] = _render(env, "playbooks.md.j2",
                                              playbooks=reference.playbooks(collections))
    pages["reference/drift.md"] = _render(
        env, "drift.md.j2", drift=reference.drift(doc, roles) if doc else None)
    origin = site.origin.info.name if site is not None and site.origin is not None else None
    pages.update(reference.catalogue_pages(env, cat, roles=len(roles),
                                           site_page=site is not None, origin=origin))
    return pages


def checkout_reference(checkout: Path) -> Pages:
    """The product reference of a source checkout, its own `doc/` as the drift source: the
    pages docslint's generated home holds."""
    doc = checkout / "doc"
    return product_reference(environment(), checkout / "collections",
                             doc if doc.is_dir() else None, doc_at="../")


def _title(text: str, fallback: str) -> str:
    return next((line[2:].strip() for line in text.splitlines() if line.startswith("# ")),
                fallback)


def handwritten(site_dir: Path) -> dict[str, Path]:
    """docs path -> the site's own page; the pages for its users go to the user guide alone."""
    out = {f"site/{p.name}": p for p in sorted(site_dir.glob("*.md")) if p.is_file()}
    own = site_dir / HANDWRITTEN_DIR
    if own.is_dir():
        out.update({f"site/{p.relative_to(site_dir).as_posix()}": p
                    for p in sorted(own.rglob("*.md"))
                    if not p.is_relative_to(site_dir / users.OWN_DIR)})
    return out


# The schema file the product's pages link, beside `doc/` in the checkout and in the wheel.
SCHEMA = "model/README.md"
SCHEMA_PAGE = f"{handbook.PRODUCT}site-model.md"
GENERATED = "doc/generated/"
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")
# A checkout path of a page, written in code (`doc/model/roles.md`), which the tree can link.
_PATH_SPAN = re.compile(r"`((?:doc/|model/README)[\w./-]*\.md)(#[\w-]+)?`")
_LINK_OR_PATH = re.compile(f"{_LINK.pattern}|{_PATH_SPAN.pattern}")
_FENCE = re.compile(r"(^```.*?^```[^\n]*$)", re.M | re.S)


def _tree_path(rel: str) -> str | None:
    """The tree page of a file of the product checkout, by its path there; None for one
    outside `doc/` and the schema file."""
    if rel == SCHEMA:
        return SCHEMA_PAGE
    if rel.startswith(GENERATED):
        return rel.removeprefix(GENERATED)
    if rel.startswith("doc/"):
        return handbook.PRODUCT + rel.removeprefix("doc/")
    return None


# A link text that is the target's file name, which the copy shows as the page's title.
_PATH_LABEL = re.compile(r"`?[\w./-]+\.md(#[\w./-]+)?`?")
# The line a product page opens with to name its kind; authoring metadata, not for a reader.
_KIND_MARK = re.compile(r"^\*(Explanation|Task|Reference|Runbook)\.\*\n\n", re.M)


def _relink(text: str, source: str, page: str, available: set[str],
            titles: dict[str, str]) -> str:
    """The relative links of the checkout's `source`, copied to the tree's `page`, pointed at
    the tree's page of their target: `doc/generated/` is the tree's own pages, the schema
    file is `product/site-model.md`. A target the tree lacks keeps its label, unlinked; a
    label that is the target's file name becomes its title; the kind mark under the title is
    dropped; a checkout path in code that is a page of the tree is a link to it."""
    text = _KIND_MARK.sub("", text, count=1)
    def one(m: re.Match[str]) -> str:
        if m.group(3):
            tree = _tree_path(m.group(3))
            if tree is None or tree not in available or tree == page:
                return m.group(0)
            here = posixpath.dirname(page) or "."
            return f"[`{m.group(3)}`]({posixpath.relpath(tree, here)}{m.group(4) or ''})"
        label, target = m.group(1), m.group(2)
        if target.startswith("#") or re.match(r"[a-z][a-z0-9+.-]*:", target):
            return m.group(0)
        path, sep, fragment = target.partition("#")
        tree = _tree_path(posixpath.normpath(posixpath.join(posixpath.dirname(source), path)))
        if tree is None or tree not in available:
            return label
        if _PATH_LABEL.fullmatch(label) and tree in titles:
            label = titles[tree]
        here = posixpath.dirname(page)
        if posixpath.normpath(posixpath.join(here, path)) == tree:
            return f"[{label}]({target})"
        return f"[{label}]({posixpath.relpath(tree, here or '.')}{sep}{fragment})"
    parts = _FENCE.split(text)
    return "".join(p if i % 2 else _LINK_OR_PATH.sub(one, p) for i, p in enumerate(parts))


def site_page(source: Path, site_dir: Path) -> str:
    """A site's page as it is, but for a relative link out of `site_dir` (to another site of
    the repository, say; for the user guide, out of `doc/users/`), which the tree cannot
    carry: its text and the path, plain."""
    root = site_dir.resolve()

    def one(m: re.Match[str]) -> str:
        label, target = m.groups()
        if target.startswith("#") or re.match(r"[a-z][a-z0-9+.-]*:", target):
            return m.group(0)
        path = target.partition("#")[0]
        if (source.parent / path).resolve().is_relative_to(root):
            return m.group(0)
        return f"{label} (`{path}`)"
    parts = _FENCE.split(source.read_text())
    return "".join(p if i % 2 else _LINK.sub(one, p) for i, p in enumerate(parts))


def product_docs(doc: Path | None, available: set[str]) -> Pages:
    """The product's docs under `product/`, so the handbook's links stay inside the tree, and
    the schema file they link; none where no product docs are at hand. `available` are the
    tree's other pages, which links into `doc/generated/` reach."""
    if doc is None:
        return {}
    sources = {f"doc/{p.relative_to(doc).as_posix()}": p for p in sorted(doc.rglob("*.md"))
               if not f"doc/{p.relative_to(doc).as_posix()}".startswith(GENERATED)}
    if (schema := doc.parent / SCHEMA).is_file():
        sources[SCHEMA] = schema
    tree = {rel: _tree_path(rel) or rel for rel in sources}
    adrs = [p for rel, p in sources.items() if rel.startswith(ADR_DIR)]
    index = {ADR_INDEX: adr_index(adrs)} if adrs else {}
    known = available | set(tree.values()) | set(index)
    titles = {tree[rel]: _title(src.read_text(), "") for rel, src in sources.items()}
    return index | {tree[rel]: _relink(src.read_text(), rel, tree[rel], known,
                                       {t: v for t, v in titles.items() if v})
                    for rel, src in sources.items()}


ADR_DIR = "doc/adr/"
# `make docs` writes `doc/generated/adr-index.md` with docslint, outside the product; the tree
# builds its own where the pages' links to it land.
ADR_INDEX = "adr-index.md"


def adr_index(paths: list[Path]) -> str:
    """The copied ADRs by their front matter, oldest first: what the pages' links to the
    generated index expect."""
    rows = []
    for path in paths:
        head = path.read_text().split("---", 2)
        meta = yaml.safe_load(head[1]) if len(head) == 3 and not head[0].strip() else None
        if isinstance(meta, dict):
            rows.append((str(meta.get("date", "")), path.stem, _cell(meta.get("title")),
                         _cell(meta.get("status"))))
    lines = ["# ADR index", "", "The product's decisions, oldest first; a `proposed` one is a "
             "draft.", "", "| ADR | Date | Title | Status |", "|---|---|---|---|"]
    lines += [f"| [`{slug_}`]({handbook.PRODUCT}adr/{slug_}.md) | {date} | {title} | {status} |"
              for date, slug_, title, status in sorted(rows)]
    return "\n".join(lines) + "\n"


def site_handbook(env: Environment, site: Site, site_dir: Path, findings: list[str],
                  collections: Path, links: handbook.Links,
                  own: list[tuple[str, str]]) -> Pages:
    """The administrator's pages: the start page, secrets, operations, findings by source.
    `own` is (title, path) of the site's copied pages."""
    entries = Entries(site)
    secrets = handbook.secrets(site, site_dir, entries.at("secrets.md"))
    found = acknowledged.review(findings, acknowledged.entries(site_dir))
    pages_layout = handbook.layout(site_dir)
    layout = {f["path"] for f in pages_layout}
    shared = {"product": links, "failed": links.task("failed-converge.md"),
              "repin": links.task("repin.md"), "rotate": links.task("rotate-secret.md"),
              "guide": links.task("read-findings.md"),
              "terms": links("model/terms.md", "the terms page")}
    external = handbook.external_providers(site)
    return {
        **({"providers.md": _render(env, "providers.md.j2", rows=external)} if external else {}),
        "index.md": _render(
            env, "handbook.md.j2", s=handbook.start(site, site_dir, entries.at("index.md")),
            link=entries.at("index.md"), tasks=links.tasks(),
            catalogue_page=CATALOGUE_PAGE, entry=links.task("index.md"),
            publish=links.task("publish-user-guide.md"),
            terms=links("model/terms.md", "the terms page"),
            counts={"hosts": handbook.plural(len(site.hosts), "host"),
                    "segments": handbook.plural(len(site.segments), "segment"),
                    "services": handbook.plural(len(site.services), "service"),
                    "flows": handbook.plural(len(views.rendered_flows(site)), "flow"),
                    "findings": len(found.new), "acknowledged": len(found.acknowledged),
                    "slots": handbook.plural(secrets["count"], "slot"),
                    "persons": handbook.plural(len(persons(site)), "person"),
                    "storage": handbook.storage_count(site),
                    "providers": handbook.plural(len(external), "provider") if external else ""},
            handwritten=[(t, p) for t, p in own if p not in layout]),
        CATALOGUE_PAGE: sitecatalogue.page(env, site, site_dir,
                                                 entries.at(CATALOGUE_PAGE)),
        "where.md": _render(env, "where.md.j2", w=places.where(site, entries.at("where.md")),
                            link=entries.at("where.md")),
        "reach.md": _render(env, "reach.md.j2", link=entries.at("reach.md"),
                            r=reach.reach(site, links, entries.at("reach.md")),
                            handover=next(f for f in pages_layout
                                          if f["name"] == HANDOVER_FILE),
                            pages=links.task("site-pages.md")),
        "secrets.md": _render(env, "secrets.md.j2", sec=secrets, site=site_dir.name,
                              sources_file=handbook.SOURCES_FILE, **shared),
        "operations.md": _render(
            env, "operations.md.j2",
            o=handbook.operations(site, site_dir, handbook.playbook_lines(
                play.playbooks(collections), collections), entries.at("operations.md")),
            link=entries.at("operations.md"),
            appliance_play=handbook.APPLIANCE_PLAY, site_roles_play=handbook.SITE_ROLES_PLAY,
            guest_play=handbook.GUEST_PLAY, takeover=links.task("appliance-takeover.md"),
            **shared),
        "findings.md": _render(env, "findings.md.j2",
                               groups=handbook.findings(site, site_dir, found),
                               vulnerabilities=handbook.vulnerabilities(site, date.today()),
                               vulns_page=handbook.VULNS_PAGE, **shared)}


def pages(site: Site, site_dir: Path, findings: list[str],
          collections: Path, doc: Path | None) -> Pages:
    env = environment()
    out: Pages = {}
    for generate in GENERATORS.values():
        out.update(generate(env, site))
    out.update(product_reference(env, collections, doc, site))
    product = product_docs(doc, set(out))
    out.update(product)
    own = {path: site_page(src, site_dir) for path, src in handwritten(site_dir).items()}
    out.update(own)
    links = handbook.Links(p.removeprefix(handbook.PRODUCT) for p in product)
    out.update(site_handbook(env, site, site_dir, findings, collections, links,
                             [(_title(text, path.rsplit("/", 1)[-1]), path)
                              for path, text in sorted(own.items())]))
    return out


# --- navigation and configuration ------------------------------------------------------------

def _section(paths: list[str], prefix: str, titles: dict[str, str]) -> list[Any]:
    """The pages under `prefix`, its index first, each by its title."""
    inside = sorted(p for p in paths if p.startswith(prefix))
    index = [p for p in inside if p == f"{prefix}index.md"]
    rest = [p for p in inside if p not in index]
    return [{titles[p]: p} for p in (*index, *rest)]


def _grouped(paths: list[str], prefix: str, titles: dict[str, str],
             groups: list[tuple[str, list[str]]]) -> list[Any]:
    """The pages under `prefix`, its index first, then one section per group of the names
    of its pages, in the groups' order; a page no group names comes last."""
    pages = {p: {titles[p]: p} for p in sorted(paths) if p.startswith(prefix)}
    index = f"{prefix}index.md"
    out: list[Any] = [pages.pop(index)] if index in pages else []
    for title, names in groups:
        if found := [pages.pop(p) for p in (f"{prefix}{n}.md" for n in sorted(names))
                     if p in pages]:
            out.append({title: found})
    return out + list(pages.values())


def navigation(all_pages: Pages, tiers: Iterable[tuple[str, list[str]]] = ()) -> list[Any]:
    """The tree's navigation: the handbook's pages, then the model's pages as one section
    whose long lists (segments, hosts and firewalls by `tiers`, (tier, hosts), flows by
    category) are sections of their own, which the left menu folds."""
    titles = {p: _title(t, p.rsplit("/", 1)[-1].removesuffix(".md"))
              for p, t in all_pages.items()}
    paths = sorted(all_pages)
    nav: list[Any] = [{"Handbook": "index.md"}, {"Where is what": "where.md"},
                      {"Reaching the site": "reach.md"},
                      {"Operations": "operations.md"},
                      {"Secrets": "secrets.md"},
                      {"Site catalogue": CATALOGUE_PAGE}]
    groups = [(tier.capitalize(), hosts) for tier, hosts in tiers]
    model: list[Any] = []
    for title, prefix, by in (("Network", links.NETWORK, []), ("Hosts", "hosts/", groups),
                              ("Flows", links.FLOWS, []), ("Firewalls", "firewall/", groups)):
        if section := _grouped(paths, prefix, titles, by):
            model.append({title: section})
    model += [{t: p} for t, p in (("Storage", "storage.md"), ("Providers", "providers.md"),
                                  ("Services", "services.md"),
                                  ("People", "people.md")) if p in all_pages]
    nav += [{"Model": model}, {"Findings": "findings.md"}]
    if site_pages := _section(paths, "site/", titles):
        nav.append({"Site": site_pages})
    if guide := _section(paths, f"{handbook.PRODUCT}{handbook.OPERATE}", titles):
        nav.append({"Operations guide": guide})
    nav += concepts_navigation(paths, titles)
    nav.append({"Product reference": reference_navigation(paths, titles, _drifts(all_pages))})
    return nav


def concepts_navigation(paths: list[str], titles: dict[str, str]) -> list[Any]:
    """The product's concept pages, which the handbook's pages link: the terms and the site
    model first, then the model's pages, the converge and the secret store, the collections'
    own pages and the decisions."""
    prefix = handbook.PRODUCT
    first = [p for p in (f"{prefix}model/terms.md", SCHEMA_PAGE) if p in paths]
    concepts = [{"Site file schema" if p == SCHEMA_PAGE else titles[p]: p} for p in first]
    for folder in ("model/", "converge/", "secret-store/"):
        concepts += [e for e in _section(paths, f"{prefix}{folder}", titles)
                     if next(iter(e.values())) not in first]
    collections = [{titles[p]: p} for p in paths
                   if p.startswith(prefix) and p.endswith(".md") and p.count("/") == 1
                   and p != SCHEMA_PAGE]
    decisions = [{"Decision index": ADR_INDEX}] if ADR_INDEX in paths else []
    return [{title: section} for title, section in (
        ("Concepts", concepts), ("Collections", collections), ("Decisions", decisions))
        if section]


def _drifts(all_pages: Pages) -> bool:
    """Whether the drift page lists anything; a page that says "None." is no menu entry."""
    return "| Page |" in all_pages.get("reference/drift.md", "")


def reference_navigation(paths: list[str], titles: dict[str, str], drift: bool) -> list[Any]:
    roles = [{c: _section(paths, f"reference/roles/{c}/", titles)} for c in sorted(
        {p.split("/")[2] for p in paths if p.startswith("reference/roles/") and p.count("/") == 3})]
    return [{"Catalogue": _section(paths, "reference/catalogue/", titles)},
            {"Roles": "reference/roles/index.md"}, *roles,
            {"Playbooks": "reference/playbooks.md"},
            *([{"Drift": "reference/drift.md"}] if drift else [])]


def _toml(value: Any) -> str:
    """A TOML value of strings, lists and inline tables; JSON's string escapes are TOML's."""
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    return "{ " + ", ".join(f"{json.dumps(k)} = {_toml(v)}" for k, v in value.items()) + " }"


def configuration(name: str, nav: list[Any]) -> str:
    return "\n".join([
        "# Generated by `fundament doc`; built with `zensical build -f zensical.toml`.",
        "[project]",
        f"site_name = {_toml(name)}",
        'docs_dir = "docs"',
        'site_dir = "site"',
        "use_directory_urls = false",
        f"nav = {_toml(nav)}",
        "", "[project.theme]", 'features = ["navigation.sections", "search.highlight"]', ""])


def write(out: Path, all_pages: Pages, config: str) -> None:
    """The tree replaced whole: a page the model no longer derives does not linger."""
    docs = out / "docs"
    if docs.exists():
        shutil.rmtree(docs)
    for path, text in sorted(all_pages.items()):
        target = docs / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    (out / "zensical.toml").write_text(config)


def missing_zensical(option: str) -> str:
    return f"doc: {option} needs zensical: install fundament-cli[docs]; make install does"


def build(out: Path) -> int:
    """zensical over the tree; it is the `docs` extra, so its absence is said, not hidden."""
    zensical = release.zensical()
    if zensical is None:
        print(missing_zensical("--build"), file=sys.stderr)
        return USAGE
    done = subprocess.run([zensical, "build", "--clean", "-f", "zensical.toml"], cwd=out,
                          check=False)
    return OK if done.returncode == 0 else USAGE


# zensical's own default; another one when something listens there already.
DEFAULT_PORT = 8000


def serve_dir(name: str, site_dir: Path | None = None) -> Path:
    """The tree `--serve` builds when no `--out` names one: the user's cache, outside every
    checkout, so a served build never lands among the site's files. One per site checkout:
    the name and a digest of its path."""
    root = os.environ.get("XDG_CACHE_HOME", "")
    cache = Path(root) if os.path.isabs(root) else Path.home() / ".cache"
    if site_dir is not None:
        name = f"{name}-{hashlib.sha256(str(site_dir).encode()).hexdigest()[:8]}"
    return cache / "fundament" / "doc" / name


def _port(wanted: int | None) -> int:
    if wanted is not None:
        return wanted
    for candidate in (DEFAULT_PORT, 0):
        with socket.socket() as probe:
            try:
                probe.bind(("localhost", candidate))
            except OSError:
                continue
            return probe.getsockname()[1]
    return DEFAULT_PORT  # nothing binds here; zensical says why


def serve(zensical: str, out: Path, port: int | None) -> int:
    """`zensical serve` over the tree on localhost until Ctrl-C, which ends it cleanly: the
    interrupt reaches zensical too, and the command waits for it."""
    address = f"localhost:{_port(port)}"
    print(f"doc: serving {out} at http://{address}/; Ctrl-C ends it", file=sys.stderr,
          flush=True)
    with subprocess.Popen([zensical, "serve", "-f", "zensical.toml", "-a", address],
                          cwd=out) as child:
        try:
            return OK if child.wait() == 0 else USAGE
        except KeyboardInterrupt:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.terminate()
            print("doc: stopped", file=sys.stderr)
            return OK


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament doc", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    p.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                   help="the site directory (default: the nearest site.yml at or above .)")
    p.add_argument("--out", metavar="DIR", type=Path,
                   help=f"the build directory (default: {DEFAULT_OUT}; with --serve "
                        f"{serve_dir('<site>')}-<digest>)")
    run = p.add_mutually_exclusive_group()
    run.add_argument("--build", action="store_true", help="build the static site with zensical")
    run.add_argument("--serve", action="store_true",
                     help="build and serve the site on localhost with zensical until Ctrl-C")
    p.add_argument("--port", type=int,
                   help=f"the port --serve listens on (default: {DEFAULT_PORT}, another one "
                        "when it is taken)")
    p.add_argument("--reference-only", action="store_true",
                   help="the product reference alone (roles, playbooks, catalogue); no site")
    p.add_argument("--audience", choices=AUDIENCES, default=AUDIENCES[0],
                   help="admins: the handbook (default); users: the user guide, a tree of its "
                        "own, one page per person profile (default --out "
                        f"{users.DEFAULT_OUT}; with --serve "
                        f"{serve_dir('<site>-users')}-<digest>)")
    return p


def reference_tree(collections: Path, doc: Path | None) -> tuple[Pages, str]:
    """The product reference with a start page, and its configuration: no site is read."""
    env = environment()
    all_pages = product_reference(env, collections, doc)
    version = release.installed()
    all_pages.update(product_docs(doc, set(all_pages)))
    all_pages["index.md"] = _render(
        env, "reference-index.md.j2", version=version,
        guide=f"{handbook.PRODUCT}{handbook.OPERATE}index.md" in all_pages
        and ADR_INDEX in all_pages)
    titles = {p: _title(t, p.rsplit("/", 1)[-1].removesuffix(".md"))
              for p, t in all_pages.items()}
    paths = sorted(all_pages)
    guide = _section(paths, f"{handbook.PRODUCT}{handbook.OPERATE}", titles)
    nav = [{"Start": "index.md"}, *([{"Operations guide": guide}] if guide else []),
           *reference_navigation(paths, titles, _drifts(all_pages))]
    return all_pages, configuration(f"fundament {version}", nav)


def user_tree(site: Site, site_dir: Path) -> tuple[Pages, str]:
    """The user guide and its configuration: the site's pages for its users as they are, a
    link out of `doc/users/` plain, then the start page and per profile its page and its ssh
    client config."""
    root = site_dir / users.OWN_DIR
    own = {f"{users.OWN}{p.relative_to(root).as_posix()}": site_page(p, root)
           for p in sorted(root.rglob("*.md"))} if root.is_dir() else {}
    titles = {p: _title(t, p.rsplit("/", 1)[-1].removesuffix(".md")) for p, t in own.items()}
    all_pages = own | users.pages(environment(), site, [(titles[p], p) for p in sorted(own)])
    return all_pages, configuration(f"{site.info.name}: the user guide",
                                    users.navigation(all_pages, titles))


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    if args.port is not None and not args.serve:
        print("doc: --port needs --serve", file=sys.stderr)
        return USAGE
    zensical = release.zensical()
    if args.serve and zensical is None:
        print(missing_zensical("--serve"), file=sys.stderr)
        return USAGE
    collections = release.collection_root()
    doc = release.doc_root()
    if args.reference_only:
        if args.site_dir is not None or args.audience == "users":
            print("doc: --reference-only reads no site; drop SITE_DIR and --audience users",
                  file=sys.stderr)
            return USAGE
        out = _out(args, serve_dir("reference"))
        all_pages, config = reference_tree(collections, doc)
        what = "doc: the product reference,"
    else:
        try:
            site_dir = site_directory(args.site_dir).resolve()
            site = load_site(site_dir)
            acknowledged.entries(site_dir)
        except (SettingsError, ModelError) as exc:
            return _refused(exc)
        if args.audience == "users":
            out = _out(args, serve_dir(f"{site_dir.name}-users", site_dir), users.DEFAULT_OUT)
            try:
                all_pages, config = user_tree(site, site_dir)
            except ModelError as exc:
                return _refused(exc)
            what = f"doc {site.info.name}, the user guide:"
        else:
            out = _out(args, serve_dir(site_dir.name, site_dir))
            _, findings = check(site_dir, None)
            all_pages = pages(site, site_dir, findings, collections, doc)
            config = configuration(f"{site.info.name}: the site handbook", navigation(all_pages, [
                (g["tier"], [h["name"] for h in g["hosts"]])
                for g in handbook.host_groups(site)]))
            what = f"doc {site.info.name}:"
    try:
        write(out, all_pages, config)
    except OSError as exc:
        print(f"doc: cannot write the tree into {out}: {exc}", file=sys.stderr)
        return USAGE
    count = sum(path.endswith(".md") for path in all_pages)
    print(f"{what} {count} pages in {out}", file=sys.stderr)
    if args.serve:
        return serve(zensical, out, args.port)
    return build(out) if args.build else OK


def _refused(exc: SettingsError | ModelError) -> int:
    for line in getattr(exc, "problems", None) or [str(exc)]:
        print(f"model: {line}", file=sys.stderr)
    return USAGE


def _out(args: argparse.Namespace, served: Path, default: Path = DEFAULT_OUT) -> Path:
    return (args.out or (served if args.serve else default)).resolve()

"""`fundament doc`: each generator's pages of the fixture sites equal their snapshot, every
Mermaid block is well formed, the appliance page is its converge plan, the drift check
finds an input no role declares, and the catalogue reference of the fixture sites' own
catalogue rows equals its snapshot.

A changed model or template changes a snapshot on purpose: rebuild them with
`FUNDAMENT_DOC_SNAPSHOTS=update make test` and read the diff.
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from test_play_added_groups import with_pool

from fundament_cli import ca, clients, doc, person
from fundament_cli.check import check
from fundament_cli.doc import reference, users
from fundament_cli.doc.mermaid import label
from fundament_model import (
    addresses,
    all_flows,
    backend,
    load_site,
    names,
    persons,
    product_catalogue,
)
from fundament_model.bindings import bind_opnsense_converge
from fundament_model.inventory import FINDING_SOURCES
from fundament_model.people import converged, local_users
from fundament_model.profile_table import PREDICATES
from fundament_model.secret_site import view
from fundament_secrets.provider import AGENT_SESSION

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


@pytest.mark.parametrize("name", FIXTURES)
def test_the_handbook_renders_its_snapshot(sites, name):
    """The start page, secrets, operations and findings. `example` carries the four
    hand-written pages and has the product's docs at hand, so its links are drawn; the
    others name the pages."""
    site_dir = SITES / name
    _, findings = check(site_dir, None)
    links = doc.handbook.Links(doc.handbook.product_pages() if name == "example" else None)
    text = _joined(doc.site_handbook(doc.environment(), sites[name], site_dir, findings,
                                     ROOT / "collections", links, []))
    snapshot = SNAPSHOTS / name / "handbook.md"
    if UPDATE:
        snapshot.write_text(text)
    assert text == snapshot.read_text(), f"rebuild with FUNDAMENT_DOC_SNAPSHOTS=update: {snapshot}"


def test_operations_names_each_converged_hosts_command(sites):
    """The per-host table once rendered "None.": the playbook list rebound its rows."""
    site = sites["example"]
    page = doc.site_handbook(doc.environment(), site, SITES / "example", [],
                             ROOT / "collections", doc.handbook.Links(None), [])["operations.md"]
    managed = [h for h in site.hosts if converged(site, h) and not site.hosts[h].parked]
    assert managed
    for host in managed:
        assert f"`fundament converge --site example --limit {host}`" in page, host


@pytest.mark.parametrize("name", FIXTURES)
def test_a_play_on_the_site_ca_or_a_directory_is_listed_where_the_site_has_it(sites, name):
    """A controller play of a collection the site runs was listed on every such site. Every
    site has its CA; onboarding is where people live in a directory, hosted or the site's."""
    site = sites[name]
    collections = ROOT / "collections"
    plays = doc.handbook.site_plays(site, doc.handbook.playbook_lines(
        doc.play.playbooks(collections), collections))
    assert "identity.ca_intermediate" in plays
    assert ("identity.onboard" in plays) == (backend(site) != "local")


@pytest.mark.parametrize("name", ["example-two", "example-hosted"])
def test_the_controller_s_vpn_certificate_is_listed_where_no_online_signer_issues_it(
        tmp_path, name):
    """It was listed on hosted-directory sites alone, with a VPN or without one."""
    site_dir = tmp_path / name
    shutil.copytree(SITES / name, site_dir)
    collections = ROOT / "collections"
    books = doc.handbook.playbook_lines(doc.play.playbooks(collections), collections)

    def listed() -> bool:
        return "network.vpn_client_cert" in doc.handbook.site_plays(load_site(site_dir), books)

    if name == "example-hosted":
        assert not listed()  # no VPN
        with_pool(site_dir, tmp_path)
        assert listed()
        return
    assert not listed()  # its ca service issues them
    services = yaml.safe_load((site_dir / "services.yml").read_text())
    del services["signer"]
    (site_dir / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    assert listed()  # a local site


@pytest.mark.parametrize("name", FIXTURES)
def test_the_question_for_a_persons_groups_is_listed_where_a_holder_can_answer(sites, name):
    """network.vpn_groups was listed on local sites, where the play refuses: persons.yml is no
    holder to ask."""
    collections = ROOT / "collections"
    books = doc.handbook.playbook_lines(doc.play.playbooks(collections), collections)
    site = sites[name]
    assert ("network.vpn_groups" in doc.handbook.site_plays(site, books)) == (
        backend(site) != "local")


def test_the_start_page_lists_every_page_of_the_task_map():
    """The handbook's task list once missed four pages the task map links, under other names:
    each row that links a task page whole, in the map's order and words."""
    text = (ROOT / "doc" / "operate" / "index.md").read_text()
    table = text.split("\n## Tasks\n", 1)[1].split("\n## ", 1)[0]
    rows = (re.match(r"\| ([^|]+) \|[^|]*\| \[[^\]]*\]\(([^)#]+)\) \|", line)
            for line in table.splitlines())
    assert [(m.group(2), m.group(1)) for m in rows if m] == list(doc.handbook.TASKS[1:])


def test_every_finding_source_has_its_page():
    """A source `check_findings` composes and the handbook does not know would land under
    Other, without a page; each anchor exists on the findings page."""
    assert [s.__name__ for s in FINDING_SOURCES] == list(doc.handbook.SOURCES)
    page = (ROOT / "doc" / doc.handbook.FINDINGS_PAGE).read_text()
    for kinds in doc.handbook.SOURCES.values():
        for _, anchor, _ in kinds:
            assert f'<a id="finding-{anchor}"></a>' in page, anchor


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


# What a mention is not: a link, an entry's anchor, a code span, text in parentheses (a kind,
# a reason, a type after a linked name).
_NOT_A_MENTION = re.compile(r"\[[^\]]*\]\([^)\s]+\)|<a id=\"[^\"]+\"></a>[\w.-]+|`[^`]*`"
                            r"|\([^()]*\)")
_WORD = re.compile(r"(?<![\w.@/:-])[a-z0-9][a-z0-9_.-]*[a-z0-9](?![\w@/:-])")
# Columns whose words name no entry, though one may equal an entry's name: a DNS label, a kind,
# a class, a type, a mode, prose; on one page, (page, column).
NOT_ENTRIES = {"Label", "Zone", "Role", "Type", "Kind", "Derived", "Mode", "Classes", "Class",
               "Endpoints", "Item", "Source", "Why", "Note", "Description", "What",
               "What it does", "Follows from", "Who may pass", "Who may connect", "Refreshes",
               "Not refreshed", "Accounts", "Origin", "Settings", ("people.md", "On"),
               ("people.md", "From")}


def bare_mentions(pages: dict[str, str], homes: dict[tuple[str, str], str]) -> list[str]:
    """Each table cell of the site's pages that names an entry with a page, not linked; a page
    may name its own entry. A table whose header is empty is a list of facts: its first cell
    is the column."""
    pages_of: dict[str, set[str]] = {}
    for (_, name), home in homes.items():
        pages_of.setdefault(name, set()).add(home.partition("#")[0])
    out = []
    for path, text in sorted(pages.items()):
        if path.startswith(("product/", "reference/", "site/")) or path == doc.ADR_INDEX:
            continue
        header: list[str] = []
        for line in text.splitlines():
            if not line.startswith("|"):
                header = []
                continue
            cells = [c.strip() for c in line.strip().strip("|").split(" | ")]
            if not header:
                header = cells
                continue
            if set(line.strip()) <= set("|-"):
                continue
            facts = not any(header)
            for column, cell in list(zip([cells[0]] * len(cells) if facts else header,
                                         cells, strict=True))[facts:]:
                if column in NOT_ENTRIES or (path, column) in NOT_ENTRIES:
                    continue
                out += [f"{path} {column}: {word}"
                        for word in _WORD.findall(_NOT_A_MENTION.sub(" ", cell))
                        if path not in pages_of.get(word, {path})]
    return out


def test_every_entry_mention_with_a_page_is_a_link(sites):
    """A host, segment, service, source group, flow or person named in a table of the site's
    pages links the entry's page or row; the fixture's names that equal a kind or a type are
    the trap."""
    site_dir = SITES / "example"
    _, findings = check(site_dir, None)
    pages = doc.pages(sites["example"], site_dir, findings, ROOT / "collections", ROOT / "doc")
    assert bare_mentions(pages, doc.links.homes(sites["example"])) == []


def test_a_segment_page_shows_its_hosts_flows_and_entries(sites, tmp_path):
    """Every attachment on the segment with its host linked, every flow that names the segment
    or a source group it is in, each forward entered on it, and its note with its link to the
    site's page pointed at the copy the tree carries."""
    site = sites["example"]
    pages = doc.network(doc.environment(), site)
    for name in site.segments:
        page = pages[f"network/{name}.md"]
        for row in (a for h in site.hosts for a in addresses(site, h) if a.segment == name):
            assert f"| [{row.owner}](../hosts/{row.owner}.md) | {row.interface or ''} " \
                   f"| {row.cidr} |" in page, (name, row)
        for flow in all_flows(site):
            if {(r.kind, r.name) for r in (flow.source, flow.target)} \
                    & {("segment", name), ("portal", name)}:
                assert f"[{flow.name}](../flows/" in page, (name, flow.name)
        for svc in site.services.values():
            if any(fwd.segment == name for fwd in svc.forwards):
                assert f"[{svc.name}](../services.md#service-{svc.name})" in page, name
    admin = pages["network/admin.md"]
    assert "| Gateway | 192.0.2.1 on [fw](../hosts/fw.md)" in admin
    # staff names the segment through operators, which it holds
    assert "[staff-to-files](../flows/" in admin
    assert "\nManagement only; the bastion is the one way in.\n" in admin
    linked = tmp_path / "example"
    shutil.copytree(SITES / "example", linked)
    plan = linked / "segments.yml"
    plan.write_text(plan.read_text().replace("the bastion is the one way in.",
                                             "see [the decisions](doc/decisions.md)."))
    page = doc.network(doc.environment(), load_site(linked))["network/admin.md"]
    assert "see [the decisions](../site/doc/decisions.md)." in page
    assert "site/doc/decisions.md" in doc.handwritten(linked)


def test_a_link_in_a_source_row_resolves_from_the_secrets_page(tmp_path):
    """A row of `doc/secrets-sources.md` links as its own page does (`by-hand.md`); the
    secrets page points that at the copy under `site/doc/` and never nests it in a link."""
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site, symlinks=True)
    sources = site / "doc" / "secrets-sources.md"
    sources.write_text(sources.read_text().replace(
        "Chosen by the operator;", "Chosen by the operator, see [by hand](by-hand.md#a);"))
    _, findings = check(site, None)
    pages = doc.pages(load_site(site), site, findings, ROOT / "collections", ROOT / "doc")
    row = next(line for line in pages["secrets.md"].splitlines() if "host/fw/root-password" in line)
    assert "[by hand](site/doc/by-hand.md#a)" in row
    assert "[Chosen" not in row
    assert "site/doc/by-hand.md" in pages


def test_the_command_writes_the_tree_and_the_navigation(tmp_path, capsys):
    site = tmp_path / "example"
    site.symlink_to(SITES / "example")
    assert doc.main(["--site", str(site), "--out", str(tmp_path / "out")]) == 0
    out = tmp_path / "out"
    config = (out / "zensical.toml").read_text()
    assert (out / "docs" / "product" / "converge" / "index.md").is_file()
    for page in ("index.md", "secrets.md", "operations.md", "site/doc/handover.md",
                 "product/operate/index.md", "hosts/fw.md", "firewall/fw.md",
                 "findings.md", "reference/roles/linux/base.md",
                 "reference/catalogue/index.md"):
        assert (out / "docs" / page).is_file(), page
        assert f'"{page}"' in config, page
    assert "None." in (out / "docs" / "reference" / "drift.md").read_text()
    assert '"reference/drift.md"' not in config
    # The long lists are sections inside the model's section, which the left menu folds.
    nav = tomllib.loads(config)["project"]["nav"]
    model = next(entry["Model"] for entry in nav if "Model" in entry)
    assert [next(iter(e)) for e in model][:4] == ["Network", "Hosts", "Flows", "Firewalls"]
    assert not {"Network", "Hosts", "Flows", "Firewalls"} & {next(iter(e)) for e in nav}
    # A link out of the site directory is its text and path, never a dead link.
    assert "its by-hand page (`../../example-two/doc/by-hand.md`)" in (
        out / "docs" / "site" / "doc" / "by-hand.md").read_text()


def test_doc_serve_builds_outside_the_site_and_refuses_without_zensical(
        tmp_path, monkeypatch, capsys):
    """Without zensical --serve refuses before it writes; with it the tree lies in the user's
    cache, never under the site, and zensical serves it on localhost. The stand-in records
    where and how it ran, which is all of zensical this command decides."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setattr(sys, "executable", str(bin_dir / "python"))
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # git, and no zensical
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    site = (SITES / "example").resolve()
    assert doc.main(["--site", str(site), "--serve"]) == 2
    assert capsys.readouterr().err.strip() == \
        "doc: --serve needs zensical: install fundament-cli[docs]; make install does"
    assert not (tmp_path / "cache").exists()
    record = tmp_path / "served"
    zensical = bin_dir / "zensical"
    zensical.write_text(f'#!/bin/sh\npwd -P > "{record}"\necho "$@" >> "{record}"\n')
    zensical.chmod(0o755)
    assert doc.main(["--site", str(site), "--serve", "--port", "8123"]) == 0
    where, argv = record.read_text().splitlines()
    built = Path(where)
    assert built.is_relative_to((tmp_path / "cache" / "fundament" / "doc").resolve())
    assert not built.is_relative_to(site)
    assert (built / "docs" / "index.md").is_file() and (built / "zensical.toml").is_file()
    assert argv == "serve -f zensical.toml -a localhost:8123"


def test_drift_names_an_input_no_role_declares(tmp_path):
    roles = reference.roles(ROOT / "collections")
    (tmp_path / "x.md").write_text(
        "## What a site provides\n\n| What |\n|---|\n| `fail2ban_bantime`, `fail2ban_nonesuch` |\n"
        "\n## Other\n\n| `fail2ban_elsewhere` |\n")
    assert reference.drift(tmp_path, roles) == [
        {"page": "x.md", "line": 5, "input": "fail2ban_nonesuch", "role": "fail2ban"}]


# The pages a catalogue's own rows fill; the others list the model package's registries.
CATALOGUE_PAGES = ("classes", "service-types", "profiles", "entitlements", "grants")


@pytest.mark.parametrize("name", ("example", "example-two"))
def test_the_catalogue_reference_renders_its_snapshot(sites, name):
    """The site layer alone: classes, types and profiles the product does not ship."""
    cat, product = sites[name].catalogue, product_catalogue()
    own = replace(cat, classes={n: c for n, c in cat.classes.items() if c.site},
                  service_types={n: t for n, t in cat.service_types.items()
                                 if n not in product.service_types},
                  profiles={n: r for n, r in cat.profiles.items() if n not in product.profiles},
                  class_params={})
    pages = reference.catalogue_pages(doc.environment(), own)
    text = _joined({p: pages[f"reference/catalogue/{p}.md"] for p in CATALOGUE_PAGES})
    snapshot = SNAPSHOTS / name / "catalogue.md"
    if UPDATE:
        snapshot.write_text(text)
    assert text == snapshot.read_text(), f"rebuild with FUNDAMENT_DOC_SNAPSHOTS=update: {snapshot}"


def test_every_product_profile_and_predicate_says_what_it_is_for():
    cat = product_catalogue()
    assert sorted(cat.profile_descriptions) == sorted(cat.profiles)
    assert [n for n, p in PREDICATES.items() if not p.description] == []


def test_every_type_and_entitlement_a_user_meets_says_what_it_gives_them():
    """The user guide's sentences are the catalogue's: a type it shows without one shows its
    name alone."""
    cat = product_catalogue()
    assert [n for n, t in cat.service_types.items()
            if users.user_meets(t) and not t.user_text] == []
    assert [e.name for t in (*cat.service_types.values(), *cat.classes.values())
            for e in t.entitlements.values() if not e.user_text] == []


# The administrator's pages: the model's plans, how it is guarded, what is wrong with it.
ADMIN_PAGES = ("network/", "flows/", "firewall/", "hosts/", "reference/", "product/",
               "secrets.md", "findings.md", "reach.md", "where.md", "operations.md",
               "people.md", "services.md", "storage.md", "site/doc/")


def test_user_tree_shows_no_firewall_plan():
    """The user guide is a tree of its own: none of the handbook's pages, and no address of a
    host, no prefix, no secret ref and no finding on any page, though it names the hosts,
    shares and web addresses a profile meets. The site's pages for its users go there and
    nowhere else."""
    site_dir = SITES / "example"
    site = load_site(site_dir)
    tree, config = doc.user_tree(site, site_dir)
    assert {"index.md", "profiles/staff.md", "site/help.md"} <= set(tree)
    assert '"site/help.md"' in config
    assert [p for p in tree if p.startswith(ADMIN_PAGES)] == []
    text = "\n".join(tree.values())
    _, findings = check(site_dir, None)
    rows = [a for h in site.hosts for a in addresses(site, h)]
    leaked = ({a.address for a in rows} | {a.address6 for a in rows if a.address6}
              | {str(s.prefix) for s in site.segments.values()}
              | {d.ref for d in view(site, site_dir).slots} | set(findings))
    assert sorted(v for v in leaked if v in text) == []
    assert "jump.example.org" in text and "https://wiki.example.org/" in text
    assert "site/doc/users/help.md" not in doc.handwritten(site_dir)


def test_user_tree_names_no_person():
    """One page per profile, none per person: no login, name or mail of a person, a profile
    of one person included."""
    site_dir = SITES / "example"
    site = load_site(site_dir)
    text = "\n".join(doc.user_tree(site, site_dir)[0].values())
    found = [w for p in persons(site, enabled=False) for w in (p.login, p.display, p.mail)
             if w and re.search(rf"\b{re.escape(w)}\b", text)]
    assert found == []


def test_the_user_guide_names_the_pinned_pledge_to_whom_a_service_for_agents_admits(tmp_path):
    """A profile whose groups a service for agents names reads the service's URL, the release the
    site pins and the file it is set up from; a profile none names reads nothing of it."""
    site_dir = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site_dir)
    services = yaml.safe_load((site_dir / "services.yml").read_text())
    services["approvals"] = {
        "type": "approval-broker", "provided_by": {"host": "jump"}, "params": {
            "client_release": {"tag": "v1.2.3", "sha256": "f" * 64,
                               "url": "https://releases.example.net/v1.2.3/pledge.pkg"}}}
    services["agents"] = {"type": "player", "provided_by": {"host": "quorum"},
                          "params": {"groups": ["team"]}}
    (site_dir / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    site = load_site(site_dir)
    tree = doc.user_tree(site, site_dir)[0]
    told = {name for name, p in site.people.profiles.items() if "team" in p.groups}
    assert told and told != set(site.people.profiles)
    for name in site.people.profiles:
        page = tree[f"profiles/{name}.md"]
        for said in ("`v1.2.3`: `pledge --version` names it",
                     "<https://releases.example.net/v1.2.3/pledge.pkg>", "f" * 64,
                     "pledge setup ~/Downloads/<login>-example-two.pledge", "player@quorum",
                     ":8444/mcp"):
            assert (said in page) == (name in told), (name, said)


ENTERED_FLOWS = """
  # From the entry to the workstations and the file server, as a site's employees go.
  entry-desks: {from: {host: jump}, to: {class: workstation}, ports: [{proto: tcp, port: 22}],
                action: allow}
  entry-files: {from: {host: jump}, to: {class: file-server}, ports: [{proto: tcp, port: 22}],
                action: allow}
  # A desk is reached from its own network too.
  office-desks: {from: {segment: office}, to: {class: workstation},
                 ports: [{proto: tcp, port: 22}], action: allow}
  # The admins' pool reaches the hypervisor on both its zones (`admin-ssh` is the other).
  pool-hypervisor: {from: {segment: remote}, to: {class: hypervisor},
                    ports: [{proto: tcp, port: 22}], action: allow}
  # An address of the entry its packets to the office never carry.
  backend-directory: {from: {host: jump, segment: backend}, to: {class: directory-server},
                      ports: [{proto: tcp, port: 22}], action: allow}
"""


def _edit(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def _entered(tmp_path: Path, flows: str = "",
             members: tuple[str, ...] = ("anchor1", "hv1", "cell1", "cell2")) -> Path:
    """`example`, behind its SSH entry `jump`, with flows that open ssh, two guests on the
    hypervisor's host-only bridge, which has no zone (`cell1` has a name in the DNS there,
    `cell2` none), and profiles that log in everywhere, on what they do not reach (one at the
    entry too, one not there), at the entry alone and nowhere. `members` join the realm beside
    the desk, the entry and the file server, whose classes do."""
    site_dir = tmp_path / "example"
    shutil.copytree(SITES / "example", site_dir)

    def edit(name: str, change) -> None:
        _edit(site_dir / name, change)

    def append(name: str, text: str) -> None:
        (site_dir / name).write_text((site_dir / name).read_text() + text)

    roles = {"operator": "admins", "keeper": "keepers", "tenant": "tenants",
             "porter": "porters", "outsider": "outsiders"}
    edit("people.yml", lambda d: d["profiles"].update(
        {name: {"description": "A profile.", "groups": [group],
                "deliveries": {"cloud": False, "wiki-account": False}}
         for name, group in roles.items()}))

    def identity(data) -> None:
        data["groups"].update({g: {"tier": "role", "description": "A group."}
                               for g in roles.values() if g != "admins"})
        data["access"].update({"cell": []})
        for cls in ("workstation", "hypervisor", "cell"):
            data["access"][cls] += ["keepers", "tenants"]
        data["access"]["bastion"] += ["keepers", "porters"]
    edit("identity.yml", identity)
    edit("catalogue/classes.yml", lambda d: d.update(
        {"cell": {"description": "A guest of a tenant.", "kinds": ["container"],
                  "implies": ["managed"], "profiles": []}}))
    for n, name in enumerate(("cell1", "cell2")):
        (site_dir / "hosts" / f"{name}.yml").write_text(yaml.safe_dump({
            "kind": "container", "os": "debian-12", "classes": ["cell"],
            "interfaces": [{"name": "net0", "type": "ethernet"}],
            **({"names": [{"name": "cell1", "at": "backend"}]} if name == "cell1" else {}),
            "placement": {"parent": "hv1", "vmid": 220 + n, "storage": "guests",
                          "image": "debian-ct"}}))
        append("attachments/backend.yml",
               f"{20 + n}: {{owner: {name}, interface: net0, static: true}}\n")
    for name in members:
        edit(f"hosts/{name}.yml", lambda d: d["classes"].append("directory-client"))
    if "hv1" in members:  # enrolled by its management name, which a person's network is not
        edit("hosts/hv1.yml", lambda d: d.update({"realm": {"name": "hv1.admin.example.org"}}))
    services = site_dir / "services.yml"
    text = services.read_text()
    via = "monitoring: {via: [admin, office, remote]}"
    assert text.count(via) == 1
    services.write_text(text.replace(via, "monitoring: {via: [admin, office, remote, backend]}"))
    append("policy.yml", ENTERED_FLOWS + flows)
    return site_dir


def _ssh_file(site_dir: Path, profile: str, to: Path) -> tuple[str, str]:
    """The file `fundament doc --ssh-config` writes and what it prints beside."""
    said = io.StringIO()
    with contextlib.redirect_stdout(said):
        assert doc.main(["--site", str(site_dir), "--ssh-config", profile, str(to)]) == 0
    return to.read_text(), said.getvalue()


@pytest.fixture(scope="module")
def entered(tmp_path_factory):
    """(site, its user tree, per profile of REACHED the command's file and what it prints)."""
    tmp_path = tmp_path_factory.mktemp("entered")
    site_dir = _entered(tmp_path)
    site = load_site(site_dir)
    return site, doc.user_tree(site, site_dir)[0], {
        name: _ssh_file(site_dir, name, tmp_path / f"{name}.conf") for name in REACHED}


ENTRY = "jump.example.org"
DIRECT = "none"
# Per profile the hosts of its file: what ssh connects to and the jump it takes. `tenant` logs
# in on what `keeper` does but not at the entry, so it reaches its desk from the office. `hv1`
# stands on the management segment first; the directory server admits no one's ssh; `spoke1`
# has no account of anyone. Never among them: a parked host, an appliance, a device, a host the
# product does not converge.
DESK = {"jump": (ENTRY, DIRECT), "desk1": ("desk1.office.example.org", ENTRY)}
REACHED = {
    "staff": DESK,
    "keeper": DESK,
    "tenant": {"desk1": ("desk1.office.example.org", DIRECT)},
    "operator": {**DESK, "store": ("store.example.org", ENTRY),
                 "anchor1": ("anchor1.admin.example.org", DIRECT),
                 "hv1": ("hv1.office.example.org", DIRECT),
                 "cell1": ("cell1.example.org", "hv1.office.example.org")}}
# The sentence of the page that names what the file leaves out.
LEFT = {
    "staff": None,
    "tenant": "Not in the file: cell1, cell2, hv1 (not reachable from where you are).",
    "keeper": "Not in the file: cell1, cell2 (not reachable from where you are); hv1 (reached "
              "from the admin network, not through the entry).",
    "operator": "Not in the file: cell2 (no name in the site's DNS leads to it); dir1 (not "
                "reachable from where you are)."}
# The lines that name what it reaches from the person's own networks.
FROM = {"operator": ["From remote, without the entry: anchor1, hv1."],
        "tenant": ["From office: desk1."]}


def _way(config: Path, typed: str) -> tuple[str, str]:
    """The host name and the jump ssh takes for what a person types; -G connects nowhere."""
    said = subprocess.run(["ssh", "-G", "-F", str(config), typed], capture_output=True,
                          text=True, check=True, timeout=30,
                          env={"PATH": os.environ["PATH"]}).stdout
    option = dict(line.split(" ", 1) for line in said.splitlines() if " " in line)
    return option["hostname"], option.get("proxyjump", "none")


@pytest.mark.skipif(shutil.which("ssh") is None, reason="no ssh on PATH")
@pytest.mark.parametrize("profile", sorted(REACHED))
def test_a_typed_host_takes_the_way_the_rules_admit_and_no_other_host_is_touched(
        entered, tmp_path, profile):
    """Included before a config of the person's own with a jump for every host: a host the entry
    is admitted to goes through it, one the person's own network is admitted to goes directly,
    one behind a carrier goes through that; the entry through nothing, every other host as the
    person says."""
    site, _, made = entered
    (tmp_path / "site.conf").write_text(made[profile][0])
    config = tmp_path / "config"
    config.write_text(f"Include {tmp_path}/site.conf\n\nHost *\n    ProxyJump own.example.net\n")
    reached = REACHED[profile]
    for host in site.hosts:
        for typed in (host, reached[host][0] if host in reached else f"{host}.office.example.org"):
            assert _way(config, typed) == reached.get(host, (typed, "own.example.net")), typed
    assert _way(config, ENTRY) == (ENTRY, DIRECT if "jump" in reached else "own.example.net")


@pytest.mark.parametrize("profile", sorted(REACHED))
def test_an_ssh_config_holds_no_key_and_no_host_but_those_the_profile_logs_in_on_and_reaches(
        entered, profile):
    site, tree, made = entered
    text, said = made[profile]
    lines = [line.split() for line in text.splitlines() if line and not line.startswith("#")]
    assert {line[0] for line in lines} == {"Host", "HostName", "ProxyJump"}
    written = {word for line in lines for word in line[1:]}
    others = [h for h in site.hosts if h not in REACHED[profile]]
    assert written & {n for h in others for n in (h, *(n.fqdn for n in names(site, h)))} == set()
    assert "`Include config.d/*`" in said and "An older file for this site" in said
    assert written - {"none"} <= set(re.findall(r"[\w.-]+\w", said))
    if profile != "operator":  # no administrator's: the tree holds the file, the page the rest
        page = tree[f"profiles/{profile}.md"]
        assert f"(../ssh/{profile}.conf)" in page and said in page
        assert tree[f"ssh/{profile}.conf"] == text


@pytest.mark.parametrize("profile", sorted(LEFT))
def test_a_page_names_the_login_hosts_its_ssh_config_does_not_carry(entered, profile):
    """In one sentence, with the reason and no segment; where it goes directly, from which of
    the person's own networks. The command says the same, an administrator's page nothing."""
    page = entered[2][profile][1].splitlines()
    assert [line for line in page if line.startswith("Not in the file")] == (
        [LEFT[profile]] if LEFT[profile] else [])
    assert [line for line in page if re.match("From (?!there)", line)] == FROM.get(profile, [])


def test_an_employees_ssh_config_is_the_entry_and_the_desks(entered):
    """The whole file, as it was before the rules were asked."""
    text = """\
# example: the ssh client config of the profile {}, from the site's model.
# It goes to ~/.ssh/config.d/example.conf; its page of the user guide says how.

Host jump.example.org
    ProxyJump none

Host jump
    HostName jump.example.org
    ProxyJump none

Host desk1.office.example.org desk1
    HostName desk1.office.example.org
    ProxyJump jump.example.org
"""
    assert [entered[1][f"ssh/{p}.conf"] for p in ("staff", "visitor")] == [
        text.format(p) for p in ("staff", "visitor")]


def _logs_in(page: str) -> set[str]:
    """The hosts of the page's table of where the profile logs in."""
    table = page.split("## Where you may log in\n")[1].split("\n## ")[0]
    rows = [line.split(" | ")[-1].rstrip(" |") for line in table.splitlines()
            if line.startswith("| ")][1:]
    return {host for row in rows for host in row.split(", ")}


def test_on_a_directory_site_a_login_host_is_a_realm_member_or_the_directory_server(tmp_path):
    """`access: all` admits a group everywhere, but a host outside the realm has no account of
    the group's people: two such hosts that admit the profile's ssh stand neither on its page,
    nor in its file, nor among the hosts of its sudo rules."""
    site_dir = _entered(tmp_path, """
  entry-directory: {from: {host: jump}, to: {class: directory-server},
                    ports: [{proto: tcp, port: 22}], action: allow}
""", members=())
    site = load_site(site_dir)
    tree = doc.user_tree(site, site_dir)[0]
    page = tree["profiles/operator.md"]
    text, said = _ssh_file(site_dir, "operator", tmp_path / "operator.conf")
    assert _logs_in(page) == {"desk1", "dir1", "jump", "store"}
    assert re.findall(r"^Host (\S+)", text, re.M) == [
        ENTRY, "jump", "desk1.office.example.org", "dir1.office.example.org",
        "store.example.org"]
    outside = {"anchor1", "cell1", "cell2", "hv1", "spoke1"}
    assert all(converged(site, h) for h in outside)
    assert outside & set(re.findall(r"[\w-]+", page + said)) == set()
    # A class entry asks the same: the tenants' hypervisor is none of their hosts.
    assert _logs_in(tree["profiles/tenant.md"]) == {"desk1"}
    # A directory server the product does not converge is none either.
    _edit(site_dir / "hosts" / "dir1.yml", lambda d: d.update({"classes": []}))
    assert _logs_in(doc.user_tree(load_site(site_dir), site_dir)[0]["profiles/operator.md"]) == {
        "desk1", "jump", "store"}


@pytest.mark.parametrize("name, groups, hosts", [
    ("example-two", {"team"}, {"desk1", "hv1", "hv2", "jump", "quorum", "store"}),
    ("example-two", {"family"}, {"desk1"}),
    ("example-hosted", {"admins-it"}, {"desk1", "docs"}),
    ("example-hosted", {"engineers"}, {"desk1"})])
def test_on_a_site_without_a_directory_a_login_host_is_one_that_renders_or_reads_its_people(
        tmp_path, name, groups, hosts):
    shutil.copytree(SITES / name, tmp_path / name)
    (tmp_path / name / "hosts" / "spare.yml").write_text(yaml.safe_dump(
        {"kind": "machine", "os": "debian-12", "classes": ["workstation"], "parked": True}))
    site = load_site(tmp_path / name)
    found = {h for row in users.login_hosts(site, groups) for h in row["hosts"]}
    assert found == hosts
    if backend(site) == "local":  # the model's own answer, for the persons it has
        of = {p.login for p in persons(site) if groups & set(p.groups)}
        assert of and found <= {h for h in site.hosts
                                if of & {u.name for u in local_users(site, h)}}


def test_a_declared_deny_takes_the_host_and_what_lies_behind_it_out(tmp_path):
    """The entry's way is denied on the host, the pool's on the appliance: no one is told a way
    the rules refuse, and no guest of a host the file does not reach."""
    site_dir = _entered(tmp_path, """
  deny-entry: {from: {host: jump}, to: {class: file-server}, action: deny, order: early}
  deny-pool: {from: {segment: remote}, to: {segment: office}, action: deny, order: early,
              at: [router]}
  deny-admin: {from: {segment: remote}, to: {segment: admin}, action: deny, order: early,
               at: [router]}
""")
    text, _ = _ssh_file(site_dir, "operator", tmp_path / "operator.conf")
    assert re.findall(r"^Host (\S+)", text, re.M) == [ENTRY, "jump", "desk1.office.example.org"]


def test_a_profile_the_file_reaches_nothing_for_reads_of_no_ssh_config(entered, tmp_path):
    """A profile at the entry alone or nowhere, a site no flow of which opens ssh to a login host,
    a site without an entry, though its people reach their desks directly."""
    tree = entered[1]
    assert sorted(p for p in tree if p.startswith("ssh/")) == [
        f"ssh/{p}.conf" for p in ("keeper", "staff", "tenant", "visitor")]
    without = [tree["profiles/porter.md"], tree["profiles/outsider.md"]]
    two = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", two)
    with (two / "policy.yml").open("a") as policy:
        policy.write("  desks: {from: {segment: office}, to: {class: workstation}, "
                     "ports: [{proto: tcp, port: 22}], action: allow}\n")
    for site_dir in (SITES / "example", two):
        closed, _ = doc.user_tree(load_site(site_dir), site_dir)
        assert [p for p in closed if not p.endswith(".md")] == []
        without += closed.values()
    assert [t for t in without if "config.d" in t] == []


def test_a_name_that_would_stand_for_two_hosts_is_refused_with_both(tmp_path, monkeypatch,
                                                                    capsys):
    """ssh takes the first of two blocks and the second host is not reached: one file never
    has both."""
    site_dir, out = _entered(tmp_path), tmp_path / "out"
    monkeypatch.setattr(users, "ssh_ways", lambda site, groups, entries, hosts: (
        {"desk1": {"name": ENTRY, "via": "jump", "from": ()}}, {}))
    assert doc.main(["--site", str(site_dir), "--audience", "users", "--out", str(out)]) == 2
    assert ("the ssh config of the profile keeper: jump.example.org would stand for the hosts "
            "desk1 and jump") in capsys.readouterr().err
    assert not out.exists()


def test_a_guide_carries_no_administrators_ssh_config_and_no_host_by_it(tmp_path, monkeypatch):
    """The page of a profile `access: all` admits is the page without a config, and one sentence
    with the command; the file the command writes is the one the tree would have held."""
    site_dir = _entered(tmp_path)
    site = load_site(site_dir)
    tree = doc.user_tree(site, site_dir)[0]
    page = tree["profiles/operator.md"]
    text, _ = _ssh_file(site_dir, "operator", tmp_path / "operator.conf")
    assert (tmp_path / "operator.conf").stat().st_mode & 0o777 == 0o600
    assert "ssh/operator.conf" not in tree and "config.d" not in page
    told = [line for line in page.splitlines() if "fundament doc" in line]
    assert len(told) == 1 and "`fundament doc --ssh-config operator FILE`" in told[0]
    alone = {w for line in text.splitlines() for w in line.split()[1:] if line.startswith("Host ")
             } - {w for p in ("staff", "keeper") for w in tree[f"ssh/{p}.conf"].split()}
    hidden = {n for n in alone if "." in n and n != "store.example.org"}  # the shares name it
    assert hidden == {"anchor1.admin.example.org", "cell1.example.org", "hv1.office.example.org"}
    assert [n for n in sorted(hidden) for t in tree.values() if n in t] == []
    with monkeypatch.context() as m:
        m.setattr(users, "ssh_client", lambda *args: None)
        bare = doc.user_tree(site, site_dir)[0]["profiles/operator.md"]
    assert page.replace(f"\n{told[0]}\n", "", 1) == bare
    monkeypatch.setattr(users, "administers", lambda site, groups: False)
    assert doc.user_tree(site, site_dir)[0]["ssh/operator.conf"] == text


@pytest.mark.parametrize("profile, to, why", [
    ("operator", "example/operator.conf", "lies in the site directory"),
    ("staff", "example/doc/users/staff.conf", "lies in the site directory"),
    ("operator", "link/operator.conf", "lies in the site directory"),
    ("operator", "link-into/operator.conf", "lies in the site directory"),
    ("operator", "guide/operator.conf", "lies in the documentation tree"),
    ("operator", "guide/docs/ssh/operator.conf", "lies in the documentation tree"),
    ("operator", "EXAMPLE/operator.conf", ""),  # the site, where a name's case says nothing
    ("operator", "work/.cache/doc-users/operator.conf", "lies in the documentation tree"),
    ("operator", "work/.cache/doc/operator.conf", "lies in the documentation tree"),
    ("operator", "work/there.conf", "exists and is not overwritten"),
    ("operator", "work/dangling.conf", "exists and is not overwritten"),
    ("operator", "nowhere/operator.conf", "cannot write"),
    ("porter", "work/porter.conf", "the profile porter has none"),
    ("nobody", "work/nobody.conf", "no profile nobody; the profiles are keeper, operator")])
def test_an_ssh_config_is_written_only_to_a_new_file_outside_the_site_and_every_tree(
        tmp_path, monkeypatch, capsys, profile, to, why):
    site_dir, work = _entered(tmp_path), tmp_path / "work"
    (work / ".cache" / "doc-users").mkdir(parents=True)
    (work / ".cache" / "doc").mkdir()
    (work / "there.conf").write_text("mine")
    (work / "dangling.conf").symlink_to(work / "target.conf")
    (tmp_path / "link").symlink_to(site_dir)
    (tmp_path / "link-into").symlink_to(site_dir / "doc" / "users")
    monkeypatch.chdir(work)
    guide = tmp_path / "guide"
    assert doc.main(["--site", str(site_dir), "--audience", "users", "--out", str(guide)]) == 0
    capsys.readouterr()
    before = {p: p.read_text() for p in tmp_path.rglob("*") if p.is_file()}
    assert doc.main(["--site", str(site_dir), "--ssh-config", profile, str(tmp_path / to)]) == 2
    said = capsys.readouterr()
    assert why in said.err and said.out == ""
    assert {p: p.read_text() for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("beside", [("--out", "tree"), ("--reference-only",), ("--build",)])
def test_an_ssh_config_is_no_tree(tmp_path, beside):
    site_dir, to = _entered(tmp_path), tmp_path / "staff.conf"
    assert doc.main(["--site", str(site_dir), "--ssh-config", "staff", str(to), *beside]) == 2
    assert not to.exists()
    assert doc.main(["--site", str(site_dir), "--ssh-config", "staff", str(to)]) == 0


AWAY = "example-away"
GATE = "example-away-porch"
# The part's file as the guide's blocks need it: a twin of the site's entry, the gate; the node's
# forward of the gate's ssh at its address at home for the entry; the homes of a person and of the
# shared account; the site's shares the twin of its keeper serves. The part's own flow `admin-ssh`
# admits ssh from the gate to its desk.


def _homes_parent(node: str) -> dict:
    """A homes parent on the node's pool, mounted into the keeper at the homes share's export."""
    return {"pools": {"tank": {"host": node, "key": "none"}},
            "datasets": {"tank/people": {"parent": True, "homes": {"quota": "10G"},
                                         "mounts": [{"host": "vault", "path": "/srv/homes"}]}}}


AWAY_PART = {
    "twins": ["vault", "porch"], "homes": ["fay", "booth"],
    "shares": ["homes", "team", "library", "keys"],
    "storage": _homes_parent("case"),
    "segments": {"home": {"role": "internal", "prefix": "192.0.2.64/26"}},
    "services": {"entry": {
        "type": "ssh-bastion", "provided_by": {"host": "porch"}, "segments": ["office"],
        "forwards": [{"endpoint": "ssh", "via": "case", "segment": "home", "port": 2222,
                      "from": {"foreign": "home-entry"}}]}}}


def _away(tmp_path: Path) -> Path:
    """`example-home` with an SSH entry `porch` the part runs a twin of, a profile `crew` that
    logs in at the entry and on workstations, the part's own `kiosk` one, and a shared account
    `booth` of the crew."""
    site_dir = tmp_path / "example-home"
    shutil.copytree(SITES / "example-home", site_dir)
    (site_dir / "hosts" / "porch.yml").write_text(yaml.safe_dump({
        "kind": "container", "os": "debian-12", "classes": ["bastion"],
        "interfaces": [{"name": "net0", "type": "ethernet", "mac": "02:00:00:00:a7:01"}],
        "placement": {"parent": "rack", "vmid": 211, "storage": "rack-ct",
                      "chassis": {"memory": 512, "vcpus": 1, "disk": 4}}}))
    with (site_dir / "attachments" / "office.yml").open("a") as rows:
        rows.write("32: {owner: porch, interface: net0, plain: true}\n")
    with (site_dir / "services.yml").open("a") as rows:
        rows.write("entry: {type: ssh-bastion, provided_by: {host: porch}, segments: [office]}\n"
                   "files: {type: nfs, provided_by: {host: vault}, segments: [office]}\n")

    def share(name: str, path: str, classes: list[str], *options: str) -> dict:
        return {"service": "files", "export": f"/srv/{name}", "clients": {"segment": "office"},
                "sec": "sys", "mount": {"path": path, "classes": classes,
                                        **({"options": list(options)} if options else {})}}
    # The homes at /home; a share the gate mounts writable, one it mounts read-only, one it lacks.
    shares = {name: share(name, *row) for name, row in {
        "homes": ("/home", ["bastion", "workstation"]),
        "team": ("/srv/team", ["bastion"]),
        "library": ("/srv/library", ["bastion"], "ro"),
        "keys": ("/srv/keys", ["workstation"])}.items()}
    shares["homes"]["dataset"] = "tank/people"
    (site_dir / "storage.yml").write_text(yaml.safe_dump(
        {**_homes_parent("rack"), "shares": shares}))
    with (site_dir / "policy.yml").open("a") as rows:
        rows.write("  entry-ssh: {from: {segment: office}, to: {service: entry}, action: allow}\n")

    def identity(data) -> None:
        data["groups"]["crew"] = {"tier": "role", "gid": 3001}
        data["access"].update({"bastion": ["crew"], "workstation": ["crew"]})
        data["accounts"]["booth"] = {"kind": "shared", "uid": 3200, "groups": ["crew"],
                                     "home": "/home/booth", "shell": "/bin/bash",
                                     "auth": "pubkey", "pubkeys_from_group": "crew"}
    _edit(site_dir / "identity.yml", identity)
    _edit(site_dir / "people.yml", lambda d: d["profiles"].update({"crew": {
        "description": "Who stands at the part.", "groups": ["crew"],
        "deliveries": {"board": False}}}))
    _edit(site_dir / "hosts" / "kiosk.yml", lambda d: d.update({"classes": ["workstation"]}))
    _edit(site_dir / "hosts" / "case.yml", lambda d: d["interfaces"].extend([
        {"name": "eth1", "type": "ethernet", "mac": "02:00:00:00:b2:02", "bridge": "vmbr1"},
        {"name": "vmbr1", "type": "bridge"}]))

    def part(data) -> None:
        data.update(yaml.safe_load(yaml.safe_dump(AWAY_PART)))
        data["attachments"]["home"] = {40: {"owner": "case", "interface": "vmbr1"}}
        data["policy"]["foreign"] = {"home-entry": {"prefix": "192.0.2.96/32"}}
    _edit(site_dir / "parts" / f"{AWAY}.yml", part)
    return site_dir


def _guide(site_dir: Path) -> dict[str, str]:
    return doc.user_tree(load_site(site_dir), site_dir, [load_site(site_dir / AWAY)])[0]


@pytest.mark.skipif(shutil.which("ssh") is None, reason="no ssh on PATH")
def test_a_parts_block_names_no_host_a_person_may_not_reach(tmp_path):
    """The gate at the node's forward through the site's entry, the part's desk through the gate,
    by the part's rules; no twin a profile does not log in on, no travelling machine, no node.
    With a deny of the part's the desk is out; with a forward the entry is not a source of, the
    part is."""
    site_dir = _away(tmp_path)
    config = tmp_path / "crew.conf"
    config.write_text(_guide(site_dir)["ssh/crew.conf"])
    assert _way(config, GATE) == ("case.office.example.org", "porch.example.org")
    assert "port 2222" in subprocess.run(["ssh", "-G", "-F", str(config), GATE], check=True,
                                         capture_output=True, text=True, timeout=30).stdout
    assert _way(config, "kiosk") == ("kiosk.office.example.org", GATE)
    typed = {w for line in re.findall(r"^Host (.+)$", config.read_text(), re.M)
             for w in line.split()}
    assert typed == {"porch.example.org", "porch", GATE, "kiosk.office.example.org", "kiosk"}
    part = site_dir / "parts" / f"{AWAY}.yml"
    _edit(part, lambda d: d["policy"]["flows"].update({"gate-desk": {
        "from": {"host": "porch"}, "to": {"class": "workstation"}, "action": "deny",
        "order": "early"}}))
    text = _guide(site_dir)["ssh/crew.conf"]
    assert re.findall(r"^Host (.+)$", text, re.M)[-1] == GATE and "kiosk" not in text
    _edit(part, lambda d: d["policy"]["foreign"].update(
        {"home-entry": {"prefix": "192.0.2.97/32"}}))
    assert "ssh/crew.conf" not in _guide(site_dir)


def test_a_name_that_resolves_two_ways_is_refused_in_the_file(tmp_path, monkeypatch, capsys):
    """A twin typed by its original's name would stand for the site's host and the part's: ssh
    takes the first, so the guide is refused, not written."""
    site_dir, out = _away(tmp_path), tmp_path / "out"
    monkeypatch.setattr(users, "twin_name", lambda part, host: host)
    assert doc.main(["--site", str(site_dir), "--audience", "users", "--out", str(out)]) == 2
    assert ("the ssh config of the profile crew: porch would stand for the hosts porch and "
            f"porch in part {AWAY}") in capsys.readouterr().err
    assert not out.exists()


def test_the_way_home_names_only_the_homes_and_shares_the_parts_file_states(tmp_path):
    """Your home from the gate, once, and the persons whose homes went out counted, never named;
    the shared account's from the part's desk, in a second hop as the account; a share only where
    the gate mounts it writable, the homes share never on its own. Each host key is the part's
    half, under what the person types and what ssh asks about."""
    site_dir = _away(tmp_path)
    # Two public keys of the fixtures: the twin's half, and its original's at the site.
    keys = {at: " ".join((SITES / name / "public" / "site" / "ca" / "ssh.pub"
                          ).read_text().split()[2:4]) + "\n"
            for at, name in (("parts", "example"), ("site", "example-home"))}
    for at, half in ((site_dir / "public" / "parts" / AWAY, keys["parts"]),
                     (site_dir / "public", keys["site"])):
        (at / "host" / "porch").mkdir(parents=True)
        (at / "host" / "porch" / "ssh-host-key.pub").write_text(half)
    page = _guide(site_dir)[f"parts/{AWAY}.md"]
    lines = [line for line in page.splitlines() if line.startswith("rsync ")]
    assert lines == [f"rsync -a {GATE}: ./{AWAY}-home/",
                     f"rsync -a -e 'ssh -J {GATE}' booth@kiosk.office.example.org: ./{AWAY}-booth/",
                     f"rsync -a {GATE}:/srv/team/ ./{AWAY}-team/"]
    assert re.findall(r"\b(fay|bench-runner|vault|bench-\d|library|keys)\b", page) == []
    assert "/home" not in page
    assert "The homes of 1 person went out" in page
    row = next(line for line in page.splitlines() if line.startswith(f"| `{GATE}` |"))
    assert row == (f"| `{GATE}` | `[case.office.example.org]:2222` | "
                   f"`{users.fingerprint(keys['parts'])}` |")
    assert users.fingerprint(keys["site"]) not in page
    for homes in (["booth"], ["fay"], []):
        _edit(site_dir / "parts" / f"{AWAY}.yml", lambda d, h=homes: d.update({"homes": h}))
        page = _guide(site_dir)[f"parts/{AWAY}.md"]
        assert len([line for line in page.splitlines() if line.startswith("rsync ")]) == (
            2 + ("booth" in homes))
        assert ("booth" in page) == ("booth" in homes)
        assert ("went out with the part with\ntheir content" in page) == ("fay" in homes)


def test_a_profile_page_lists_a_share_only_where_its_hosts_mount_it(tmp_path):
    """`keys` is mounted by workstations; the gate is a bastion, which shares only an implied
    class with them."""
    site_dir = _away(tmp_path)
    _edit(site_dir / "hosts" / "shelf.yml", lambda d: d.update({"classes": ["workstation"]}))
    site = load_site(site_dir)

    def names(host: str) -> set[str]:
        return {r["share"] for r in users.data(site, "crew", [host])["shares"]}
    assert "team" in names("porch") and "keys" not in names("porch")
    assert "keys" in names("shelf")


def test_a_malformed_host_key_half_is_refused_naming_its_file(tmp_path, capsys):
    site_dir = _away(tmp_path)
    half = site_dir / "public" / "parts" / AWAY / "host" / "porch" / "ssh-host-key.pub"
    half.parent.mkdir(parents=True)
    half.write_text("ssh-ed25519 AAAAA\n")  # a shape the loader takes, a blob that is no base64
    out = tmp_path / "out"
    assert doc.main(["--site", str(site_dir), "--audience", "users", "--out", str(out)]) == 2
    assert f"public/parts/{AWAY}/host/porch/ssh-host-key.pub is not a public key" in (
        capsys.readouterr().err)


def test_the_reference_needs_no_site(tmp_path, capsys):
    """A reader whose site does not load still gets the release's reference."""
    out = tmp_path / "out"
    assert doc.main(["--reference-only", "--out", str(out)]) == 0
    config = (out / "zensical.toml").read_text()
    for page in ("index.md", "reference/catalogue/index.md", "reference/roles/linux/base.md",
                 "product/operate/index.md"):
        assert (out / "docs" / page).is_file(), page
        assert f'"{page}"' in config, page
    assert doc.main(["--site", str(SITES / "example"), "--reference-only", "--out", str(out)]) == 2


@pytest.mark.parametrize("spec, words", [
    ("daily", "daily"),
    ("*-*-* 02:00:00", "daily at 02:00"),
    ("*-*-* 00/3:00:00", "every 3 hours"),
    ("*-*-* *:15:00", "every hour at minute 15"),
    ("Sun *-*-* 04:30:00", "every Sunday at 04:30"),
    ("Mon..Fri *-*-* 02:00:00", "at `Mon..Fri *-*-* 02:00:00`"),
    ("*-*-1 02:00:00", "at `*-*-1 02:00:00`"),
])
def test_a_backup_schedule_reads_in_words_and_an_unknown_one_stays_quoted(spec, words):
    assert users.calendar_words(spec) == words


def test_a_dataset_outside_the_snapshot_roots_is_stated_without_snapshots(sites):
    """sanoid takes the backup roots and the trees snapshotted whole, never the pool's policy
    alone: `tank/scratch` lies beside the one root on a pool with a policy."""
    site = sites["example-two"]
    assert site.storage.pools["tank"].snapshots and not site.storage.pools["tank"].snapshot_root
    assert users.kept(site, "tank/scratch") == "no snapshots and no backup"
    assert users.kept(site, "tank/family").startswith("snapshots kept: ")


def test_every_site_catalogue_entry_has_a_line_on_its_page(sites):
    """A site's own class, type, profile, hardware row and role each have an entry the page
    anchors, and a host page links the class and the role it names."""
    site = sites["example"]
    own, base = site.catalogue, product_catalogue()
    env = doc.environment()
    pages = doc.site_handbook(env, site, SITES / "example", [], ROOT / "collections",
                              doc.handbook.Links(None), [])
    page = pages["site-catalogue.md"]
    entries = [("class", n) for n in own.classes if n not in base.classes]
    entries += [("type", n) for n in own.service_types if n not in base.service_types]
    entries += [("profile", n) for n in own.profiles if n not in base.profiles]
    entries += [("hardware", n) for n in own.hardware if n not in base.hardware]
    entries += [("role", n) for n, r in own.roles.items() if r.site]
    assert {k for k, _ in entries} == {"class", "type", "profile", "hardware", "role"}
    for kind, name in entries:
        assert f'<a id="{kind}-{name.replace(".", "-").replace("_", "-")}"></a>' in page, name
    host = doc.hosts(env, site)["hosts/desk1.md"]
    assert "(../site-catalogue.md#class-laptop)" in host
    assert "(../site-catalogue.md#role-example-site-journal)" in host


def test_a_site_without_a_catalogue_says_so_in_one_line(sites):
    bare = replace(sites["example-hosted"], catalogue=product_catalogue())
    page = doc.site_handbook(doc.environment(), bare, SITES / "example-hosted", [],
                             ROOT / "collections", doc.handbook.Links(None),
                             [])["site-catalogue.md"]
    assert "has no catalogue of its own" in page
    assert "##" not in page


def test_a_role_page_links_its_section_on_the_collection_page(sites):
    """Every link from a role's reference page ends at a page the tree has, on a heading of
    the role's name; the checkout's reference points at the docs beside it."""
    site_dir = SITES / "example"
    _, findings = check(site_dir, None)
    pages = doc.pages(sites["example"], site_dir, findings, ROOT / "collections", ROOT / "doc")
    link = re.compile(r"\[its section\]\(([^)#]+)#([^)]+)\)")
    found = 0
    for path, text in pages.items():
        if not (m := link.search(text)) or not path.startswith("reference/roles/"):
            continue
        target = os.path.normpath(os.path.join(os.path.dirname(path), m.group(1)))
        assert f"\n## {m.group(2)}\n" in pages[target], path
        found += 1
    assert found
    checkout = doc.checkout_reference(ROOT)
    assert "(../../../../linux.md#base)" in checkout["reference/roles/linux/base.md"]


def test_a_checkout_path_in_code_that_is_a_page_of_the_tree_is_a_link():
    """The copied product pages name sibling pages as `doc/<path>.md`; the tree links the ones
    it carries and leaves a path it does not carry as it is."""
    copied = doc.product_docs(ROOT / "doc", set())
    assert re.search(r"\[`doc/model/roles.md`\]\([^)]*roles\.md\)", "".join(copied.values()))
    bare = re.compile(r"(?<!\[)`(doc/[\w./-]+\.md)`")
    carried = {f"doc/{path.removeprefix('product/')}" for path in copied}
    assert [m for text in copied.values() for m in bare.findall(text) if m in carried] == []


def test_a_sites_handbook_holds_its_parts_pages_beside_its_own(capsys, monkeypatch):
    """The handbook does not omit a part: the model's pages of the part's load lie under
    `parts/<part>/` and in the navigation, every link of theirs stays in the tree, the start
    page names the part and the catalogue page its `values`. A part's path is no handbook;
    nor has a part a CA, clients or persons: each command refuses it and names the site's."""
    site_dir, at = SITES / "example-home", "parts/example-away/"
    _, findings = check(site_dir, None)
    pages = doc.pages(load_site(site_dir), site_dir, findings, ROOT / "collections",
                      ROOT / "doc", [load_site(site_dir / "example-away")])
    assert f"{at}hosts/kiosk.md" in pages and "hosts/kiosk.md" not in pages
    assert f"{at}hosts/kiosk.md" in str(doc.navigation(pages))
    dead = [(path, target) for path, text in pages.items() if path.startswith(at)
            for target in re.findall(r"\]\(([^)#\s]+)", text)
            if not re.match(r"[a-z]+:", target)
            and os.path.normpath(os.path.join(os.path.dirname(path), target)) not in pages]
    assert dead == []
    assert "| Part example-away |" in pages["index.md"]
    assert "## Class values of part example-away" in pages["site-catalogue.md"]
    part = str(site_dir / "example-away")
    monkeypatch.delenv(AGENT_SESSION, raising=False)
    for main, argv in ((doc.main, ["--site", part]), (clients.main, ["--site", part]),
                       (ca.main, ["client-config", "--site", part]),
                       (ca.main, ["revoke", "--site", part, "fay"]),
                       (person.main, ["enrol", "--site", part, "none.enrolment"])):
        assert main(argv) == 2, argv
        assert (f"{part} is part example-away of a site, and this command takes the site: "
                f"{site_dir}") in capsys.readouterr().err, argv

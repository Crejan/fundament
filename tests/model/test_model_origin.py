"""A site takes hosts, catalogue and identity from an origin site of its repository
(`site.yml origin`, `origin.yml`), composed at load: the contracts and their traps, on the
invented pair example-home (the origin) and example-away (the site its benches visit and its
keeper stands in at)."""

from __future__ import annotations

import base64
import configparser
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from cryptography import x509

from fundament_cli import doc
from fundament_cli.converge import targets
from fundament_cli.converge.errors import Refused
from fundament_model import ModelError, inventory, load_site
from fundament_model.bindings import ca_names
from fundament_model.origin import visitor_trust
from fundament_model.profile_table import Param, bound_values, level_values
from fundament_model.query import addresses, fqdn
from fundament_model.secret_slots import derive

ROOT = Path(__file__).resolve().parents[2]
SITES = Path(__file__).resolve().parent / "fixtures" / "sites"
HOME, AWAY = SITES / "example-home", SITES / "example-away"


@pytest.fixture(scope="module")
def away():
    return load_site(AWAY)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository (a `.git` directory marks it) holding copies of both sites."""
    root = tmp_path.resolve() / "repo"
    (root / ".git").mkdir(parents=True)
    for site in (HOME, AWAY):
        shutil.copytree(site, root / site.name)
    return root


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text()
    assert old in text, f"{old!r} not in {path}"
    path.write_text(text.replace(old, new))


def _problems(site_dir: Path) -> list[str]:
    with pytest.raises(ModelError) as caught:
        load_site(site_dir)
    return caught.value.problems


def test_visitor_keeps_its_origin_fqdn(away):
    """A bench of the listed class is a device here, under its origin FQDN, at its origin
    index plus the offset with its origin MAC; the parked bench, the machine of another class
    and the BMC's row stay home. Identity is the origin's, persons the site's own."""
    origin = away.origin
    visitors = {name for name, h in away.hosts.items() if h.origin == origin.info.name}
    assert visitors == {"bench-1", "bench-2"}
    for name in visitors:
        assert away.hosts[name].kind == "device"
        assert fqdn(away, name) == fqdn(origin, name) is not None
        assert {(a.segment, a.index, a.mac) for a in addresses(away, name)} == {
            (a.segment, a.index + 100, a.mac) for a in addresses(origin, name)
            if a.interface != "bmc"}
    assert away.identity.groups == origin.identity.groups
    assert away.identity.accounts == origin.identity.accounts
    assert set(away.persons) == {"fay"} and not origin.persons


def test_visitor_is_never_a_converge_target(away):
    """The operator's acceptance: no visitor is converged or reconfigured from the site it
    visits. It is no inventory host, a limit naming it is refused, and it derives no slot,
    so the site's store holds nothing of it."""
    inv = inventory(away)
    visitors = sorted(name for name, h in away.hosts.items() if h.origin)
    assert visitors and not set(visitors) & set(inv.hosts)
    refs = [d.ref for d in derive(away)[0]]
    assert not [r for r in refs for v in visitors if r.startswith(f"host/{v}/")]
    for name in visitors:
        with pytest.raises(Refused, match=f"--limit {name}: a visitor from origin example-home"):
            targets.targets(away, inv, [name])


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs ssh-keygen")
def test_a_visitors_host_certificate_verifies_at_the_site(repo):
    """A visitor keeps the host certificates its origin's CA signs. A client here holding the
    site's own `@cert-authority *` line and the origin's line finds the origin's CA for every
    name a visitor is reached by, and for no host of the site: the trap is the stand-in, which
    answers under its origin name with a certificate of the site's CA."""
    away = load_site(repo / "example-away")
    origin = away.origin
    trust = visitor_trust(away)
    assert away.ssh_ca_public.split()[1] != origin.ssh_ca_public.split()[1]
    known = repo / "known_hosts"
    known.write_text(f"@cert-authority * {away.ssh_ca_public}\n{trust.ssh}\n")

    def cas(name: str) -> set[str]:
        found = subprocess.run(["ssh-keygen", "-F", name, "-f", str(known)],
                               capture_output=True, text=True, check=False).stdout
        return {line.split()[3] for line in found.splitlines()
                if line.startswith("@cert-authority ")}

    own, theirs = away.ssh_ca_public.split()[1], origin.ssh_ca_public.split()[1]
    assert set(ca_names(away, "vault")) == set(ca_names(origin, "vault"))
    for host in away.hosts:
        for name in ca_names(away, host):
            assert cas(name) == ({own, theirs} if away.hosts[host].origin else {own}), name
    assert visitor_trust(origin) is None


COLLECTIONS = ROOT / "collections" / "ansible_collections" / "fundament"
HOST_TLS = COLLECTIONS / "linux" / "roles" / "host_tls"
NFS_TLS = COLLECTIONS / "storage" / "roles" / "nfs_tls"


def _tls_site(site: Path) -> None:
    """The kiosk, a tls-host, provides the service for agents and serves the office an mtls
    share the keeper mounts; the keeper, a stand-in whose names its origin host has too,
    provides the broker."""
    _edit(site / "hosts" / "kiosk.yml", "classes: [managed]", "classes: [tls-host]")
    release = {"url": "https://releases.example.org/tools.tar.gz", "sha256": "0" * 64}
    with (site / "services.yml").open("a") as services:
        yaml.safe_dump({
            "files": {"type": "nfs", "provided_by": {"host": "kiosk"}, "segments": ["office"]},
            "approvals": {"type": "approval-broker", "provided_by": {"host": "vault"},
                          "params": {"release": dict(release)}},
            "agents": {"type": "player", "provided_by": {"host": "kiosk"},
                       "params": {"groups": ["bench-team"], "release": dict(release)}},
        }, services)
    (site / "storage.yml").write_text(yaml.safe_dump({"shares": {"files": {
        "service": "files", "export": "/srv/files", "clients": {"segment": "office"},
        "sec": "sys", "xprtsec": "mtls",
        "mount": {"path": "/srv/files", "classes": ["keeper"]}}}}))


def _written(role: Path, dest: str, site, host: str, held: str = "", **variables) -> str:
    """What the role's task for `dest` writes, through Ansible's own templar, given the
    host's bound inputs, what earlier tasks registered, and the file the host holds where the
    role reads it back."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template
    from collection_loader import init_collections

    init_collections()
    loader = DataLoader()
    tasks = [t for b in loader.load_from_file(str(role / "tasks" / "main.yml"),
                                              trusted_as_template=True)
             for t in b.get("block", [b])]
    [(task, args)] = [(t, t[m]) for t in tasks for m in ("ansible.builtin.copy",
                      "ansible.builtin.template") if t.get(m, {}).get("dest") == dest]
    read = {t["register"]: {"content": base64.b64encode(held.encode()).decode()}
            for t in tasks if t.get("ansible.builtin.slurp", {}).get("src") == dest}
    values, problems = bound_values(site, host)
    assert problems == []
    prefix = f"fundament.{role.parents[1].name}.{role.name}."
    variables |= read | {k.removeprefix(prefix): p.value for k, p in values.items()
                         if k.startswith(prefix)}
    templar = Templar(loader=loader, variables=variables)
    variables |= {k: templar.template(v) for k, v in task.get("vars", {}).items()}
    source = args.get("content") or trust_as_template(
        (role / "templates" / args["src"]).read_text())
    return Templar(loader=loader, variables=variables).template(source)


def _certs(pem: str) -> list[x509.Certificate]:
    return x509.load_pem_x509_certificates(pem.encode())


def _player_root() -> str:
    role = COLLECTIONS / "workstation" / "roles" / "player"
    return yaml.safe_load((role / "vars" / "main.yml").read_text())["player_tls_root"]


@pytest.mark.parametrize("signed", [True, False])
def test_approval_tls_trusts_the_sites_root_alone(repo, signed):
    """The broker's TLS is verified by the site's root and no other, on a site with visitors
    too: the origin's CA signs the broker's very names for the host the broker's host stands in
    for, and a root has no name scope. A widened file narrows, also where daemon renewal keeps
    the certificate and nothing is signed."""
    _tls_site(repo / "example-away")
    away = load_site(repo / "example-away")
    assert set(ca_names(away, "vault")) == set(ca_names(away.origin, "vault"))
    own, theirs = away.site_ca_cert, away.origin.site_ca_cert
    assert _certs(own) != _certs(theirs)
    for host in ("kiosk", "vault"):
        written = _written(HOST_TLS, _player_root(), away, host, held=own + theirs,
                           host_tls_signed={"ca": own} if signed else {"skipped": True})
        assert _certs(written) == _certs(own)


def test_tlshd_verifies_both_its_ends_by_the_sites_root(repo):
    """A server and a client of an xprtsec share on a site with visitors: the file both
    sections name is the one held to the site root above."""
    _tls_site(repo / "example-away")
    away = load_site(repo / "example-away")
    assert visitor_trust(away) is not None
    for host in ("kiosk", "vault"):
        conf = configparser.ConfigParser()
        conf.read_string(_written(NFS_TLS, "/etc/tlshd.conf", away, host))
        assert {conf[f"authenticate.{end}"]["x509.truststore"]
                for end in ("client", "server")} == {_player_root()}


def _outside(repo: Path, tmp_path: Path) -> str:
    shutil.move(repo / "example-home", tmp_path / "example-home")
    return "../../example-home"


def _linked(repo: Path, tmp_path: Path) -> str:
    os.symlink(repo / "example-home", repo / "linked")
    return "../linked"


def _two_levels(repo: Path, tmp_path: Path) -> str:
    (repo / "example-home" / "site.yml").write_text(
        (repo / "example-home" / "site.yml").read_text() + "origin: ../example-away\n")
    return "../example-home"


def _other_release(repo: Path, tmp_path: Path) -> str:
    _edit(repo / "example-home" / "site.yml", 'release: "0.6"', 'release: "0.5"')
    return "../example-home"


def _same_name(repo: Path, tmp_path: Path) -> str:
    """Beside the site, in a directory of the same name elsewhere in the repository."""
    (repo / "other").mkdir()
    shutil.move(repo / "example-home", repo / "other" / "example-away")
    _edit(repo / "other" / "example-away" / "site.yml", "name: example-home",
          "name: example-away")
    return "../other/example-away"


@pytest.mark.parametrize("prepare, problem", [
    (_same_name, "both are named example-away; a site and its origin differ in name"),
    (_outside, "lies outside the site's repository"),
    (_linked, "is a link; no link on the way to the origin"),
    (lambda repo, tmp_path: str(repo / "example-home"), "an absolute path"),
    (lambda repo, tmp_path: "..", "holds the site; the origin lies beside it"),
    (lambda repo, tmp_path: "../nothing", "is no directory"),
    (_two_levels, "names an origin of its own; an origin is one level"),
    (_other_release, "a site and its origin pin one release"),
])
def test_origin_lies_in_the_sites_repository(repo, tmp_path, prepare, problem):
    """The origin follows the rules of shared roles: relative, inside the site's repository,
    beside the site, no link on the way; one level, one release pin."""
    field = prepare(repo, tmp_path)
    _edit(repo / "example-away" / "site.yml", "origin: ../example-home", f"origin: '{field}'")
    problems = _problems(repo / "example-away")
    assert any(problem in p for p in problems), problems


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/bench-1.yml", None, "kind: device\n", "a host has one home"),
    ("attachments/office.yml", None, "50: {owner: bench-2, mac: \"02:00:00:00:a2:01\"}\n",
     "its attachments come from there"),
    ("attachments/office.yml", None, "110: {owner: kiosk, interface: lan0}\n",
     "its origin index plus the offset"),
    ("identity.yml", None, "groups: {}\n", "the site holds none of its own"),
    ("segments.yml", "zone: office", "zone: booth",
     "a mapped segment carries the origin's zone"),
])
def test_a_visitor_has_one_home(repo, rel, old, new, problem):
    """What the site writes beside its visitors and the origin's identity is refused, never
    merged: a host file or a row of a visitor, an index a visitor takes, an identity of its
    own, a mapped segment under another zone."""
    path = repo / "example-away" / rel
    if old is None:
        path.write_text((path.read_text() if path.exists() else "") + new)
    else:
        _edit(path, old, new)
    problems = _problems(repo / "example-away")
    assert any(problem in p for p in problems), problems


def test_a_visitor_its_origin_firewall_keeps_from_the_sites_ssh_is_a_finding(repo):
    """The failure seen when a machine moved: its own firewall, the origin's rules, admits
    the visited site's controller to no ssh. The site loads and says so."""
    _edit(repo / "example-home" / "policy.yml",
          "  away-ssh: {from: {foreign: away-office}, to: {service: sshd}, action: allow}\n", "")
    lines = [f for f in load_site(repo / "example-away").findings if f.startswith("visitor ")]
    assert [line.split(":")[0] for line in lines] == ["visitor bench-1", "visitor bench-2"]
    assert "198.51.100.128/25 of this site's admin-sources to no ssh" in lines[0]


def test_stand_in_keeps_its_origin_fqdn(away):
    """The keeper is its origin host whole under its origin FQDN, on this site's parent and
    storage, with its origin rows; it is converged here with slots of this site's own. Its
    origin value for a role it does not run here is dropped and named, never kept silently."""
    origin, vault = away.origin, away.hosts["vault"]
    there = origin.hosts["vault"]
    assert vault.stand_in == origin.info.name and vault.origin is None
    assert fqdn(away, "vault") == fqdn(origin, "vault") is not None
    assert (vault.kind, vault.classes, vault.interfaces) == (
        there.kind, there.classes, there.interfaces)
    assert (vault.placement.parent, vault.placement.storage, vault.placement.vmid) == (
        "case", "case-ct", there.placement.vmid)
    rows = {(r.segment, r.index, r.static, r.plain) for r in away.rows if r.owner == "vault"}
    assert rows == {(r.segment, r.index, r.static, r.plain)
                    for r in origin.rows if r.owner == "vault"}
    assert "vault" in inventory(away).hosts
    assert targets.targets(away, inventory(away), ["vault"]).hosts == ("vault",)
    assert "host/vault/ssh-host-key" in {d.ref for d in derive(away)[0]}
    assert there.params and not vault.params
    assert [f for f in away.findings if f.startswith("stand-in vault:")] == [
        "stand-in vault: 1 value(s) of origin example-home for fundament.linux.fail2ban, "
        "which it does not run here, dropped (fundament.linux.fail2ban.fail2ban_maxretry)"]


def test_stand_in_page_says_what_it_does_here(repo):
    """A stand-in's origin note tells of its origin host's roles: it goes where the stand-in
    runs fewer of them here (the keeper signs no host certificate here), and a note its
    `origin.yml` entry gives takes its place. The origin's own host keeps its note."""
    there = "Signs the bench team's host certificates."
    _edit(repo / "example-home" / "hosts" / "vault.yml", "kind: container\n",
          f"kind: container\nnote: {there}\n")
    away = load_site(repo / "example-away")
    assert (away.origin.hosts["vault"].note, away.hosts["vault"].note) == (there, None)
    _edit(repo / "example-away" / "origin.yml", "hosts: [vault]",
          "hosts: [{vault: {note: Keeps the bench team's files.}}]")
    away = load_site(repo / "example-away")
    assert (away.origin.hosts["vault"].note, away.hosts["vault"].note) == (
        there, "Keeps the bench team's files.")


def test_site_row_never_redefines_origin_row(repo, away):
    """The origin's catalogue lies between the product's and the site's: its classes serve the
    site's stand-in unrestated, its class values are a level under the site's, and a site row
    named like one of its rows is refused as a product's is. A site value on the same class and
    key wins and the site catalogue page names the origin value it replaces."""
    values = level_values(away, "vault")[0]
    assert values["fundament.linux.host_kit.host_kit_keep_builds"] == Param(2, "site-class")
    assert values["fundament.linux.ssh_server.ssh_server_allow_groups"] == Param(
        ["root", "bench-team"], "origin-class")
    page = doc.site_handbook(doc.environment(), away, AWAY, [], ROOT / "collections",
                             doc.handbook.Links(None), [])["site-catalogue.md"]
    assert "overrides origin example-home's value 5" in page
    assert 'id="class-keeper"' not in page
    (repo / "example-away" / "catalogue" / "classes.yml").write_text(
        "keeper:\n  description: Restated.\n  kinds: [container]\n")
    problems = _problems(repo / "example-away")
    assert any("class keeper is a row of origin example-home; a site adds rows under its own "
               "names and never redefines one" in p for p in problems), problems


_LINK = re.compile(r"\]\(([^)#\s]+)(?:#([^)\s]+))?\)")


def _anchors(text: str) -> set[str]:
    """The ids of a page: its explicit anchors and its headings, slugged as the build does."""
    ids = set(re.findall(r'<a id="([^"]+)"></a>', text))
    return ids | {re.sub(r"[-\s]+", "-", re.sub(r"[^\w\s-]", "", h).strip().lower())
                  for h in re.findall(r"^#+ (.+)$", text, re.M)}


def test_every_link_on_a_site_catalogue_page_with_an_origin_resolves(repo):
    """The site catalogue page of a site with an origin links the origin's rows it takes to
    the tree's catalogue reference, which carries them: the origin's class a site value lands
    on, and the origin's profile that runs a role of the roles directory both sites share (the
    trap: the site lists the role as its own, the profile is no product row)."""
    role = Path("ansible_collections", "example", "site", "roles", "realtime")
    shutil.copytree(SITES / "example" / "collections" / role, repo / "collections" / role)
    for name in (HOME.name, AWAY.name):
        site_yml = repo / name / "site.yml"
        site_yml.write_text(site_yml.read_text() + "site_roles: ../collections\n")
    (repo / HOME.name / "catalogue" / "profiles.yml").write_text(
        (repo / HOME.name / "catalogue" / "profiles.yml").read_text()
        + "profiles:\n  bench-tune:\n    - {role: example.site.realtime, phase: os}\n")
    _edit(repo / HOME.name / "catalogue" / "classes.yml", "  implies: [managed]\nkeeper:",
          "  implies: [managed]\n  profiles: [bench-tune]\nkeeper:")
    site_dir = repo / AWAY.name
    pages = doc.pages(load_site(site_dir), site_dir, [], ROOT / "collections", None)
    page = pages["site-catalogue.md"]
    assert "(reference/catalogue/profiles.md#bench-tune)" in page
    assert "(reference/catalogue/classes.md#keeper)" in page
    for path, fragment in _LINK.findall(page):
        assert path in pages, path
        assert not fragment or fragment in _anchors(pages[path]), f"{path}#{fragment}"


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/vault.yml", None, "kind: device\n", "a stand-in from origin example-home as well"),
    ("attachments/office.yml", None, "40: {owner: vault, interface: net0}\n",
     "its attachments come from there"),
    ("attachments/office.yml", None, "31: {owner: kiosk, interface: lan0}\n",
     "stand-in vault's from origin example-home (its origin index)"),
    ("origin.yml", "hosts: [vault]", "hosts: [vault, shelf]",
     "a machine without a placement in its origin"),
    ("origin.yml", "hosts: [vault]", "hosts: [vault, nothing]", "nothing is no host of origin"),
    ("origin.yml", "parent: case", "parent: kiosk-2", "parent kiosk-2 is no host of this site"),
    ("segments.yml", "zone: office", "zone: booth", "a stand-in keeps its origin FQDN"),
])
def test_a_stand_in_has_one_home(repo, rel, old, new, problem):
    """A stand-in comes whole from its origin and only from there: a host file, a row or an
    index of the site's that it takes is refused, and so is a name the origin holds no guest
    of, a parent the site lacks, or a zone that would rename it."""
    path = repo / "example-away" / rel
    if old is None:
        path.write_text((path.read_text() if path.exists() else "") + new)
    else:
        _edit(path, old, new)
    problems = _problems(repo / "example-away")
    assert any(problem in p for p in problems), problems

"""A site takes hosts and identity from an origin site of its repository (`site.yml origin`,
`origin.yml`), composed at load: the contracts and their traps, on the invented pair
example-home (the origin) and example-away (the site its benches visit)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from fundament_cli.converge import targets
from fundament_cli.converge.errors import Refused
from fundament_model import ModelError, inventory, load_site
from fundament_model.query import addresses, fqdn
from fundament_model.secret_slots import derive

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


@pytest.mark.parametrize("prepare, problem", [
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

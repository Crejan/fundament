"""Sites of one repository share their roles (fix-3): `site.yml site_roles` names a
collections directory beside the site, resolved without links and inside the repository; the
contract and each trap."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from fundament_cli.converge import targets
from fundament_model import ModelError, load_site, site_role_problems, site_roles_root
from fundament_model.rolespecs import main as catalogue_roles
from fundament_model.site_roles import repository_of

EXAMPLE = Path(__file__).resolve().parent / "fixtures" / "sites" / "example"
ROLE = Path("ansible_collections", "example", "site", "roles", "realtime")


def _site_roles(site) -> dict:
    return {name: role for name, role in site.catalogue.roles.items() if role.site}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository (a `.git` directory marks it) holding two copies of the example site,
    `one` and `two`, and their roles in `collections/` beside them."""
    root = tmp_path.resolve() / "repo"
    (root / ".git").mkdir(parents=True)
    for name in ("one", "two"):
        shutil.copytree(EXAMPLE, root / name)
        site = root / name / "site.yml"
        text = site.read_text()
        assert "name: example\n" in text
        site.write_text(text.replace("name: example\n", f"name: {name}\n")
                        + "site_roles: ../collections\n")
    shutil.move(root / "one" / "collections", root / "collections")
    shutil.rmtree(root / "two" / "collections")
    return root


def test_two_sites_of_one_repository_read_the_same_roles(repo, tmp_path):
    one, two = load_site(repo / "one"), load_site(repo / "two")
    assert _site_roles(one) and _site_roles(one) == _site_roles(two)
    assert _site_roles(one) == _site_roles(load_site(EXAMPLE))
    shared = repo / "collections"
    assert site_roles_root(repo / "one") == site_roles_root(repo / "two") == shared
    assert site_role_problems(repo / "one", shared) == []
    # The converge stages a role from the shared directory and checks that tree.
    assert Path(targets.site_role_sources(one, repo / "one")["example.site.realtime"]) == \
        shared / ROLE
    out = tmp_path / "roles.yml"
    assert catalogue_roles(["--site", "--out", str(out), str(repo / "two")]) == 0
    assert "example.site.realtime" in out.read_text()


def test_a_link_under_the_shared_directory_is_refused(repo, tmp_path):
    os.symlink(tmp_path, repo / "collections" / "ansible_collections" / "elsewhere")
    with pytest.raises(ModelError, match="collections/ansible_collections/elsewhere is a link"):
        load_site(repo / "one")


def _outside(repo: Path, tmp_path: Path) -> str:
    shutil.move(repo / "collections", tmp_path / "collections")
    return "../../collections"


def _linked(repo: Path, tmp_path: Path) -> str:
    shutil.move(repo / "collections", tmp_path / "elsewhere")
    os.symlink(tmp_path / "elsewhere", repo / "collections")
    return "../collections"


def _both(repo: Path, tmp_path: Path) -> str:
    shutil.copytree(repo / "collections", repo / "one" / "collections")
    return "../collections"


def _no_repository(repo: Path, tmp_path: Path) -> str:
    if repository_of(repo.parent) is not None:
        pytest.skip("the temporary directory lies inside a repository")
    (repo / ".git").rmdir()
    return "../collections"


@pytest.mark.parametrize("prepare, problem", [
    (_outside, "lies outside the site's repository"),
    (_linked, "is a link; no link on the way to shared roles"),
    (_both, "and collections/ both; a site has one roles directory"),
    (_no_repository, "the site lies in no repository"),
    (lambda repo, tmp_path: str(repo / "collections"), "an absolute path"),
    (lambda repo, tmp_path: "..", "holds the site; a shared directory lies beside it"),
    (lambda repo, tmp_path: "collections", "lies inside the site"),
    (lambda repo, tmp_path: "../nothing", "is no directory"),
    (lambda repo, tmp_path: "../{{ x }}", "a path of plain components"),
])
def test_the_traps_of_a_shared_directory(repo, tmp_path, prepare, problem):
    field = prepare(repo, tmp_path)
    site = repo / "one" / "site.yml"
    site.write_text(site.read_text().replace("site_roles: ../collections\n",
                                             f"site_roles: '{field}'\n"))
    with pytest.raises(ModelError) as caught:
        load_site(repo / "one")
    assert any(problem in p for p in caught.value.problems), caught.value.problems
    with pytest.raises(ModelError, match=problem.replace("(", r"\(")):
        site_roles_root(repo / "one")

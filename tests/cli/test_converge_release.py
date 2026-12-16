"""The installed release carries its collections:
the CLI wheel ships it as package data, and the runner finds it there; a source checkout
finds collections/ instead."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest
import yaml
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from fundament_cli import doc
from fundament_cli.converge import release
from fundament_model import load_site, product_catalogue

ROOT = Path(__file__).resolve().parents[2]
CORE = "fundament_cli/collections/ansible_collections/fundament/core"
PROBE = ("import sys; sys.path.insert(0, sys.argv[1]); "
         "from fundament_cli.converge import preflight, release; "
         "print(release.collection_root()); print(release.product_checkout()); "
         "print(preflight.checkout_refusals())")


@pytest.fixture(scope="module")
def wheel(tmp_path_factory) -> Path:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    out = tmp_path_factory.mktemp("wheel")
    env = {**os.environ, "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR",
                                                        str(ROOT / ".cache" / "uv"))}
    subprocess.run([uv, "build", "--wheel", "--no-build-isolation", "--out-dir", str(out),
                    str(ROOT / "python" / "cli")], check=True, capture_output=True, env=env,
                   cwd=ROOT)
    (built,) = out.glob("*.whl")
    return built


def test_the_wheel_carries_every_product_role(wheel, tmp_path):
    """Without force-include a source checkout still passes, and only an installed release
    breaks."""
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(tmp_path)
    root = tmp_path / "fundament_cli" / "collections"
    assert release.role_refusals(product_catalogue().roles, root) == []
    assert release.dependency_refusals(root) == []
    assert release.kit_refusals(root) == []
    for dependency in ("community/proxmox", "community/general", "ansible/posix"):
        assert (root / "ansible_collections" / dependency / "MANIFEST.json").is_file()


def _release_with(tmp_path: Path, versions: dict[str, str]) -> Path:
    base = tmp_path / "ansible_collections"
    shutil.copytree(ROOT / "collections" / "ansible_collections" / "fundament" / "core",
                    base / "fundament" / "core")
    for name, found in versions.items():
        manifest = base.joinpath(*name.split("."), "MANIFEST.json")
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"collection_info": {"version": found}}))
    return tmp_path


def _pins() -> dict[str, str]:
    galaxy = ROOT / "collections" / "ansible_collections" / "fundament" / "core" / "galaxy.yml"
    return yaml.safe_load(galaxy.read_text())["dependencies"]


def _locked() -> dict[str, str]:
    lock = json.loads((ROOT / "collections" / "requirements.lock.json").read_text())
    return {row["name"]: row["version"] for row in lock["collections"]}


def test_the_lock_holds_every_pin_inside_its_range():
    for name, wanted in _pins().items():
        assert Version(_locked()[name]) in SpecifierSet(wanted), name


def test_the_lock_holds_what_its_collections_depend_on():
    """--no-deps installs the lock alone: a transitive dependency left out stays missing."""
    base = ROOT / "collections" / "ansible_collections"
    for name in _locked():
        manifest = json.loads(base.joinpath(*name.split("."), "MANIFEST.json").read_text())
        assert set(manifest["collection_info"]["dependencies"]) <= set(_locked()), name


def test_a_missing_dependency_is_refused_by_name_and_range(tmp_path):
    versions = {n: v for n, v in _locked().items() if n != "community.general"}
    [refusal] = release.dependency_refusals(_release_with(tmp_path, versions))
    assert f"collection community.general {_pins()['community.general']}: not in" in refusal


def test_a_dependency_outside_its_range_is_refused(tmp_path):
    root = _release_with(tmp_path, {**_locked(), "ansible.posix": "0.1.0"})
    [refusal] = release.dependency_refusals(root)
    assert "ansible.posix" in refusal and "the release carries 0.1.0" in refusal


def test_every_collection_of_the_os_table_is_in_the_release():
    """And a family without one is known, nothing shipped; product keys follow the convention."""
    cat = product_catalogue()
    named = {f.collection for f in cat.os_families.values() if f.collection is not None}
    assert named == {"fundament.linux"}
    base = release.collection_root() / "ansible_collections"
    assert all((base / c.replace(".", "/") / "galaxy.yml").is_file() for c in named)
    for key, row in cat.os_definitions.items():
        assert key == "-".join(filter(None, (row.family, row.release, row.variant)))


def test_the_wheel_carries_the_core_collection(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    for path in ("galaxy.yml", "meta/runtime.yml", "playbooks/converge.yml",
                 "plugins/inventory/site.py", "plugins/callback/report.py",
                 "plugins/action/preflight.py"):
        assert f"{CORE}/{path}" in names, path
    assert not [n for n in names if "__pycache__" in n]


def test_the_wheel_carries_the_product_docs(wheel):
    """The hand-written pages and the schema file they link; never `doc/generated/`."""
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    for path in ("doc/operate/index.md", "doc/model/index.md", "model/README.md"):
        assert f"fundament_cli/product/{path}" in names, path
    assert not [n for n in names if n.startswith("fundament_cli/product/doc/generated/")]


def _identity_of_build(uv: str, clone: Path, out: Path) -> str:
    """What `fundament --version` prints for the CLI wheel built from `clone`, run from its
    unpacked files."""
    subprocess.run([uv, "build", "--wheel", "--no-build-isolation", "--python", sys.executable,
                    "--out-dir", str(out), str(clone / "python" / "cli")], check=True,
                   capture_output=True, cwd=clone,
                   env={**os.environ, "UV_CACHE_DIR": os.environ.get(
                       "UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))})
    (built,) = out.glob("*.whl")
    with zipfile.ZipFile(built) as archive:
        archive.extractall(out / "unpacked")
    built.unlink()
    r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                        "from fundament_cli.converge import release; print(release.identity())",
                        str(out / "unpacked")], capture_output=True, text=True, check=True,
                       env={k: os.environ[k] for k in ("PATH", "HOME")})
    return r.stdout.strip()


def test_a_build_says_whether_it_is_a_release(tmp_path):
    """The three cases, in a throwaway clone so no tag of the repository is touched: the tag
    `v<version>` on the built commit with a clean tree is the release; no such tag, and the tag
    on another commit with changed files, each name why they are none."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    clone = tmp_path / "clone"
    git = ["git", "-C", str(clone), "-c", "user.name=t", "-c", "user.email=t@example.org"]
    subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)], check=True)
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()

    assert _identity_of_build(uv, clone, tmp_path / "none") == (
        f"fundament {version} (not a release: no tag v{version}; built from {head})")
    subprocess.run([*git, "tag", f"v{version}"], check=True)
    assert _identity_of_build(uv, clone, tmp_path / "tagged") == (
        f"fundament {version} (release v{version}, built from {head})")
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "later"], check=True)
    (clone / "changed").write_text("")
    later = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True,
                           check=True).stdout.strip()
    assert _identity_of_build(uv, clone, tmp_path / "elsewhere") == (
        f"fundament {version} (not a release: tag v{version} is on another commit, "
        f"changed files; built from {later})")


DOC_PROBE = ("import sys; sys.path.insert(0, sys.argv[1]); "
             "from fundament_cli.converge import release; print(release.doc_root())")


def test_fundament_doc_links_the_task_pages_of_the_packaged_docs(wheel, tmp_path):
    """Installed, the docs root is the wheel's; the tree carries its pages under product/,
    the handbook links the task pages, and no link leads into a generated/ the tree lacks."""
    site_packages = tmp_path / "site-packages"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(site_packages)
    r = subprocess.run([sys.executable, "-c", DOC_PROBE, str(site_packages)],
                       capture_output=True, text=True, check=True,
                       env={k: os.environ[k] for k in ("PATH", "HOME")})
    root = Path(r.stdout.strip())
    assert root == site_packages / "fundament_cli" / "product" / "doc"
    site_dir = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
    pages = doc.pages(load_site(site_dir), site_dir, [], ROOT / "collections", root)
    assert "[Add a host of an existing class](product/operate/add-host.md)" in pages["index.md"]
    assert "product/site-model.md" in pages
    assert "](../../model/README.md" not in pages["product/model/index.md"]
    assert "](../../reference/roles/index.md)" in pages["product/model/index.md"]
    assert "](../../adr-index.md)" in pages["product/model/index.md"]
    assert "(product/adr/release-carries-every-collection.md)" in pages["adr-index.md"]
    assert not [p for p, text in pages.items() if p.startswith("product/")
                and "generated/" in "".join(re.findall(r"\]\(([^)]*)\)", text))]


def test_an_installed_release_finds_its_collection_as_package_data(wheel, tmp_path):
    """cli-iface: installed under a path with a `.claude/worktrees` segment (a uv tool
    directory redirected into a worktree): no checkout, so nothing the boundary refuses."""
    site = tmp_path / ".claude" / "worktrees" / "x" / "site-packages"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(site)
    r = subprocess.run([sys.executable, "-c", PROBE, str(site)], capture_output=True,
                       text=True, check=True, env={k: os.environ[k] for k in ("PATH", "HOME")})
    root, checkout, refusals = r.stdout.splitlines()
    assert root == str(site / "fundament_cli" / "collections") and checkout == "None"
    assert refusals == "[]"


def test_a_source_checkout_finds_collections():
    assert release.collection_root() == ROOT / "collections"
    assert release.product_checkout() == ROOT


# -- the roles a run may resolve -------------------------------


@pytest.fixture
def release_root(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "release"
    linux = root / "ansible_collections" / "fundament" / "linux"
    (linux / "roles" / "host_kit").mkdir(parents=True)
    (linux / "galaxy.yml").write_text("namespace: fundament\nname: linux\n")
    return root


def test_a_release_role_resolves(release_root):
    assert release.role_refusals(["fundament.linux.host_kit"], release_root) == []


def test_the_real_release_resolves_its_product_roles():
    assert release.role_refusals(["fundament.linux.host_kit"], release.collection_root()) == []


@pytest.mark.parametrize("role, rule", [
    ("/tmp/evilrole", "role '/tmp/evilrole': not a collection role name"),
    ("../evilrole", "role '../evilrole': not a collection role name"),
    ("evilrole", "role 'evilrole': not a collection role name"),
    ("fundament.host_kit", "role 'fundament.host_kit': not a collection role name"),
    ("example.site.kiosk", "role example.site.kiosk: namespace example is not in the "
                           "release's collections"),
    ("fundament.linux.lectern", "role fundament.linux.lectern: no role directory"),
])
def test_a_role_outside_the_release_is_refused_by_name(release_root, role, rule):
    [refusal] = release.role_refusals([role], release_root)
    assert refusal.startswith(rule), refusal


def test_a_role_in_a_collection_without_metadata_is_refused(release_root):
    """The role's own collection is a release collection."""
    loose = release_root / "ansible_collections" / "fundament" / "loose" / "roles" / "x"
    loose.mkdir(parents=True)
    [refusal] = release.role_refusals(["fundament.loose.x"], release_root)
    assert "is no collection of the release (no galaxy.yml or MANIFEST.json)" in refusal


# -- the release pin and the tool install (cli-iface) ------------------------------


def _index_unreachable(env: dict[str, str]) -> str | None:
    """Why the package index uv installs from cannot be reached, or None when it answers: the
    network decides, not uv's wording, which differs between a sandbox's proxy, no route
    and a retry budget spent."""
    index = env.get("UV_DEFAULT_INDEX") or env.get("UV_INDEX_URL") or "https://pypi.org/simple/"
    try:
        with urllib.request.urlopen(index, timeout=10):
            return None
    except urllib.error.HTTPError:
        return None  # it answered
    except OSError as exc:
        return str(exc)


def _assert_locked_versions(python: Path) -> None:
    """Every package in the tool's environment, at a version uv.lock names for it."""
    out = subprocess.run([str(python), "-I", "-c", "import importlib.metadata as m, json; "
                          "print(json.dumps([(d.name, d.version) for d in m.distributions()]))"],
                         capture_output=True, text=True, check=True)
    installed = {canonicalize_name(name): version for name, version in json.loads(out.stdout)}
    assert {"fundament-cli", "ansible-core", "cryptography", "zensical"} <= set(installed)
    # The product's own packages take the product's version, which the lock does not repeat.
    product = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    locked: dict[str, set[str]] = {}
    for package in tomllib.loads((ROOT / "uv.lock").read_text())["package"]:
        locked.setdefault(canonicalize_name(package["name"]), set()).add(
            package.get("version", product))
    assert {n: v for n, v in installed.items() if v not in locked.get(n, set())} == {}


def test_every_install_of_the_tool_is_given_the_locked_versions():
    """`installed_tool_runs_the_locked_versions`, the half that needs no network: `make
    install` and the page's command for a copied dist/ hand uv the constraints file, and that
    file is the export of the tracked uv.lock."""
    uv, make = shutil.which("uv"), shutil.which("make")
    dist = ROOT / "dist"
    if uv is None or make is None or not list(dist.glob("fundament_cli-*.whl")):
        pytest.skip("uv, make and the wheels of `make wheels` in dist/ are needed")
    skip = ["-o", "wheels", "-o", "install/operator", "-o", "install/interpreter"]
    dry = subprocess.run([make, "-n", *skip, "install", "DIST=dist"], capture_output=True,
                         text=True, check=True, cwd=ROOT)
    words = shlex.split(dry.stdout.replace("\\\n", " "))
    assert words[words.index("--constraints") + 1] == "dist/constraints.txt"
    page = (ROOT / "doc" / "operate" / "install-release.md").read_text()
    (command,) = [b for b in page.split("```")[1::2] if "uv tool install" in b]  # fenced
    assert "--constraints dist/constraints.txt" in command
    export = subprocess.run([uv, "export", "--no-header", "--frozen", "--all-packages",
                             "--all-extras", "--no-dev", "--no-emit-workspace"],
                            capture_output=True, text=True, check=True, cwd=ROOT,
                            env={**os.environ, "UV_CACHE_DIR": os.environ.get(
                                "UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))})
    written = (dist / "constraints.txt").read_text().splitlines(keepends=True)
    assert "".join(line for line in written if not line.startswith("#")) == export.stdout


def test_make_install_refuses_in_an_agent_session(tmp_path):
    """`make_install_refuses_in_an_agent_session`: the tool is the account's, and an agent that
    ran the install replaced the one every site's landing runs. A stand-in `uv` shows nothing
    reached it."""
    make = shutil.which("make")
    if make is None:
        pytest.skip("make is needed")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    called = tmp_path / "called"
    (bin_dir / "uv").write_text(f"#!/bin/sh\necho \"$@\" >> {called}\n")
    (bin_dir / "uv").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "CLAUDECODE": "1"}
    r = subprocess.run([make, "-o", "wheels", "install", "DIST=dist"], capture_output=True,
                       text=True, env=env, cwd=ROOT)
    assert r.returncode != 0 and "agent session" in r.stderr
    assert not called.exists()


def test_installed_tool_runs_the_locked_versions(tmp_path):
    """`installed_tool_runs_the_locked_versions`: after `make install` every package of the
    tool has the version uv.lock names, the one the tests run. The public dependencies come
    from the index; where it is denied, the test skips."""
    dist = ROOT / "dist"
    wanted = (ROOT / ".python-version").read_text().strip()
    if (shutil.which("uv") is None or shutil.which("make") is None
            or f"{sys.version_info[0]}.{sys.version_info[1]}" != wanted
            or not list(dist.glob("fundament_cli-*.whl"))):
        pytest.skip(f"uv, make, Python {wanted} and the wheels of `make wheels` are needed")
    env = _controller_path(tmp_path, first=None, repo_python=Path(sys.executable).resolve())
    r = subprocess.run([shutil.which("make"), "-o", "wheels", "install", "DIST=dist"],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    if r.returncode != 0 and (why := _index_unreachable(env)):
        pytest.skip(f"the install needs the index, which this host cannot reach: {why}")
    assert r.returncode == 0, r.stderr
    _assert_locked_versions(tmp_path / "data" / "uv" / "tools" / "fundament-cli" / "bin" / "python")


def test_the_cli_wheel_installs_as_a_tool_from_dist(tmp_path):
    """The install from a copied dist/, no checkout: `fundament` on PATH, at uv.lock's
    versions, naming the commit it was built from, with the intake and iso commands and the
    docs extra's zensical, its collections its own package data, and `fundament check` runs
    from it.
    The public dependencies come from the index; where the network is denied (a sandbox), the
    test says so and skips."""
    uv = shutil.which("uv")
    dist = ROOT / "dist"
    wheels = {p.name.split("-")[0] for p in dist.glob("*.whl")} if dist.is_dir() else set()
    if uv is None or not {"fundament_cli", "fundament_model", "fundament_secrets",
                          "fundament_intake", "fundament_iso"} <= wheels:
        pytest.skip("uv and the wheels of `make wheels` in dist/ are needed")
    env = {**os.environ, "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR",
                                                        str(ROOT / ".cache" / "uv")),
           "UV_TOOL_DIR": str(tmp_path / "tools"), "UV_TOOL_BIN_DIR": str(tmp_path / "bin")}
    dist = Path(shutil.copytree(dist, tmp_path / "dist"))
    (cli_wheel,) = dist.glob("fundament_cli-*.whl")
    (intake_wheel,) = dist.glob("fundament_intake-*.whl")
    (iso_wheel,) = dist.glob("fundament_iso-*.whl")
    # --reinstall as `make install` passes it: a wheel of the same version built earlier sits
    # in uv's cache and shadows the fresh one in dist/ otherwise (versions are not bumped).
    r = subprocess.run([uv, "tool", "install", "--reinstall", "--find-links", str(dist),
                        "--constraints", str(dist / "constraints.txt"),
                        "--with", str(intake_wheel), "--with", str(iso_wheel),
                        f"{cli_wheel}[docs]"],
                       capture_output=True, text=True, env=env, cwd=tmp_path)
    if r.returncode != 0 and (why := _index_unreachable(env)):
        pytest.skip(f"the install needs the index, which this host cannot reach: {why}")
    assert r.returncode == 0, r.stderr
    fundament = tmp_path / "bin" / "fundament"
    v = subprocess.run([str(fundament), "--version"], capture_output=True, text=True, env=env)
    assert re.fullmatch(rf"fundament {re.escape(release.installed())} \(.*built from [0-9a-f]{{40}}"
                        r"\)", v.stdout.strip()), v.stdout
    assert (tmp_path / "tools" / "fundament-cli" / "bin" / "zensical").is_file()
    h = subprocess.run([str(fundament), "--help"], capture_output=True, text=True, env=env)
    assert {"iso", "names", "adopt"} <= set(h.stdout.split("commands: ")[1].strip().split(", "))
    example = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
    c = subprocess.run([str(fundament), "check", "--site", str(example)],
                       capture_output=True, text=True, env=env, cwd=tmp_path)
    assert c.returncode == 1 and "finding(s)" in c.stderr, c.stderr  # the fixture's findings
    python = tmp_path / "tools" / "fundament-cli" / "bin" / "python"
    p = subprocess.run([str(python), "-c", "from fundament_cli.converge import release; "
                        "print(release.product_checkout(), release.collection_root())"],
                       capture_output=True, text=True, check=True, env=env)
    assert p.stdout.startswith("None ") and "fundament_cli/collections" in p.stdout
    _assert_locked_versions(python)


def _controller_path(tmp_path: Path, *, first: Path | None, repo_python: Path | None) -> dict:
    """The environment of a controller account for `make install`: uv, make's own tools, a
    `python3` that is not the repository's first on PATH (Apple's on a Mac, which is 3.9; a
    real interpreter of another version stands in, which is all uv's discovery sees of it) and
    the repository's interpreter later, as Homebrew's `python3.14` is. uv's own Python and
    tool directories and the Makefile's redirect are empty, so nothing managed answers."""
    bins = tmp_path / "path"
    first_dir, later_dir, tools_dir = bins / "first", bins / "later", bins / "tools"
    for d in (first_dir, later_dir, tools_dir):
        d.mkdir(parents=True)
    for tool in ("uv", "env", "cat"):
        (tools_dir / tool).symlink_to(shutil.which(tool))
    if first:
        (first_dir / "python3").symlink_to(first)
    if repo_python:
        (later_dir / f"python{(ROOT / '.python-version').read_text().strip()}").symlink_to(
            repo_python)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("UV_") and k not in ("VIRTUAL_ENV", "CLAUDECODE")}
    return {**env, "PATH": f"{first_dir}:{later_dir}:{tools_dir}",
            "XDG_DATA_HOME": str(tmp_path / "data"),
            # The Makefile's own redirect of managed interpreters into the checkout: empty, as
            # on a controller where `make sync` found the named one on PATH and fetched none.
            "UV_PYTHON_INSTALL_DIR": str(tmp_path / "managed"),
            "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR", str(ROOT / ".cache" / "uv")),
            "UV_TOOL_BIN_DIR": str(tmp_path / "bin")}


def _interpreters() -> tuple[Path, Path] | None:
    """The repository's interpreter (the one this test run is on, which the lock and
    .python-version agree on) and another one the package accepts, as uv finds it on this
    host; None where the host has no such pair."""
    wanted = (ROOT / ".python-version").read_text().strip()
    if f"{sys.version_info[0]}.{sys.version_info[1]}" != wanted:
        return None
    listing = subprocess.run([shutil.which("uv"), "python", "list", "--only-installed",
                              "--output-format", "json"], capture_output=True, text=True)
    if listing.returncode != 0:
        return None
    other = next((Path(i["path"]) for i in json.loads(listing.stdout)
                  if i.get("path") and (i["version_parts"]["major"], i["version_parts"]["minor"])
                  >= (3, 12) and (i["version_parts"]["major"], i["version_parts"]["minor"])
                  != sys.version_info[:2]), None)
    return (Path(sys.executable).resolve(), other) if other else None


def test_the_release_installs_under_the_interpreter_the_repository_names(tmp_path):
    """`the_release_installs_under_the_interpreter_the_repository_names`: the first python3
    on the controller's PATH is not the one .python-version names (on a Mac, Apple's 3.9 came
    first and the install failed), and the tool is built on the named one. Modelled: a real
    interpreter of another version first on PATH as `python3`, the named one later as
    `python<version>`, no managed interpreter. Not modelled: Apple's 3.9 itself, Homebrew's
    layout. The public dependencies come from the index; where it is denied, the test skips."""
    dist = ROOT / "dist"
    pair = _interpreters() if shutil.which("uv") else None
    if pair is None or not list(dist.glob("fundament_cli-*.whl")) or shutil.which("make") is None:
        pytest.skip("uv, make, the wheels of `make wheels` in dist/ and two interpreters "
                    "(the repository's and another) are needed")
    repo_python, other = pair
    env = _controller_path(tmp_path, first=other, repo_python=repo_python)
    # -o wheels: the wheels are built already; the target under test is the install.
    r = subprocess.run([shutil.which("make"), "-o", "wheels", "install"], capture_output=True,
                       text=True, env=env, cwd=ROOT)
    if r.returncode != 0 and (why := _index_unreachable(env)):
        pytest.skip(f"the install needs the index, which this host cannot reach: {why}")
    assert r.returncode == 0, r.stderr
    python = tmp_path / "data" / "uv" / "tools" / "fundament-cli" / "bin" / "python"
    wanted = (ROOT / ".python-version").read_text().strip()
    out = subprocess.run([str(python), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                         capture_output=True, text=True, check=True)
    assert out.stdout.strip() == wanted


def test_install_without_the_repositorys_interpreter_stops_naming_the_fix(tmp_path):
    """No interpreter of the named version on PATH or in uv's directory: `make install` stops
    before it builds anything, says which version and how to get it, and downloads none."""
    if shutil.which("uv") is None or shutil.which("make") is None:
        pytest.skip("uv and make are needed")
    env = _controller_path(tmp_path, first=None, repo_python=None)
    r = subprocess.run([shutil.which("make"), "install"], capture_output=True, text=True,
                       env=env, cwd=ROOT)
    wanted = (ROOT / ".python-version").read_text().strip()
    assert r.returncode == 2
    assert f"no Python {wanted}" in r.stderr and "nothing is downloaded" in r.stderr
    assert f"brew install python@{wanted}" in r.stderr and f"uv python install {wanted}" in r.stderr
    assert not (tmp_path / "data" / "uv" / "python").exists()  # no interpreter was fetched
    assert "uv build" not in r.stdout  # stopped before the build


def _kit(tmp_path: Path, *, wheel: bool = True, lock: bool = True) -> Path:
    root = tmp_path / "collections"
    files = root / release.KIT
    (files / "envs" / "core").mkdir(parents=True)
    (files / "envs" / "core" / "pyproject.toml").write_text("")
    if lock:
        (files / "envs" / "core" / "uv.lock").write_text("")
    if wheel:
        (files / "wheels").mkdir()
        (files / "wheels" / "fundament_host-0.1.0-py3-none-any.whl").write_text("")
    return root


def test_the_source_checkout_carries_the_kit():
    """`make test` builds it first, as `make sync` and `make wheels` do."""
    assert release.kit_refusals(release.collection_root()) == []


def test_a_release_without_the_kit_is_refused_naming_what_is_missing(tmp_path):
    """The run failed on the host in host_kit; the pre-flight names it first."""
    assert release.kit_refusals(_kit(tmp_path / "a")) == []
    [refusal] = release.kit_refusals(_kit(tmp_path / "b", wheel=False))
    assert "wheels/fundament_host-*.whl is missing" in refusal
    assert "the installed fundament-cli wheel is broken" in refusal
    [refusal] = release.kit_refusals(_kit(tmp_path / "c", lock=False))
    assert "envs/core/uv.lock is missing" in refusal


def test_a_source_checkout_without_the_kit_names_make_wheels(tmp_path, monkeypatch):
    root = _kit(tmp_path, wheel=False)
    monkeypatch.setattr(release, "_checkout", lambda: tmp_path)
    [refusal] = release.kit_refusals(root)
    assert "run `make wheels`" in refusal

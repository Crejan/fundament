"""The booking service is several modules that hold each other; these pin the
seams.

Splitting a 2500-line class into collaborators moves names across files, and
Python only notices on the first call that takes the affected path - in
production, at 3am, on the reaper. These read the sources rather than importing
them.
"""

import ast
import builtins
import pathlib
import re

import pytest

PKG = (pathlib.Path(__file__).resolve().parents[2]
       / "python/booking/src/fundament_booking")
SOURCES = sorted(PKG.glob("*.py"))
COLLABORATORS = {"booker": "booker.py", "pool": "clonepool.py",
                 "reaper": "reaper.py", "vpn": "vpn.py",
                 "api": "handlers.py", "storage": "storageops.py"}


def _tree(path):
    return ast.parse(path.read_text(), filename=str(path))


def _members(path):
    """Everything a module's classes define: methods, class constants, and the
    `self.x = ...` an __init__ sets."""
    found = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.add(node.name)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                found.add(node.attr)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            found.add(node.target.id)
        elif isinstance(node, ast.Assign):
            found |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    return found


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_module_resolves_its_own_names(path):
    """A helper left behind in the file the code was extracted from."""
    tree = _tree(path)
    bound = set(dir(builtins)) | {"__name__", "__file__", "__doc__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bound |= {a.asname or a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            bound |= {a.asname or a.name for a in node.names}
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                               ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.comprehension):
            bound |= {t.id for t in ast.walk(node.target)
                      if isinstance(t, ast.Name)}
    used = {n.id for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    assert not sorted(used - bound)


def test_back_references_resolve():
    """Every `self.svc.<x>` a collaborator reaches for exists on the service."""
    have = _members(PKG / "service.py")
    missing = {}
    for path in SOURCES:
        wanted = {
            node.attr for node in ast.walk(_tree(path))
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "svc"
            and isinstance(node.value.value, ast.Name)
            and node.value.value.id == "self"
        }
        if wanted - have:
            missing[path.name] = sorted(wanted - have)
    assert not missing


def test_collaborators_stay_inside_the_shared_boundary():
    """service.SHARED_WITH_COLLABORATORS is the line, not a suggestion.

    A collaborator that starts calling pick/book/prepare has stopped being a
    part of the service and become a second driver of it - which is the
    coupling the split existed to remove. handlers.Api is exempt: answering
    `job update` means pushing to a node, which IS the booking pipeline.
    """
    source = (PKG / "service.py").read_text()
    declared = re.search(r"SHARED_WITH_COLLABORATORS = frozenset\(\{(.*?)\}\)",
                         source, re.S)
    assert declared, "the boundary is no longer declared in service.py"
    allowed = set(re.findall(r'"([^"]+)"', declared.group(1)))

    crossed = {}
    for path in SOURCES:
        if path.name in ("service.py", "handlers.py"):
            continue
        reached = {
            node.attr for node in ast.walk(_tree(path))
            if isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "svc"
        }
        if reached - allowed:
            crossed[path.name] = sorted(reached - allowed)
    assert not crossed


def test_calls_onto_collaborators_resolve():
    """And the other direction: `self.pool.x`, `self.svc.reaper.y`, ..."""
    have = {name: _members(PKG / f) for name, f in COLLABORATORS.items()}
    missing = {}
    for path in SOURCES:
        for node in ast.walk(_tree(path)):
            if not isinstance(node, ast.Attribute):
                continue
            inner = node.value
            if not (isinstance(inner, ast.Attribute) and inner.attr in have):
                continue
            base = inner.value
            addressed = (isinstance(base, ast.Name) and base.id == "self") or (
                isinstance(base, ast.Attribute) and base.attr == "svc")
            if addressed and node.attr not in have[inner.attr]:
                missing.setdefault(path.name, []).append(
                    f"{inner.attr}.{node.attr}")
    assert not missing


def test_every_collaborator_is_constructed():
    """A module split out but never wired up would pass every check above.

    Anywhere in the package: the service builds most of them, and the API
    builds the storage half itself.
    """
    built = set()
    for path in SOURCES:
        built |= {
            node.targets[0].attr
            for node in ast.walk(_tree(path))
            if isinstance(node, ast.Assign) and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Attribute)
            and isinstance(node.value, ast.Call)
        }
    assert set(COLLABORATORS) <= built


def test_the_models_do_no_io():
    """model.py describes the data; store/accounts/settings go and find it."""
    source = (PKG / "model.py").read_text()
    for forbidden in ("import os", "import subprocess", "import pwd",
                      "import yaml", "open("):
        assert forbidden not in source.replace("is_open(", ""), forbidden

"""The package's own shape: no module reaches into another's private names."""

from __future__ import annotations

import ast
from pathlib import Path

import fundament_model
from fundament_model import load_site
from fundament_model.people import entry_hosts

PACKAGE = Path(fundament_model.__file__).parent


def test_no_module_imports_a_private_name_of_another():
    offenders = []
    for path in sorted(PACKAGE.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module and (
                    not node.module.startswith("_")):
                offenders += [f"{path.name}: {a.name}" for a in node.names
                              if a.name.startswith("_")]
    assert offenders == []


def test_an_entry_names_its_hosts_in_one_place(sites_dir):
    site = load_site(sites_dir / "example")
    assert entry_hosts(site, "service type wiki") == ["jump"]
    assert entry_hosts(site, "class laptop") == ["desk1"]

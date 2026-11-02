"""The package root: export table, lazy loading, module boundaries, one version home."""

from __future__ import annotations

import ast
from importlib.metadata import version

import fundament_host

PRIMITIVES = ["names", "_missing", "process", "query", "settings", "log", "syslogger", "files",
              "locks", "metrics"]
DOMAINS = ["zfs", "restic", "backup", "updates", "disks"]


def test_no_primitive_imports_a_domain(package_dir):
    for name in PRIMITIVES:
        tree = ast.parse((package_dir / f"{name}.py").read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.module not in DOMAINS, f"{name} imports {node.module}"
                if node.module is None:
                    for alias in node.names:
                        assert alias.name not in DOMAINS, f"{name} imports {alias.name}"
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("fundament_host."), name


def test_version_has_one_home():
    assert fundament_host.__version__ == version("fundament-host")

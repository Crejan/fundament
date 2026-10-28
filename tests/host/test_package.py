"""The package root: export table, lazy loading, module boundaries, one version home."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from importlib.metadata import version

import fundament_host
from fundament_host import _EXPORTS

PRIMITIVES = ["names", "_missing", "process", "query", "settings", "log", "syslogger", "files",
              "locks", "metrics", "http", "server"]
DOMAINS = ["x509", "zfs", "restic", "backup", "updates", "disks"]


def _defined_names(path) -> set[str]:
    """Names a module defines at top level (not imports), public ones only."""
    names: set[str] = set()
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.FunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return {name for name in names if not name.startswith("_")}


def test_export_table_is_all():
    assert fundament_host.__all__ == list(_EXPORTS)


def test_docstring_table_matches_exports():
    rows = re.findall(r"^\| (.+?) \| (.+?) \|$", fundament_host.__doc__, re.MULTILINE)
    listed: dict[str, str | None] = {}
    for names, module in rows:
        if names == "name":
            continue
        for name in names.split(", "):
            listed[name.strip()] = None if module.startswith("(") else module.strip()
    assert listed == _EXPORTS


def test_every_public_name_of_a_primitive_is_exported(package_dir):
    for module_name in PRIMITIVES:
        exported = {name for name, home in _EXPORTS.items() if home == module_name}
        assert _defined_names(package_dir / f"{module_name}.py") == exported, module_name
        module = __import__(f"fundament_host.{module_name}", fromlist=["_"])
        for name in exported:
            assert getattr(fundament_host, name) is getattr(module, name)


def test_domains_are_namespaces():
    for name in DOMAINS:
        assert _EXPORTS[name] is None
        assert getattr(fundament_host, name).__name__ == f"fundament_host.{name}"


def test_import_loads_no_submodule_and_run_loads_process_only():
    code = (
        "import sys, fundament_host\n"
        "before = {m for m in sys.modules if m.startswith('fundament_host.')}\n"
        "from fundament_host import run, load_settings, syslog_journal\n"
        "after = {m for m in sys.modules if m.startswith('fundament_host.')}\n"
        "print(sorted(before)); print(sorted(after)); print('ssl' in sys.modules, "
        "'http.client' in sys.modules, 'http.server' in sys.modules)\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True).stdout.splitlines()
    assert out[0] == "[]"
    assert out[1] == "['fundament_host._missing', 'fundament_host.names', " \
                     "'fundament_host.process', 'fundament_host.settings', " \
                     "'fundament_host.syslogger']"
    assert out[2] == "False False False"


def test_broken_submodule_breaks_only_its_caller(monkeypatch):
    monkeypatch.setitem(sys.modules, "fundament_host.http", None)
    monkeypatch.delattr(fundament_host, "http_request", raising=False)
    assert fundament_host.run is not None
    try:
        _ = fundament_host.http_request
    except ImportError:
        pass
    else:
        raise AssertionError("a broken module did not fail its caller")


def test_unknown_name_is_attribute_error():
    try:
        _ = fundament_host.nothing
    except AttributeError:
        pass
    else:
        raise AssertionError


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


def test_no_module_imports_the_package_root_eagerly_except_selftest(package_dir):
    for path in package_dir.glob("*.py"):
        if path.name in ("__init__.py", "selftest.py"):
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module is None:
                raise AssertionError(f"{path.name} imports from the package root")


def test_version_has_one_home():
    assert fundament_host.__version__ == version("fundament-host")
    assert fundament_host.__version__ == "0.2.1"

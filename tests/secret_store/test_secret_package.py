"""The package root: export table, lazy loading, one version home, no model import."""

import ast
import re
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import fundament_secrets
from fundament_secrets import _EXPORTS

SRC = Path(fundament_secrets.__file__).parent


def test_version_from_metadata_only():
    assert fundament_secrets.__version__ == version("fundament-secrets")
    for path in SRC.rglob("*.py"):
        assert not re.search(r"__version__\s*=\s*['\"]\d+\.", path.read_text()), path


def test_docstring_table_matches_exports():
    listed = set()
    for names, _module in re.findall(r"^\| (.+?) \| (.+?) \|$", fundament_secrets.__doc__,
                                     re.MULTILINE):
        if names != "name" and not names.startswith("---"):
            listed.update(n.strip() for n in names.split(","))
    assert listed == set(_EXPORTS)


def test_every_export_resolves():
    for name in _EXPORTS:
        assert getattr(fundament_secrets, name) is not None


def test_importing_the_package_loads_no_submodule():
    code = ("import sys, fundament_secrets; "
            "print(sorted(m for m in sys.modules if m.startswith('fundament_secrets.')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True).stdout.strip()
    assert out == "[]"


def test_imports_are_the_stdlib_and_cryptography_and_no_model():
    allowed = set(sys.stdlib_module_names) | {"fundament_secrets", "cryptography"}
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                roots = {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots = {node.module.split(".")[0]}
            else:
                continue
            # PyYAML only behind the optional `import` extra, imported inside the function.
            assert roots <= allowed | {"yaml"}, (path, roots)
            assert "fundament_model" not in roots, path


def test_the_provider_contract_is_abstract():
    """A module-level function once split the class and dropped every abstract method."""
    from fundament_secrets import Provider

    assert Provider.__abstractmethods__ == frozenset(
        {"status", "get", "exists", "put", "list", "delete"})

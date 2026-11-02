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


# Who may parse YAML besides the reader, none of it a site's: the wheel's own catalogue at build
# time, the operator's import file on the secret CLI's command line, a plugin's own documentation.
PARSERS = {"python/model/src/fundament_model/yamlio.py", "python/model/hatch_build.py",
           "python/secret_store/src/fundament_secrets/cli.py",
           "collections/ansible_collections/fundament/core/plugins/plugin_utils/secret_store.py"}
# Who imports the module for what else: dumping, its error class.
IMPORTERS = PARSERS | {"python/cli/src/fundament_cli/converge/targets.py",
                       "python/model/src/fundament_model/aerleon.py",
                       "python/model/src/fundament_model/rolespecs.py",
                       "python/model/src/fundament_model/rolesurface.py",
                       "python/model/src/fundament_model/site_roles.py"}
CALLS = {"load", "load_all", "safe_load", "safe_load_all", "full_load", "full_load_all",
         "unsafe_load", "unsafe_load_all", "compose", "compose_all", "parse", "scan"}


def _yaml_uses(tree: ast.AST) -> tuple[bool, bool]:
    """(imports the module, may parse with it). Any other import form could hide a call, so it
    counts as parsing; so does naming a loader class."""
    imports = parses = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "yaml" or alias.name.startswith("yaml."):
                    imports = True
                    parses |= alias.asname is not None or alias.name != "yaml"
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "yaml":
            imports = parses = True
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
                and node.value.id == "yaml":
            parses |= node.attr in CALLS or node.attr.endswith("Loader")
    return imports, parses


def test_a_site_yaml_file_has_one_reader():
    """yamlio's load_bounded holds the limits; a second parser would have none of them."""
    root = PACKAGE.parents[3]
    imported, parsed = set(), set()
    for top in ("python", "collections"):
        for path in (root / top).rglob("*.py"):
            imports, parses = _yaml_uses(ast.parse(path.read_text()))
            rel = path.relative_to(root).as_posix()
            imported |= {rel} if imports else set()
            parsed |= {rel} if parses else set()
    assert parsed <= PARSERS
    assert imported <= IMPORTERS
    assert "python/model/src/fundament_model/yamlio.py" in parsed  # the walk reaches it

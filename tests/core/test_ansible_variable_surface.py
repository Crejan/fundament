"""Decision 48, ruling 4, proved for the pinned ansible-core (the guiding review's
`varscan.py`): every variable a connection, become or shell plugin, a doc fragment or the
base config reads is `ansible_*`, starts with `_` (`_ansible_*` and base.yml's
`_z_test_entry`) or is `inventory_hostname`, and the inventory plugin refuses each of them
with a value the projection never writes. An upgrade that adds an unprefixed name fails
here.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
from pathlib import Path

import pytest
import yaml

ALLOWED_OTHER = {"inventory_hostname"}


@pytest.fixture(scope="module", autouse=True)
def collections():
    from collection_loader import init_collections

    init_collections()


def _vars(options, where: str, found: set) -> None:
    for name, option in (options or {}).items():
        for entry in (option or {}).get("vars") or []:
            found.add((where, name, entry["name"]))


def variable_names() -> set[tuple[str, str, str]]:
    import ansible
    from ansible.parsing.plugin_docs import read_docstring

    root = Path(ansible.__file__).parent
    found: set[tuple[str, str, str]] = set()
    plugins = 0
    for kind in ("connection", "become", "shell"):
        for path in sorted((root / "plugins" / kind).glob("*.py")):
            if path.name == "__init__.py":
                continue
            doc = read_docstring(str(path))["doc"]
            assert doc is not None, path  # every shipped plugin documents its options
            plugins += 1
            _vars(doc.get("options"), f"{kind}/{path.name}", found)
    fragments = 0
    import ansible.plugins.doc_fragments as package

    for info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"{package.__name__}.{info.name}")
        for owner in vars(module).values():
            if not isinstance(owner, type):
                continue
            for attr, text in vars(owner).items():
                if isinstance(text, str) and attr.isupper():
                    data = yaml.safe_load(text)
                    if isinstance(data, dict):
                        fragments += 1
                        _vars(data.get("options"), f"fragment/{info.name}.{attr}", found)
    base = yaml.safe_load((root / "config" / "base.yml").read_text())
    for name, option in base.items():
        for entry in (option or {}).get("vars") or []:
            found.add(("config/base.yml", name, entry["name"]))
    assert plugins >= 10 and fragments >= 5, (plugins, fragments)  # the scan read something
    return found


def test_every_variable_ansible_core_reads_is_prefixed_or_magic():
    found = variable_names()
    other = sorted(row for row in found
                   if not row[2].startswith(("ansible_", "_"))
                   and row[2] not in ALLOWED_OTHER)
    assert other == []
    assert any(row[2].startswith("_ansible_") for row in found)  # the debug keys are read


def test_the_plugin_refuses_every_one_of_them_as_site_data():
    from ansible.errors import AnsibleParserError
    from ansible_collections.fundament.core.plugins.inventory.site import host_variables

    from fundament_model.inventory import Inventory

    names = sorted({row[2] for row in variable_names()})
    for name in names:
        # A value no writer of the projection produces: not a login, address or flag.
        inv = Inventory(hosts={"h1": {name: "-o x"}}, groups={}, all_vars={}, unreachable={})
        with pytest.raises(AnsibleParserError):
            list(host_variables(inv))


def test_the_scan_runs_on_the_pinned_core():
    import ansible.release

    assert ansible.release.__version__.startswith("2.21"), ansible.release.__version__
    assert os.path.isfile(Path(ansible.release.__file__).parent / "config" / "base.yml")

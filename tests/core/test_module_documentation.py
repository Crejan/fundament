"""The documentation blocks of the product's modules and plugins are YAML Ansible reads: an
action plugin takes its argument spec from them, so one that does not parse fails every task."""

from __future__ import annotations

from pathlib import Path

import yaml
from ansible.parsing.plugin_docs import read_docstring_from_python_file
from ansible.parsing.yaml.loader import AnsibleLoader

PRODUCT = Path(__file__).resolve().parents[2] / "collections" / "ansible_collections" / "fundament"


def test_every_module_documentation_block_parses_as_ansible_parses_it():
    read, broken = set(), []
    for path in sorted(PRODUCT.rglob("*.py")):
        try:
            blocks = read_docstring_from_python_file(str(path), ignore_errors=False)
            # Ansible keeps EXAMPLES as text; it is YAML all the same, and copied as such.
            list(yaml.load_all(blocks["plainexamples"] or "", Loader=AnsibleLoader))
        except Exception as exc:
            broken.append(f"{path.relative_to(PRODUCT)}: {exc.__cause__ or exc}")
            continue
        if blocks["doc"]:
            read.add(path.stem)
    assert not broken, "\n".join(broken)
    assert "site_ca_sign" in read

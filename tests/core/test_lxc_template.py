"""lxc_container's template by name: a source without an archive suffix is a prefix, resolved
to the newest name the node's index offers by version order, and a source the index cannot
serve fails naming the source and the names that share its first word. Rendered from the
role's own task file; the node's answers are stand-ins."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TASKS = (ROOT / "collections/ansible_collections/fundament/virt/roles/lxc_container"
         / "tasks/template.yml")
# `pveam available --section system`: section, name, architecture; lexically 13.9 sorts after
# 13.10, and the arm64 name sorts after the amd64 one.
INDEX = ["system          alpine-3.22-default_20250617_amd64.tar.xz                    amd64",
         "system          debian-12-standard_12.12-1_amd64.tar.zst                     amd64",
         "system          debian-13-standard_13.10-1_amd64.tar.zst                     amd64",
         "system          debian-13-standard_13.10-1_arm64.tar.zst                     arm64",
         "system          debian-13-standard_13.9-1_amd64.tar.zst                      amd64",
         "system          ubuntu-24.04-standard_24.04-2_amd64.tar.zst                  amd64"]


@pytest.fixture(scope="module")
def task():
    from ansible.parsing.dataloader import DataLoader
    from collection_loader import init_collections

    init_collections()
    tasks = DataLoader().load_from_file(str(TASKS), trusted_as_template=True)

    def find(prefix: str) -> dict:
        matches = [t for t in tasks if str(t.get("name", "")).startswith(prefix)]
        assert len(matches) == 1, prefix
        return matches[0]

    return find


def _render(task: dict, value, **variables):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    for name, expression in (task.get("vars") or {}).items():
        variables[name] = Templar(loader=DataLoader(), variables=variables).template(expression)
    return Templar(loader=DataLoader(), variables=variables).template(value)


def _guest(source: str) -> dict:
    return {"name": "ct1", "image": {"name": "img", "source": source, "sha256": None}}


@pytest.mark.parametrize(("source", "held", "resolved"), [
    ("debian-13-standard", "", "debian-13-standard_13.10-1_amd64.tar.zst"),
    ("debian-13", "", "debian-13-standard_13.10-1_amd64.tar.zst"),
    ("debian-13-standard_13.1-2_amd64.tar.zst", "", "debian-13-standard_13.1-2_amd64.tar.zst"),
    ("debian-14", "", ""),
    ("debian-13-standard", "debian-13-standard_13.1-2_amd64.tar.zst",
     "debian-13-standard_13.1-2_amd64.tar.zst"),
])
def test_a_prefix_takes_the_newest_name_and_a_cached_one_stays(task, source, held, resolved):
    resolve = task("Resolve the template of")
    assert _render(resolve, resolve["ansible.builtin.set_fact"]["_ct_template"],
                   _ct=_guest(source), _ct_held=held, ansible_facts={"architecture": "x86_64"},
                   _ct_index={"stdout_lines": INDEX}) == resolved


def test_a_cached_prefix_is_its_newest_file_and_a_partial_download_is_none(task):
    held = task("Name the template of")["ansible.builtin.set_fact"]["_ct_held"]
    cached = {"files": [{"path": f"/var/lib/vz/template/cache/{n}"} for n in (
        "debian-13-standard_13.9-1_amd64.tar.zst", "debian-13-standard_13.10-1_amd64.tar.zst")]}
    assert _render({}, held, _ct=_guest("debian-13"), _ct_cached=cached) \
        == "debian-13-standard_13.10-1_amd64.tar.zst"
    assert _render({}, held, _ct=_guest("debian-13"), _ct_cached={"files": []}) == ""
    assert "*.tmp*" in task("Check the cache for")["ansible.builtin.find"]["excludes"]


@pytest.mark.parametrize(("source", "template", "download", "reason"), [
    ("debian-13-standard_13.1-2_amd64.tar.zst", "debian-13-standard_13.1-2_amd64.tar.zst",
     {"rc": 255, "stderr_lines": ["400 Parameter verification failed.",
                                  "template: no such template"]},
     "pveam download debian-13-standard_13.1-2_amd64.tar.zst: 400 Parameter verification "
     "failed. template: no such template"),
    ("debian-13-minimal", "", {"skipped": True}, "no name in the index starts with it"),
])
def test_a_source_the_index_cannot_serve_names_the_names_it_offers(task, source, template,
                                                                   download, reason):
    refuse = task("Refuse the image source of")
    variables = {"_ct": _guest(source), "_ct_held": "", "_ct_template": template,
                 "_ct_download": download, "_ct_index": {"stdout_lines": INDEX},
                 "ansible_facts": {"architecture": "x86_64"}}
    message = _render(refuse, refuse["ansible.builtin.fail"]["msg"], **dict(variables))
    assert message == (
        f"ct1: the image source {source} names no template this node can fetch ({reason}). "
        "pveam available --section system offers, starting debian-13: "
        "debian-13-standard_13.9-1_amd64.tar.zst, debian-13-standard_13.10-1_amd64.tar.zst. "
        "Set the source to one of these names, or to a prefix without the archive suffix, "
        "which takes the newest name starting with it.")
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    templar = Templar(loader=DataLoader(), variables={**variables, "ansible_check_mode": False})
    assert all(templar.evaluate_conditional(c) for c in refuse["when"])

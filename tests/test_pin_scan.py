"""Every fetched artifact is pinned by a digest: the scan names each that is not, holds nothing."""

from __future__ import annotations

import importlib.util
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "pin_scan.py"
ROLES = "collections/ansible_collections/fundament/example/roles"

TASKS = """\
- name: Fetch the pinned archive
  ansible.builtin.get_url:
    url: https://example.org/pinned.tar.gz
    dest: /opt/pinned.tar.gz
    checksum: "sha256:{{ example_sha256 }}"

- name: Fetch the unpinned archive
  ansible.builtin.get_url:
    url: https://example.org/unpinned.tar.gz
    dest: /opt/unpinned.tar.gz

- name: Fetch an archive pinned only where the site states a digest
  ansible.builtin.get_url:
    url: "{{ example_site_url }}"
    dest: /opt/site.tar.gz
    checksum: "{{ ('sha256:' ~ example_site_sha256) if example_site_sha256 else omit }}"
"""


def test_every_fetched_artifact_is_pinned_by_digest_scan_names_each_that_is_not_and_exits_zero(
        tmp_path, capsys):
    tasks = tmp_path / ROLES / "fetcher" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / "main.yml").write_text(TASKS)
    spec = importlib.util.spec_from_file_location("pin_scan", TOOL)
    scan = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scan)

    assert scan.main(["--root", str(tmp_path)]) == 0

    lines = capsys.readouterr().out.splitlines()
    hits = [line for line in lines if "main.yml" in line]
    assert len(hits) == 2
    assert "main.yml:7:" in hits[0] and "unpinned.tar.gz" in hits[0]
    assert "main.yml:12:" in hits[1] and "example_site_url" in hits[1]
    assert not any("example.org/pinned" in line for line in hits)
    assert lines[-1].startswith("pins: 2 fetch(es)")

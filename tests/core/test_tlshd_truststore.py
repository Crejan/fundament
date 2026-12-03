"""tlshd takes the system trust store when the file of x509.truststore is missing, so its unit
asserts every such file its configuration names."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/storage/roles/nfs_tls")


def test_tlshd_does_not_start_without_its_truststore():
    conf = (ROLE / "templates/tlshd.conf.j2").read_text()
    named = set(re.findall(r"^x509\.truststore\s*=\s*(\S+)$", conf, re.M))
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    drop_ins = [c["src"] for t in tasks if (c := t.get("ansible.builtin.copy"))
                and c.get("dest", "").startswith("/etc/systemd/system/tlshd.service.d/")]
    unit = "".join((ROLE / "files" / src).read_text() for src in drop_ins)
    asserted = set(re.findall(r"^AssertPathExists=(\S+)$", unit, re.M))
    assert named and named <= asserted

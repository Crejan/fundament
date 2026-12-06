"""tlshd takes the system trust store when the file of x509.truststore is missing and skips a
missing file of x509.crl without a word, so its unit asserts every such file its configuration
names and sees no system store."""

from __future__ import annotations

import configparser
import re
from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/storage/roles/nfs_tls")


def _drop_ins() -> str:
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    drop_ins = [c["src"] for t in tasks if (c := t.get("ansible.builtin.copy"))
                and c.get("dest", "").startswith("/etc/systemd/system/tlshd.service.d/")]
    return "".join((ROLE / "files" / src).read_text() for src in drop_ins)


def test_tlshd_does_not_start_without_its_truststore_or_its_crl():
    conf = (ROLE / "templates/tlshd.conf.j2").read_text()
    named = set(re.findall(r"^x509\.(?:truststore|crl)\s*=\s*(\S+)$", conf, re.M))
    unit = _drop_ins()
    asserted = set(re.findall(r"^AssertPathExists=(\S+)$", unit, re.M))
    assert len(named) == 2 and named <= asserted


def test_tlshd_sees_no_system_trust_store():
    drop_in = configparser.ConfigParser(strict=False, interpolation=None)
    drop_in.read_string(_drop_ins())
    assert "/etc/ssl/certs" in drop_in.get("Service", "InaccessiblePaths", fallback="").split()

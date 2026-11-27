"""vulnerabilities.yml: an acknowledgement says why and until when, and names what it covers."""

from __future__ import annotations

from datetime import date

import pytest

from fundament_model import ModelError
from fundament_model.vulns import expired_lines

ENTRY = """
- id: CVE-2026-1000
  targets: [keycloak, store]
  reason: |
    Reached only from the admin segment;
    the fix lands with the next release.
  since: 2026-11-01
  until: 2026-12-01
"""


def test_vuln_acknowledgement_needs_reason_and_expiry(copy):
    copy.append("vulnerabilities.yml", """
- id: CVE-2026-1001
  targets: [keycloak]
  since: 2026-11-01
  until: 2026-12-01
- id: GHSA-aaaa-bbbb-cccc
  reason: Accepted.
  since: 2026-11-01
""")
    with pytest.raises(ModelError) as refused:
        copy.load()
    assert "vulnerabilities.yml entry 1 (CVE-2026-1001): no reason" in refused.value.problems[0]
    assert "vulnerabilities.yml entry 2 (GHSA-aaaa-bbbb-cccc): no until" in \
        refused.value.problems[1]

    (copy.root / "vulnerabilities.yml").write_text(ENTRY.replace("store]", "nosuchhost]"))
    with pytest.raises(ModelError, match="target nosuchhost is neither a host of the site nor "
                                         "an artifact the product pins"):
        copy.load()

    (copy.root / "vulnerabilities.yml").write_text(ENTRY)
    site = copy.load()
    assert expired_lines(site, date(2026, 12, 1)) == []
    assert expired_lines(site, date(2026, 12, 2)) == [
        "vulnerabilities.yml: CVE-2026-1000 for keycloak, store expired on 2026-12-01"]

"""A site host is never the controller. A host named like Ansible's
implicit localhost, a segment on a loopback or otherwise unroutable prefix and a projected
connection address that is loopback are refused at load. The guiding review's H2
reproductions (`r-localhost`, `r-localhost-lo`) are the first two tests.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from fundament_model import ModelError, load_site

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
HOST = ('kind: machine\nos: debian-12\nclasses: [managed]\ninterfaces:\n'
        '  - {name: eth0, type: ethernet, mac: "02:00:00:00:0a:09"}\n')


def _copy(tmp_path: Path) -> Path:
    site = tmp_path / "example"
    shutil.copytree(SITES / "example", site)
    return site


def test_h2_a_managed_host_named_localhost_is_refused(tmp_path):
    site = _copy(tmp_path)
    (site / "hosts" / "localhost.yml").write_text(HOST)
    with open(site / "attachments" / "admin.yml", "a") as f:
        f.write("21: {owner: localhost, interface: eth0, static: true}\n")
    with pytest.raises(ModelError) as caught:
        load_site(site)
    assert "host localhost: localhost is a name Ansible reads as the controller itself; " \
           "rename the host" in caught.value.problems


@pytest.mark.parametrize("prefix", ["0.0.0.0/24", "169.254.10.0/24", "224.0.1.0/24",
                                    "240.0.0.0/24", "96.0.0.0/3"])
def test_every_unroutable_v4_range_is_refused_also_by_overlap(tmp_path, prefix):
    site = _copy(tmp_path)
    segments = (site / "segments.yml").read_text()
    (site / "segments.yml").write_text(segments.replace("prefix: 192.0.2.0/26",
                                                        f"prefix: {prefix}", 1))
    with pytest.raises(ModelError) as caught:
        load_site(site)
    assert any(f"{prefix} overlaps" in p and "no site host may be addressed in" in p
               for p in caught.value.problems), caught.value.problems


def test_the_fixture_sites_load():
    for name in ("example", "example-two"):
        load_site(SITES / name)

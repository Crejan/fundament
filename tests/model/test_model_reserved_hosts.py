"""Decision 48, ruling 2: a site host is never the controller. A host named like Ansible's
implicit localhost, a segment on a loopback or otherwise unroutable prefix and a projected
connection address that is loopback are refused at load. The guiding review's H2
reproductions (`r-localhost`, `r-localhost-lo`) are the first two tests.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from fundament_model import ModelError, load_site
from fundament_model.inventory import RESERVED_HOSTS, address_refusal
from fundament_model.load_net import NOT_ROUTABLE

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


def test_h2_a_loopback_segment_is_refused(tmp_path):
    site = _copy(tmp_path)
    segments = (site / "segments.yml").read_text()
    assert "prefix: 192.0.2.0/26" in segments
    (site / "segments.yml").write_text(segments.replace("prefix: 192.0.2.0/26",
                                                        "prefix: 127.0.0.0/26", 1))
    with pytest.raises(ModelError) as caught:
        load_site(site)
    assert any("127.0.0.0/26 overlaps 127.0.0.0/8, which no site host may be addressed in"
               in p for p in caught.value.problems), caught.value.problems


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


def test_the_refused_ranges_cover_both_families():
    assert {str(n) for n in NOT_ROUTABLE} == {
        "127.0.0.0/8", "0.0.0.0/8", "169.254.0.0/16", "224.0.0.0/4", "240.0.0.0/4",
        "::1/128", "::/128", "fe80::/10", "ff00::/8"}


@pytest.mark.parametrize("prefix6", ["fe80::/64", "ff02::/64"])
def test_an_unroutable_v6_prefix_is_refused(tmp_path, prefix6):
    site = _copy(tmp_path)
    segments = (site / "segments.yml").read_text()
    if "prefix6:" not in segments:
        pytest.skip("the fixture has no prefix6 to replace")
    head, _, rest = segments.partition("prefix6: ")
    value, _, tail = rest.partition("\n")
    (site / "segments.yml").write_text(f"{head}prefix6: {prefix6}\n{tail}")
    with pytest.raises(ModelError) as caught:
        load_site(site)
    assert any(f"{prefix6} overlaps" in p for p in caught.value.problems), caught.value.problems


def test_the_reserved_names():
    assert RESERVED_HOSTS == {
        "localhost", "localhost.localdomain", "localhost4", "localhost4.localdomain4",
        "localhost6", "localhost6.localdomain6", "ip6-localhost", "ip6-loopback",
        "127.0.0.1", "::1"}


@pytest.mark.parametrize(("value", "refused"), [
    ("192.0.2.10", False), ("2001:db8::10", False), ("127.0.0.1", True), ("127.8.0.1", True),
    ("::1", True), ("0.0.0.0", True), ("::", True), ("169.254.1.1", True), ("fe80::1", True),
    ("fe80::1%en0", True), ("224.0.0.1", True), ("localhost", True), (None, True)])
def test_the_projected_address_backstop(value, refused):
    assert (address_refusal(value) is not None) is refused


def test_the_fixture_sites_load():
    for name in ("example", "example-two"):
        load_site(SITES / name)

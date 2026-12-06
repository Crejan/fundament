"""In chrony's default mode an unauthenticated source counts only while an authenticated one can be
selected and agrees, and a distribution may ship NTS pools: where the model gives a host a time
source, what base writes lets it be selected with no authenticated source reachable."""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "collections/ansible_collections/fundament/linux/roles/base/templates" / (
    "chrony.conf.j2")


def _rendered(servers: list[str], upstream: list[str]) -> list[str]:
    environment = jinja2.Environment(trim_blocks=True, undefined=jinja2.StrictUndefined)
    return environment.from_string(TEMPLATE.read_text()).render(
        base_time_servers=servers, base_time_upstream=upstream, base_time_allow=[],
        base_chrony_makestep="3 -1").splitlines()


@pytest.mark.parametrize(("servers", "upstream"), [
    (["time.example.org"], []), ([], ["192.0.2.1"])], ids=["client", "provider"])
def test_a_model_time_source_counts_without_nts(servers, upstream):
    lines = _rendered(servers, upstream)
    assert "authselectmode ignore" in lines
    assert any(line.startswith(f"server {(servers + upstream)[0]} ") for line in lines)

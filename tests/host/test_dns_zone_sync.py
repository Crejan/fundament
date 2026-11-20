"""dns-zone: the sync job's keep-last-good rule, the zone it writes from an adapter's answer,
the cloud adapter's records."""

from __future__ import annotations

import json

import pytest

from fundament_host.dns_zone import sync, verda
from fundament_host.process import Result


@pytest.fixture
def zone(tmp_path, monkeypatch):
    """One zone's settings and a fake of every child: the adapter answers what `answer` holds,
    nsd-checkzone and nsd-control say yes."""
    (tmp_path / "zones").mkdir()
    cfg = {"zone": "nodes.example.org", "ttl": 60, "nameserver": "ns1.example.org",
           "driver": "static", "zone_file": str(tmp_path / "zones" / "nodes.zone"),
           "state_file": str(tmp_path / "state.json"), "nsd_conf": "/etc/nsd/nsd.conf",
           "source": {"records": []}}
    (tmp_path / "names.json").write_text(json.dumps(cfg))
    answer = {"rc": 0, "out": "[]"}
    calls = []

    def run(argv, **_):
        calls.append(argv)
        if argv[0].endswith("fundament-dns-source-static"):
            return Result(answer["rc"], answer["out"], "down" if answer["rc"] else "", False,
                          True)
        return Result(0, "ok\n" if argv[0] == "nsd-control" else "", "", False, True)

    monkeypatch.setattr(sync, "run", run)
    monkeypatch.setattr(sync, "time", type("T", (), {"time": staticmethod(lambda: 1000)}))
    return tmp_path, cfg, answer, calls


def test_the_zone_is_written_from_the_answer_checked_and_reloaded(zone):
    root, cfg, answer, calls = zone
    answer["out"] = json.dumps([
        {"name": "web", "type": "A", "value": "192.0.2.10"},
        {"name": "Web", "type": "A", "value": "192.0.2.10"},
        {"name": "alias", "type": "CNAME", "value": "web.nodes.example.org"},
        {"name": "bad name", "type": "A", "value": "192.0.2.11"},
        {"name": "v6", "type": "A", "value": "2001:db8::1"}])
    assert sync.sync("names", str(root)) == 2
    text = (root / "zones" / "nodes.zone").read_text()
    assert "@ IN SOA ns1.example.org. hostmaster.nodes.example.org. (1000 " in text
    assert "web IN A 192.0.2.10\n" in text and "alias IN CNAME web.nodes.example.org.\n" in text
    assert "v6" not in text and "bad" not in text
    assert [c[0] for c in calls[1:]] == ["nsd-checkzone", "nsd-control"]
    assert calls[2][-2:] == ["reload", "nodes.example.org"]
    calls.clear()
    assert sync.sync("names", str(root)) == 2  # unchanged: no write, no reload
    assert len(calls) == 1


def test_a_failed_or_emptied_source_keeps_the_last_good_zone(zone):
    root, cfg, answer, calls = zone
    answer["out"] = json.dumps([{"name": "web", "type": "A", "value": "192.0.2.10"}])
    sync.sync("names", str(root))
    good = (root / "zones" / "nodes.zone").read_text()
    answer["rc"] = 1
    with pytest.raises(sync.Refused, match="exit 1: down"):
        sync.sync("names", str(root))
    answer.update(rc=0, out="[]")
    with pytest.raises(sync.Refused, match="no records after 1"):
        sync.sync("names", str(root))
    answer["out"] = '{"web": "192.0.2.10"}'
    with pytest.raises(sync.Refused, match="not a list"):
        sync.sync("names", str(root))
    assert (root / "zones" / "nodes.zone").read_text() == good


def test_the_cloud_adapter_names_running_instances_and_splits_a_shared_name():
    found = [{"id": "aaaaaaaa-1", "hostname": "Node_1", "ip": "192.0.2.21"},
             {"id": "bbbbbbbb-2", "hostname": "twin", "ip": "192.0.2.22"},
             {"id": "cccccccc-3", "hostname": "twin", "ip": "192.0.2.23"},
             {"id": "dddddddd-4", "hostname": "booting", "ip": None}]
    assert verda.records(found) == [
        {"name": "node-1", "type": "A", "value": "192.0.2.21"},
        {"name": "twin-bbbbbbbb", "type": "A", "value": "192.0.2.22"},
        {"name": "twin-cccccccc", "type": "A", "value": "192.0.2.23"}]

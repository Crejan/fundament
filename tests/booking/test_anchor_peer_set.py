"""The booking service's peer push and the anchor's forced command speak one format: the set the
vpn module builds at enrolment is what the anchor's parser accepts, and a malformed set is refused
before anything reaches root."""

from __future__ import annotations

import ipaddress
import json
import subprocess

import pytest
from booking_fakes import FakeHost, FakeVerda, inline_threads
from test_booking_lifecycle import REQUEST, UID

from fundament_booking import accounts, clonepool
from fundament_booking import service as service_mod
from fundament_booking.model import BookingConfig, JobState, UserRecord
from fundament_booking.service import BookingService
from fundament_host import anchor

POOL = ipaddress.IPv4Network("198.51.100.64/27")
MANAGEMENT = "198.51.100.66"
ANCHOR = frozenset({"198.51.100.65", MANAGEMENT})
KEY = "B" * 43 + "="


class Anchor(FakeHost):
    """Nodes with keys of their own; the push goes to the anchor's own parser."""

    def __init__(self) -> None:
        super().__init__()
        self.keys = iter(f"{c * 43}=" for c in "CDEFGH")
        self.taken: list[list[dict]] = []

    def node(self, ip, argv, timeout, stdin=None):
        if "wg genkey" in (stdin or ""):
            self.commands.append((ip, list(argv), stdin))
            return self._done(0, next(self.keys) + "\n")
        return super().node(ip, argv, timeout, stdin)

    def license(self, stdin):
        try:
            self.taken.append(anchor.parse(stdin, POOL, ANCHOR))
        except anchor.Refused as exc:
            return subprocess.CompletedProcess([], 1, "", f"refused: {exc}")
        return subprocess.CompletedProcess([], 0, "applied\n", "")


def test_a_booking_never_gets_an_address_the_tunnel_segment_already_gave_away(tmp_path, monkeypatch):
    monkeypatch.setattr(clonepool, "CLONE_POLL_SECONDS", 0)
    accounts.USERS.clear()
    accounts.USERS["alice"] = UserRecord(uid=UID, gid=9000, gecos="Alice Example",
                                          pubkeys=["ssh-ed25519 AAAA alice"])
    verda = FakeVerda()
    for region in ("FIN-01", "FIN-02"):  # one clone per source: two bookings, two sources
        verda.add_volume("cuda13", region=region, is_os_volume=True)
    config = BookingConfig(
        state_file=str(tmp_path / "state.yaml"), poll_interval=60, warm_cache=False,
        max_concurrent_instances=20, node_group="nodes", node_group_gid=9000,
        template=[{"prefix": "1V100", "region": r, "name": "cuda13"} for r in ("FIN-01", "FIN-02")],
        license_wg_endpoint="nodes-gw.example.org:51820", license_wg_pubkey=KEY,
        license_wg_ip="198.51.100.65", license_mgmt_host="198.51.100.65",
        license_mgmt_user="anchor-sync", node_wg_pool=str(POOL),
        node_wg_reserved=sorted(ANCHOR))
    svc = BookingService(config, verda)
    svc.sh = host = Anchor()
    svc.tick()
    for name in ("one", "two"):
        assert svc.handle(UID, {"op": "put", "toml": REQUEST, "name": name})["ok"]
    with inline_threads(service_mod):
        for _ in range(8):
            svc.tick()
    assert all(j.state == JobState.READY for j in svc.state.jobs), [
        j.message for j in svc.state.jobs]
    assert host.taken and host.taken[-1] == sorted(
        ({"pubkey": j.wg_pubkey, "ip": j.wg_ip} for j in svc.state.jobs),
        key=lambda p: (p["pubkey"], p["ip"]))
    assert len(host.taken[-1]) == 2
    assert not ANCHOR & {j.wg_ip for j in svc.state.jobs}


@pytest.mark.parametrize("raw", [
    "",
    "{}",
    json.dumps([{"pubkey": "short=", "ip": "198.51.100.70"}]),
    json.dumps([{"pubkey": KEY, "ip": "203.0.113.5"}]),
    json.dumps([{"pubkey": KEY, "ip": "198.51.100.65"}]),
    json.dumps([{"pubkey": KEY, "ip": "198.51.100.70", "cmd": "x"}]),
    json.dumps([{"pubkey": KEY, "ip": "198.51.100.70"}, {"pubkey": KEY, "ip": "198.51.100.71"}]),
], ids=["empty", "no-list", "bad-key", "outside-pool", "the-anchor", "extra-field", "twice"])
def test_a_malformed_set_is_refused_whole(raw):
    with pytest.raises(anchor.Refused):
        anchor.parse(raw, POOL, ANCHOR)

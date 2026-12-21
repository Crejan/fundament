"""`cloud.sync_public_dns` through `fundament play` and the real ansible-playbook, against stubs of
the providers' DNS APIs: a site whose public records are all dynamic, and a check run over a
zone with work."""

# ruff: noqa: F811 (a test's parameter `run` is the fixture imported below)
from __future__ import annotations

import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_play_added_groups import run  # noqa: F401 (a fixture)

ROOT = Path(__file__).resolve().parents[2]
TOKEN = ("site/provider/dns-host/token", "text", b"prefix.secret")

# One zone holding one record, `legacy` A, as each provider's API answers it.
ANSWERS = {
    "/zones": [{"id": "z", "name": "dyn.example.org"}],
    "/zones/z": {"records": [{"id": "r", "name": "legacy.dyn.example.org",
                              "type": "A", "content": "192.0.2.9"}]},
    "/v1/zones/dyn.example.org": {"zone": {"id": 1, "name": "dyn.example.org"}},
    "/v1/zones/1/rrsets": {"rrsets": [{"id": "legacy/A", "name": "legacy", "type": "A",
                                       "ttl": 3600,
                                       "records": [{"value": "192.0.2.9", "comment": ""}]}],
                           "meta": {"pagination": {"last_page": 1}}},
}


@pytest.fixture
def api():
    """The providers' APIs over `ANSWERS`; `asked` is every request received."""
    asked: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def _serve(self):
            asked.append((self.command, self.path))
            out = json.dumps(ANSWERS.get(self.path.partition("?")[0], {})).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = do_PUT = do_DELETE = _serve

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                     daemon=True).start()
    server.asked = asked
    yield server
    server.shutdown()
    server.server_close()


def zone(deletes: bool, driver: str = "ionos", static: str = "", url: str = ""):
    """The zone holds the estate's endpoint, whose value the provider gives, and the `static`
    rows; the site withdraws one name, which `deletes` lets the play act on. Both drivers use
    community.dns, as the release carries it; Hetzner's modules take no API base, so the copy
    of them is pointed at `url`."""
    def edit(site: Path, root: Path) -> None:
        for name, old, new in (
                ("site.yml", "driver: rfc2136",
                 f"zone: dyn.example.org, driver: {driver}, deletes: {str(deletes).lower()}"),
                ("cloud.yml", "endpoint: nodes-gw", "endpoint: nodes-gw.dyn")):
            text = (site / name).read_text()
            assert old in text, (name, old)
            (site / name).write_text(text.replace(old, new))
        (site / "dns-records.yml").write_text(f"{static}remove:\n  - {{name: legacy, type: A}}\n")
        vendored = Path("ansible_collections", "community", "dns")
        shutil.copytree(ROOT / "collections" / vendored, root / vendored, dirs_exist_ok=True)
        if driver == "hetzner":
            client = root / vendored / "plugins" / "module_utils" / "hetzner" / "api.py"
            text, real = client.read_text(), "'https://api.hetzner.cloud/'"
            assert real in text
            client.write_text(text.replace(real, repr(f"{url}/")))

    return edit


def sync(go, api, deletes: bool, *flags: str, driver: str = "ionos", static: str = ""):
    url = f"http://127.0.0.1:{api.server_address[1]}"
    code, out, _ = go("example", "cloud.sync_public_dns", "-e", f"ionos_dns_zone_api_base={url}",
                      *flags, edit=zone(deletes, driver, static, url), held=(TOKEN,))
    return code, out


def writes(api):
    return [asked for asked in api.asked if asked[0] != "GET"]


@pytest.mark.parametrize("flags", [["--check"], []], ids=["check", "real"])
def test_a_zone_with_nothing_static_ends_zero_and_asks_the_provider_nothing(run, api, flags):
    code, out = sync(run, api, False, *flags)
    assert code == 0 and "dyn.example.org: no static record to write" in out, out
    assert api.asked == []


def test_a_withdrawal_is_made_where_the_zone_has_no_static_record(run, api):
    code, out = sync(run, api, True)
    assert code == 0, out
    assert writes(api) == [("DELETE", "/zones/z/records/r")]


@pytest.mark.parametrize("driver, says", [
    ("ionos", "would add 1, would update 0, 0 already correct, would delete 1."),
    ("hetzner", "would set 1 record sets, 0 already correct, would delete 1."),
], ids=["ionos", "hetzner"])
def test_sync_public_dns_in_check_mode_writes_nothing_and_says_what_it_would_write(
        run, api, driver, says):
    code, out = sync(run, api, True, "--check", driver=driver,
                     static="records:\n  - {name: www, type: A, values: [192.0.2.10]}\n")
    assert code == 0 and f"dyn.example.org: {says}" in out, out
    assert api.asked and writes(api) == []


def test_a_zone_reconcile_names_what_it_would_change(run, api, monkeypatch):
    live = [{"id": "r", "name": "legacy.dyn.example.org", "type": "A", "content": "192.0.2.9"},
            {"id": "w", "name": "www.dyn.example.org", "type": "A", "content": "192.0.2.10",
             "ttl": 300},
            {"id": "m", "name": "dyn.example.org", "type": "MX", "content": "mx.example.net",
             "ttl": 3600, "prio": 5}]
    monkeypatch.setitem(ANSWERS, "/zones/z", {"records": live})
    static = ("records:\n  - {name: www, type: A, values: [192.0.2.10]}\n"
              "  - {name: '@', type: MX, values: [mx.example.net], prio: 10}\n")
    code, out = sync(run, api, True, "--check", static=static)
    assert code == 0, out
    for named in ("update www.dyn.example.org A: ttl 300 -> 3600",
                  "update dyn.example.org MX: prio 5 -> 10",
                  "delete legacy.dyn.example.org A 192.0.2.9"):
        assert named in out, out
    assert TOKEN[2].decode() not in out and writes(api) == []

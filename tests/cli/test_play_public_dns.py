"""`cloud.sync_public_dns` over a site whose public records are all dynamic, through
`fundament play` and the real ansible-playbook, against a stub of the IONOS API."""

# ruff: noqa: F811 (a test's parameter `run` is the fixture imported below)
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_play_added_groups import run  # noqa: F401 (a fixture)

TOKEN = ("site/provider/dns-host/token", "text", b"prefix.secret")


@pytest.fixture
def ionos():
    """One zone holding one record; `asked` is every request it received."""
    asked: list[tuple[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def _serve(self):
            asked.append((self.command, self.path))
            answer = {"/zones": [{"id": "z", "name": "dyn.example.org"}],
                      "/zones/z": {"records": [{"id": "r", "name": "legacy.dyn.example.org",
                                                "type": "A", "content": "192.0.2.9"}]}}
            out = json.dumps(answer.get(self.path, {})).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = do_PUT = do_DELETE = _serve

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.asked = asked
    yield server
    server.shutdown()
    server.server_close()


def all_dynamic(deletes: bool):
    """The zone holds the estate's endpoint alone, whose value the provider gives; the site
    withdraws one name, which `deletes` lets the play act on."""
    def edit(site: Path, root: Path) -> None:
        for name, old, new in (
                ("site.yml", "zone: example.org, driver: rfc2136",
                 f"zone: dyn.example.org, driver: ionos, deletes: {str(deletes).lower()}"),
                ("cloud.yml", "endpoint: nodes-gw", "endpoint: nodes-gw.dyn")):
            text = (site / name).read_text()
            assert old in text, (name, old)
            (site / name).write_text(text.replace(old, new))
        (site / "dns-records.yml").write_text("remove:\n  - {name: legacy, type: A}\n")

    return edit


def sync(go, ionos, deletes: bool, *flags: str):
    url = f"http://127.0.0.1:{ionos.server_address[1]}"
    code, out, _ = go("example", "cloud.sync_public_dns", "-e", f"ionos_dns_zone_api_base={url}",
                      *flags, edit=all_dynamic(deletes), held=(TOKEN,))
    return code, out


@pytest.mark.parametrize("flags", [["--check"], []], ids=["check", "real"])
def test_a_zone_with_nothing_static_ends_zero_and_asks_the_provider_nothing(run, ionos, flags):
    code, out = sync(run, ionos, False, *flags)
    assert code == 0 and "dyn.example.org: no static record to write" in out, out
    assert ionos.asked == []


def test_a_withdrawal_is_made_where_the_zone_has_no_static_record(run, ionos):
    code, out = sync(run, ionos, True)
    assert code == 0, out
    assert [asked for asked in ionos.asked if asked[0] != "GET"] == [
        ("DELETE", "/zones/z/records/r")]

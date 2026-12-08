"""cloud.provision under the real ansible-playbook, against a stub of the Verda and IONOS APIs.

The DNS tasks hide their results (no_log), so a fault there shows as nothing: what is asserted
is the requests the stub received. The store is a stand-in lookup holding only the slots
`fundament play` declares for the play."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import yaml

from fundament_model import controller_refs, load_site, provision_inputs

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
HOST, NAMES, ADDRESS = "spoke1", ["spoke.example.org", "spoke-b.example.org"], "192.0.2.40"
DNS_KEY, CLOUD_KEY = "prefix.dns-secret", "client-id:client-secret"

LOOKUP = '''
import json, os
from ansible.plugins.lookup import LookupBase


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        slots = json.loads(os.environ["TEST_SLOTS"])
        return [slots[ref] for ref in terms]
'''


class Provider(ThreadingHTTPServer):
    """Both APIs: what was asked, the instances ordered and the zone's records."""

    def __init__(self, template: str):
        super().__init__(("127.0.0.1", 0), Handler)
        self.template = template
        self.asked: list[tuple[str, str, object]] = []
        self.instances: list[dict] = []
        self.records: list[dict] = []
        self.zones = [{"id": "zone-1", "name": "example.org"}]

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def answer(self, method: str, path: str, query: dict, key: str, body):
        if path.startswith("/ionos/"):
            if key != DNS_KEY:
                return 401, {"message": "unauthorized"}
            if (method, path) == ("GET", "/ionos/zones"):
                return 200, self.zones
            if (method, path) == ("GET", "/ionos/zones/zone-1"):
                return 200, {"records": [r for r in self.records
                                         if r["name"] == query["recordName"][0]]}
            if (method, path) == ("POST", "/ionos/zones/zone-1/records"):
                new = [{**r, "id": f"rec-{len(self.records) + n}"} for n, r in enumerate(body)]
                self.records += new
                return 201, new
            if method == "PUT" and path.startswith("/ionos/zones/zone-1/records/"):
                record = next(r for r in self.records if r["id"] == path.rsplit("/", 1)[1])
                record.update(body)
                return 200, record
        if (method, path) == ("POST", "/verda/oauth2/token"):
            return 200, {"access_token": "token"}
        if (method, path) == ("GET", "/verda/volumes"):
            return 200, [{"id": "vol-template", "name": self.template, "location": "eu-1"}]
        if (method, path) == ("GET", "/verda/sshkeys"):
            return 200, [{"id": "key-1", "name": "automation"}]
        if (method, path) == ("GET", "/verda/images"):
            return 200, [{"id": "img-1", "name": "debian 12", "image_type": "debian-12"}]
        if (method, path) == ("GET", "/verda/instance-types"):
            return 200, [{"instance_type": "small-1", "price_per_hour": "1.0", "supported_os": []}]
        if (method, path) == ("GET", "/verda/instance-availability"):
            return 200, [{"location_code": "eu-2", "availabilities": ["small-1"]}]
        if (method, path) == ("GET", "/verda/instances"):
            return 200, self.instances
        if (method, path) == ("POST", "/verda/instances"):
            self.instances.append({"id": "inst-1", "hostname": body["hostname"],
                                   "status": "running", "ip": ADDRESS,
                                   "os_volume_id": "vol-os", "location": "eu-1"})
            return 200, "inst-1"
        return 404, {"message": f"no route {method} {path}"}


class Handler(BaseHTTPRequestHandler):
    def _serve(self):
        url = urlsplit(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        self.server.asked.append((self.command, url.path, body))
        status, data = self.server.answer(self.command, url.path, parse_qs(url.query),
                                          self.headers.get("X-API-Key", ""), body)
        out = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    do_GET = do_POST = do_PUT = do_DELETE = _serve

    def log_message(self, *args):
        pass


def _edit(path: Path, change) -> None:
    data = yaml.safe_load(path.read_text())
    change(data)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


@pytest.fixture
def world(tmp_path: Path):
    """The fixture site with Verda and IONOS as its drivers and public names on a cloud VM,
    the product's collections with the stand-in store, and the running stub."""
    site = tmp_path / FIXTURE.name  # the loader holds the directory to the site's name
    shutil.copytree(FIXTURE, site)
    _edit(site / "hosts" / f"{HOST}.yml", lambda d: d.update(
        names=[{"name": n.split(".")[0], "public": True} for n in NAMES]))
    template = provision_inputs(load_site(site), HOST)["inputs"]["template_volume"]
    server = Provider(template)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def drivers(d):
        d["providers"]["dns-host"]["driver"] = "ionos"
        d["providers"]["cloudy"].update(driver="verda", api_base=f"{server.url}/verda")

    _edit(site / "site.yml", drivers)
    collections = tmp_path / "collections" / "ansible_collections" / "fundament"
    for name in ("core", "cloud"):
        shutil.copytree(ROOT / "collections" / "ansible_collections" / "fundament" / name,
                        collections / name, ignore=shutil.ignore_patterns("wheels"))
    (collections / "core" / "plugins" / "lookup" / "secret.py").write_text(LOOKUP)
    yield tmp_path, site, server
    server.shutdown()
    server.server_close()


def _provision(tmp_path: Path, site: Path, server: Provider, dns_key: str = DNS_KEY,
               *flags: str) -> subprocess.CompletedProcess[str]:
    values = {"site/provider/dns-host/token": dns_key,
              "site/provider/cloudy/svc/token": CLOUD_KEY}
    declared = controller_refs(load_site(site))["cloud.provision"]
    (tmp_path / "inventory.yml").write_text("all: {}\n")
    (tmp_path / "home").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(tmp_path / "collections"),
           "TEST_SLOTS": json.dumps({k: v for k, v in values.items() if k in declared})}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "inventory.yml",
         "fundament.cloud.provision", "-e", f"host={HOST}", "-e", f"fundament_site_dir={site}",
         # The play binds no API base for IONOS: the role's default, replaced from outside.
         "-e", f"ionos_dns_record_api_base={server.url}/ionos",
         "-e", "ionos_dns_record_retries=0", *flags],
        cwd=tmp_path, capture_output=True, text=True, env=env, check=False, timeout=300)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    return done


def _writes(server: Provider) -> list[tuple[str, str]]:
    return [(m, p) for m, p, _ in server.asked if m != "GET" and not p.endswith("/token")]


def test_provision_sets_the_public_name_at_ionos_with_the_token_it_was_given(world):
    tmp_path, site, server = world
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    assert [(r["name"], r["type"], r["content"]) for r in server.records] == [
        (name, "A", ADDRESS) for name in NAMES]
    # The zone answers the token before anything is ordered; the records follow the instance.
    paths = [(m, p) for m, p, _ in server.asked]
    assert paths.index(("GET", "/ionos/zones")) < paths.index(("POST", "/verda/instances"))
    assert _writes(server) == [("POST", "/verda/instances")] + [
        ("POST", "/ionos/zones/zone-1/records")] * len(NAMES)

    # A repeat finds the instance by its name and updates the records it made.
    server.asked.clear()
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == [("PUT", f"/ionos/zones/zone-1/records/rec-{n}")
                               for n in range(len(NAMES))]


@pytest.mark.parametrize("fault", ["token", "zone"])
def test_provision_orders_nothing_when_the_dns_zone_does_not_answer(world, fault):
    tmp_path, site, server = world
    if fault == "zone":
        server.zones = [{"id": "zone-2", "name": "example.net"}]
    done = _provision(tmp_path, site, server,
                      dns_key="prefix.wrong" if fault == "token" else DNS_KEY)
    assert done.returncode != 0
    assert ("GET", "/ionos/zones", None) in server.asked
    assert _writes(server) == []
    said = "HTTP 401" if fault == "token" else "holds no zone example.org"
    assert said in done.stdout, done.stdout + done.stderr


@pytest.mark.parametrize(("placed", "image", "ordered"), [
    ({}, "", "orders small-2 (on demand) in eu-1."),
    # As a node builder is placed: the cheapest type anywhere, from a base image by name.
    ({"location": "auto", "image": "debian 12"}, "debian 12",
     "orders small-1 (on demand) in eu-2, the cheapest available now"),
], ids=["type and location", "autoselect"])
def test_provision_in_check_mode_orders_nothing_and_says_what_it_would_order(world, placed,
                                                                           image, ordered):
    tmp_path, site, server = world
    _edit(site / "hosts" / f"{HOST}.yml", lambda d: d["placement"].update(placed))
    done = _provision(tmp_path, site, server, DNS_KEY, "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == [] and server.instances == [] and server.records == []
    for said in ("nothing is ordered", ordered,
                 f"Image {image or server.template}, SSH key automation.",
                 f"OS volume os-{HOST}, 20 GB; data volume data, 100 GB ssd.",
                 f"points {', '.join(NAMES)} (A, zone example.org at ionos)"):
        assert said in done.stdout, (said, done.stdout)


def test_a_check_run_says_a_stopped_instance_is_offline_and_neither_starts_nor_awaits_it(world):
    tmp_path, site, server = world
    # With the address it had: not one to publish or to reach the host at.
    server.instances.append({"id": "inst-1", "hostname": HOST, "status": "offline",
                             "ip": ADDRESS, "os_volume_id": "vol-os", "location": "eu-1"})
    # A short wait, so that a run that does wait fails here and not after ten minutes.
    done = _provision(tmp_path, site, server, DNS_KEY, "--check",
                      "-e", "verda_provision_ready_retries=2",
                      "-e", "verda_provision_ready_delay=1")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == []
    assert [p for _, p, _ in server.asked].count("/verda/instances") == 1
    for said in (f"{HOST} is offline", "nothing is started", "starts it and waits",
                 f"points {', '.join(NAMES)} (A, zone example.org at ionos)"):
        assert said in done.stdout, (said, done.stdout)
    assert ADDRESS not in done.stdout

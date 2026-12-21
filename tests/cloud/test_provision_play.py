"""cloud.provision under the real ansible-playbook, against a stub of the Verda and IONOS APIs.

The DNS tasks hide their results (no_log), so a fault there shows as nothing: what is asserted
is the requests the stub received. The store is a stand-in lookup holding only the slots
`fundament play` declares for the play."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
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
        # What the provider lists and has free; the types that answer an order with no capacity;
        # volumes left in a location.
        self.types = ["small-1"]
        self.free = [{"location_code": "eu-2", "availabilities": ["small-1"]}]
        self.full: set[str] = set()
        self.leftovers: list[dict] = []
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
            if method == "DELETE" and path.startswith("/ionos/zones/zone-1/records/"):
                self.records = [r for r in self.records if r["id"] != path.rsplit("/", 1)[1]]
                return 200, {}
        if (method, path) == ("POST", "/verda/oauth2/token"):
            return 200, {"access_token": "token"}
        if (method, path) == ("GET", "/verda/volumes"):
            return 200, [{"id": "vol-template", "name": self.template, "location": "eu-1"},
                         *self.leftovers]
        if (method, path) == ("GET", "/verda/sshkeys"):
            return 200, [{"id": "key-1", "name": "automation"}]
        if (method, path) == ("GET", "/verda/images"):
            return 200, [{"id": "img-1", "name": "debian 12", "image_type": "debian-12"}]
        if (method, path) == ("GET", "/verda/instance-types"):
            return 200, [{"instance_type": t, "price_per_hour": "1.0", "supported_os": []}
                         for t in self.types]
        if (method, path) == ("GET", "/verda/instance-availability"):
            return 200, self.free
        if (method, path) == ("GET", "/verda/instances"):
            return 200, self.instances
        if (method, path) == ("PUT", "/verda/instances") and body["action"] in ("shutdown",
                                                                               "delete"):
            if body["action"] == "delete":
                self.instances = [i for i in self.instances if i["id"] not in body["id"]]
            return 200, {}
        if (method, path) == ("POST", "/verda/instances"):
            if body["instance_type"] in self.full:
                return 503, {"code": "service_unavailable",
                             "message": f"Not enough resources to deploy {body['instance_type']}"}
            self.instances.append({"id": "inst-1", "hostname": body["hostname"],
                                   "status": "running", "ip": ADDRESS,
                                   "os_volume_id": "vol-os", "location": body["location_code"],
                                   "instance_type": body["instance_type"]})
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


@pytest.fixture(scope="module")
def collections(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The product's core and cloud collections with the stand-in store, copied once: no test
    writes into them."""
    top = tmp_path_factory.mktemp("collections") / "ansible_collections" / "fundament"
    for name in ("core", "cloud"):
        shutil.copytree(ROOT / "collections" / "ansible_collections" / "fundament" / name,
                        top / name, ignore=shutil.ignore_patterns("wheels"))
    (top / "core" / "plugins" / "lookup" / "secret.py").write_text(LOOKUP)
    return top.parent.parent


@pytest.fixture
def world(tmp_path: Path, collections: Path):
    """The fixture site with Verda and IONOS as its drivers and public names on a cloud VM,
    the product's collections with the stand-in store, and the running stub."""
    site = tmp_path / FIXTURE.name  # the loader holds the directory to the site's name
    shutil.copytree(FIXTURE, site)
    _edit(site / "hosts" / f"{HOST}.yml", lambda d: d.update(
        names=[{"name": n.split(".")[0], "public": True} for n in NAMES]))
    template = provision_inputs(load_site(site), HOST)["inputs"]["template_volume"]
    server = Provider(template)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                              daemon=True)
    thread.start()

    def drivers(d):
        d["providers"]["dns-host"]["driver"] = "ionos"
        d["providers"]["cloudy"].update(driver="verda", api_base=f"{server.url}/verda")

    _edit(site / "site.yml", drivers)
    (tmp_path / "collections").symlink_to(collections)
    yield tmp_path, site, server
    server.shutdown()
    server.server_close()


PLAYBOOK = "import sys; from ansible.cli.playbook import main; main(sys.argv[1:])"


def _play(playbook: str, tmp_path: Path, site: Path, server: Provider, dns_key: str,
          *flags: str) -> subprocess.CompletedProcess[str]:
    values = {"site/provider/dns-host/token": dns_key,
              "site/provider/cloudy/svc/token": CLOUD_KEY}
    declared = controller_refs(load_site(site))[f"cloud.{playbook}"]
    (tmp_path / "inventory.yml").write_text("all: {}\n")
    # The runner's own variable: the run's private directory and its copy of the carried file.
    run = tmp_path / "run"
    run.mkdir(mode=0o700, exist_ok=True)
    (run / "known_hosts").touch()
    play = {"fundament_play": {"run": str(run), "carried_hosts": str(run / "known_hosts")}}
    (tmp_path / "home").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(tmp_path / "collections"),
           "TEST_SLOTS": json.dumps({k: v for k, v in values.items() if k in declared})}
    done = subprocess.run(
        [sys.executable, "-c", PLAYBOOK, "ansible-playbook", "-i", "inventory.yml",
         f"fundament.cloud.{playbook}", "-e", f"host={HOST}", "-e", f"fundament_site_dir={site}",
         # The play binds no API base for IONOS: the role's default, replaced from outside.
         "-e", f"ionos_dns_record_api_base={server.url}/ionos",
         "-e", "ionos_dns_record_retries=0", "-e", json.dumps(play), *flags],
        cwd=tmp_path, capture_output=True, text=True, env=env, check=False, timeout=300)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    return done


def _provision(tmp_path: Path, site: Path, server: Provider, dns_key: str = DNS_KEY,
               *flags: str) -> subprocess.CompletedProcess[str]:
    return _play("provision", tmp_path, site, server, dns_key, *flags)


def _provisioned(server: Provider) -> None:
    """The provider as a first provision leaves it: the instance and the records of the host's
    names. What that play makes is the first test's; the plays after it start from here."""
    server.answer("POST", "/verda/instances", {}, "",
                  {"hostname": HOST, "instance_type": "small-2", "location_code": "eu-1"})
    server.answer("POST", "/ionos/zones/zone-1/records", {}, DNS_KEY,
                  [{"name": name, "type": "A", "content": ADDRESS} for name in NAMES])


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
    # The name of an instance that was deleted: its record stays, at an address that is no one's.
    left = {"id": "rec-old", "name": NAMES[0], "type": "A", "content": "192.0.2.99"}
    server.records.append(left)
    done = _provision(tmp_path, site, server, DNS_KEY, "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == [] and server.instances == [] and server.records == [left]
    assert f"{NAMES[0]} A still points at 192.0.2.99 though no instance exists" in done.stdout
    assert f"{NAMES[1]} A still points" not in done.stdout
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


def test_a_deleted_instance_leaves_no_public_name(world):
    """The names are the provider's address for the host: left behind they point at one the
    provider gives to another customer."""
    tmp_path, site, server = world
    _provisioned(server)
    records = list(server.records)

    done = _play("delete_cloud_vm", tmp_path, site, server, DNS_KEY, "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == [] and server.records == records
    assert all(f"{name} A: would withdraw it (it points at {ADDRESS})" in done.stdout
               for name in NAMES), done.stdout

    done = _play("delete_cloud_vm", tmp_path, site, server, DNS_KEY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert server.records == [] and server.instances == []
    assert "deleted in its console, or by an earlier run" not in done.stdout, done.stdout

    # Nothing is left to withdraw the second time, and that is no error.
    done = _play("delete_cloud_vm", tmp_path, site, server, DNS_KEY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "nothing to withdraw" in done.stdout


def test_an_instance_deleted_in_the_console_leaves_no_public_name_once_the_play_ran(world):
    """A deletion made in the console leaves the names until this play ran; the play withdraws
    them where it finds no instance too."""
    tmp_path, site, server = world
    _provisioned(server)
    server.instances.clear()

    done = _play("delete_cloud_vm", tmp_path, site, server, DNS_KEY)
    assert done.returncode == 0, done.stdout + done.stderr
    assert server.records == []
    assert "deleted in its console, or by an earlier run" in done.stdout, done.stdout


ROWS = [("big-1", "eu-1"), ("small-2", "eu-1"), ("small-2", "eu-2")]


def _rows(site: Path, *rows: tuple[str, str]) -> None:
    """The host's placement as the site's order of rows, from a provider image by name."""
    def change(d):
        for key in ("instance_type", "location"):
            d["placement"].pop(key, None)
        d["placement"].update(image="debian 12", candidates=[
            {"instance_type": t, "location": loc} for t, loc in rows])
    _edit(site / "hosts" / f"{HOST}.yml", change)


def _orders(server: Provider) -> list[tuple[str, str]]:
    return [(b["instance_type"], b["location_code"]) for m, p, b in server.asked
            if (m, p) == ("POST", "/verda/instances")]


def test_provision_takes_the_first_free_candidate_in_the_sites_order(world):
    tmp_path, site, server = world
    # The cheaper type the provider has free in eu-2 is none of the rows; the first row is full
    # now, the second is free, and the third is free as well.
    server.types = ["small-1", "small-2", "big-1"]
    server.free = [{"location_code": "eu-1", "availabilities": ["small-2"]},
                   {"location_code": "eu-2", "availabilities": ["small-1", "small-2"]}]
    server.full = {"big-1"}
    _rows(site, ("big-1", "eu-1"), ("ghost-1", "eu-1"), ("small-2", "eu-1"), ("small-2", "eu-2"))
    done = _provision(tmp_path, site, server, DNS_KEY, "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert _writes(server) == []
    for said in ("row 1: big-1 in eu-1: no capacity now",
                 "row 2: ghost-1 in eu-1: the provider does not list this type",
                 "row 3: small-2 in eu-1: taken: the first row with capacity now",
                 "row 4: small-2 in eu-2: free now, not taken: row 3 is before it",
                 "Capacity can change before the order"):
        assert said in done.stdout, (said, done.stdout)

    _rows(site, *ROWS)
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    assert _orders(server) == [("big-1", "eu-1"), ("small-2", "eu-1")]
    assert server.instances[0]["location"] == "eu-1"
    for said in ("ordered row 2: small-2 in eu-1", "row 1: big-1 in eu-1: passed"):
        assert said in done.stdout, (said, done.stdout)


def test_nothing_outside_a_placements_candidates_is_ever_ordered(world):
    tmp_path, site, server = world
    # Every row is full, and a cheaper type is free: it is not ordered. The host's data volume
    # lies in eu-2, so the rows of eu-1 are not tried either.
    server.types = ["small-1", "small-2", "big-1"]
    server.free = [{"location_code": "eu-2", "availabilities": ["small-1"]}]
    server.full = {"small-2", "big-1"}
    server.leftovers = [{"id": "vol-left", "name": "data", "location": "eu-2"}]
    _rows(site, *ROWS)
    done = _provision(tmp_path, site, server)
    assert done.returncode != 0
    assert _orders(server) == [("small-2", "eu-2")] and server.instances == []
    for said in ("row 1: big-1 in eu-1: passed, not the location of the host's volumes (eu-2)",
                 "row 3: small-2 in eu-2", "nothing is ordered:"):
        assert said in done.stdout, (said, done.stdout)


def test_a_host_that_exists_stays_where_it_is(world):
    tmp_path, site, server = world
    server.instances.append({"id": "inst-1", "hostname": HOST, "status": "running",
                             "ip": ADDRESS, "os_volume_id": "vol-os", "location": "eu-2",
                             "instance_type": "small-1"})
    _rows(site, ("big-1", "eu-1"), ("small-2", "eu-1"))
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    assert not [w for w in _writes(server) if "/verda/" in w[1]]
    assert f"{HOST} exists as small-1 in eu-2, which is none of the placement's" in " ".join(
        done.stdout.split()), done.stdout


def _sshd_answers_with(key: Path, run: Path, known_hosts: Path) -> str:
    """What ssh says to a real sshd that holds only `key`, dialled strictly on `known_hosts`
    under the host's alias: its host key is checked before any authentication."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = run / f"sshd-{port}"
    config.write_text(f"Port {port}\nListenAddress 127.0.0.1\nHostKey {key}\n"
                      f"PidFile {run}/pid-{port}\nUsePAM no\nPasswordAuthentication no\n")
    sshd = subprocess.Popen(["/usr/sbin/sshd", "-D", "-f", str(config)],
                            stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        done = subprocess.run(
            ["ssh", "-p", str(port), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
             "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlias=" + HOST,
             "-o", f"UserKnownHostsFile={known_hosts}", "-o", "GlobalKnownHostsFile=/dev/null",
             "-F", "/dev/null", "127.0.0.1", "true"],
            capture_output=True, text=True, check=False, timeout=30)
        return done.stderr
    finally:
        sshd.terminate()
        sshd.wait()


def test_a_new_cloud_vm_is_trusted_at_first_contact_only_by_the_key_the_controller_made(world):
    """A host the model marks short-lived is born with a key made for it. Judged with a real
    sshd holding the key the order carried: the run's carried file accepts that key and refuses
    another, the host's earlier life is not accepted, the private half is in no output and in no
    file the run left, and an instance that exists is left as it is."""
    tmp_path, site, server = world
    run = tmp_path / "run"
    run.mkdir(mode=0o700)
    carried = run / "known_hosts"
    unrelated = "other-host ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAA"
    # The earlier life's key is of another type than the new one: replacing a key of one type
    # would not drop it.
    for name, kind in (("earlier", "ecdsa"), ("stranger", "ed25519")):
        subprocess.run(["ssh-keygen", "-q", "-t", kind, "-N", "", "-f", str(run / name)],
                       check=True)
    old = (run / "earlier.pub").read_text().split()[:2]
    carried.write_text(f"{HOST} {' '.join(old)}\n{unrelated}\n")

    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    order = next(b for m, p, b in server.asked if (m, p) == ("POST", "/verda/instances"))
    script = order["startup_script"]
    private = re.search(r"(-----BEGIN OPENSSH PRIVATE KEY-----\n.*?\n-----END OPENSSH PRIVATE "
                        r"KEY-----)", script, re.S).group(1)
    body = private.splitlines()[1]
    made = run / "made"
    made.write_text(private + "\n")
    made.chmod(0o600)

    # The line carried is the public half of that key, and only it for the host.
    public = subprocess.run(["ssh-keygen", "-y", "-f", str(made)], capture_output=True,
                            text=True, check=True).stdout.split()[:2]
    lines = carried.read_text().splitlines()
    assert [ln for ln in lines if ln.startswith(f"{HOST} ")] == [f"{HOST} {' '.join(public)}"]
    assert unrelated in lines

    # No output and no file the run left holds the private half; the script is not stored.
    assert body not in done.stdout + done.stderr
    assert [p.name for p in run.iterdir() if p.name.startswith("host-key.")] == []
    assert body not in carried.read_text()
    assert ("POST", "/verda/scripts") not in [(m, p) for m, p, _ in server.asked]

    # First contact: the key it was born with is accepted, any other and the earlier life are not.
    assert "Host key verification failed" not in _sshd_answers_with(made, run, carried)
    for key in ("stranger", "earlier"):
        assert "Host key verification failed" in _sshd_answers_with(run / key, run, carried)

    # An instance that exists was born with its own key: nothing is made and nothing carried.
    before = carried.read_text()
    server.asked.clear()
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("POST", "/verda/instances") not in [(m, p) for m, p, _ in server.asked]
    assert carried.read_text() == before

    # A host the model does not mark short-lived is ordered as before: no script, no line.
    _edit(site / "hosts" / f"{HOST}.yml", lambda d: d.update(presence="always"))
    server.instances.clear()
    carried.write_text("")
    done = _provision(tmp_path, site, server)
    assert done.returncode == 0, done.stdout + done.stderr
    order = next(b for m, p, b in server.asked if (m, p) == ("POST", "/verda/instances"))
    assert "startup_script" not in order and carried.read_text() == ""

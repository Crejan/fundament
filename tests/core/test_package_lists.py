"""a_check_run_refreshes_the_package_lists_and_changes_nothing_else: converge.yml's tier play
under the real ansible-playbook, with the real apt-get, python3-apt and apt module over an apt
root of its own (APT_CONFIG), whose one source offers one package. No root, no network.

Skips without apt: the operator's Mac. In the sandbox ansible-playbook starts only with TMPDIR
under /tmp/claude."""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PLAYBOOKS = ROOT / "collections/ansible_collections/fundament/core/playbooks"
SYSTEM_PYTHON = "/usr/bin/python3"  # the one that has python3-apt
PACKAGE = "fixture-package"
SAID = "check mode: the package lists were refreshed"
TASK = "Refresh package lists older than an hour"

pytestmark = pytest.mark.skipif(
    not shutil.which("apt-get")
    or subprocess.run([SYSTEM_PYTHON, "-c", "import apt"], capture_output=True).returncode != 0,
    reason="needs apt-get and python3-apt")


class AptRoot:
    """An apt of its own: configuration, sources, lists and dpkg status under one directory."""

    def __init__(self, base: Path):
        self.path = base / "aptroot"
        for part in ("etc/apt/sources.list.d", "etc/apt/preferences.d", "etc/apt/apt.conf.d",
                     "etc/apt/trusted.gpg.d", "var/lib/apt/lists/partial",
                     "var/cache/apt/archives/partial", "var/lib/dpkg", "var/log/apt", "repo"):
            (self.path / part).mkdir(parents=True)
        (self.path / "var/lib/dpkg/status").write_text("")
        index = (f"Package: {PACKAGE}\nVersion: 1\nArchitecture: all\nFilename: none.deb\n"
                 f"Size: 1\nSHA256: {'0' * 64}\nDescription: of the test\n\n").encode()
        (self.path / "repo/Packages").write_bytes(index)
        (self.path / "repo/Release").write_text(
            f"Date: Thu, 01 Jan 2026 00:00:00 UTC\nSHA256:\n"
            f" {hashlib.sha256(index).hexdigest()} {len(index)} Packages\n")
        self.source = f"deb [trusted=yes] file:{self.path}/repo ./\n"
        self.sources()
        self.config = self.path / "apt.conf"
        self.config.write_text(
            f'Dir "{self.path}";\nDir::State::status "{self.path}/var/lib/dpkg/status";\n'
            'Dir::Bin::methods "/usr/lib/apt/methods";\nAPT::Sandbox::User "";\n'
            'Acquire::http::Proxy "false";\nAcquire::Retries "0";\n')
        self.lists = self.path / "var/lib/apt/lists"

    def sources(self, *more: str) -> None:
        (self.path / "etc/apt/sources.list").write_text(self.source + "".join(more))

    def has_lists(self) -> bool:
        return any(p.name.endswith("Packages") for p in self.lists.iterdir())

    def age_lists(self, seconds: int) -> None:
        then = time.time() - seconds
        os.utime(self.path / "var/lib/apt/periodic/update-success-stamp", (then, then))

    def beside_the_lists(self) -> dict[str, bytes]:
        """Every file but apt's lists, cache and logs: what neither the refresh nor the
        simulated install of a check has business with."""
        return {str(p.relative_to(self.path)): p.read_bytes()
                for p in sorted(self.path.rglob("*")) if p.is_file()
                and not str(p.relative_to(self.path)).startswith(
                    ("var/lib/apt/", "var/cache/apt/", "var/log/apt/"))}


def run(base: Path, apt: AptRoot, plays: list[dict], *flags: str,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    play = base / "play.yml"
    play.write_text(yaml.safe_dump(plays, sort_keys=False))
    (base / "home").mkdir(exist_ok=True)
    (base / "hosts.yml").write_text(yaml.safe_dump({"all": {"hosts": {"node": {
        "ansible_connection": "local", "ansible_python_interpreter": SYSTEM_PYTHON}}}}))
    env = {**os.environ, "HOME": str(base / "home"), "ANSIBLE_NOCOLOR": "1",
           "APT_CONFIG": str(apt.config),
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"), **(env or {})}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(base / "hosts.yml"),
         str(play), *flags], cwd=base, capture_output=True, text=True, env=env, check=False,
        timeout=300)
    if "Local RPC server did not start" in done.stdout + done.stderr:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    return done


def converge_tier(base: Path, apt: AptRoot, *flags: str,
                  env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """converge.yml's `shared` tier over one host whose one role installs the package."""
    [tier] = [p for p in yaml.safe_load((PLAYBOOKS / "converge.yml").read_text())
              if p["name"] == "Tier shared"]
    shutil.copytree(PLAYBOOKS / "tasks", base / "tasks", dirs_exist_ok=True)
    role = base / "roles/installs/tasks"
    role.mkdir(parents=True, exist_ok=True)
    (role / "main.yml").write_text(yaml.safe_dump([
        {"name": "Install", "ansible.builtin.apt": {"name": PACKAGE}, "register": "installed"},
        {"name": "Announce", "ansible.builtin.debug": {"msg": "the real run starts its unit"},
         "when": "ansible_check_mode and installed is changed"}]))
    row = {"role": "installs", "run": "installs", "source": "", "tags": [], "phase": "service"}
    tier = tier | {"hosts": "node", "vars": {
        "fundament_run": {"hub_only": [], "waves": [["node"]], "site_params": "",
                          "tier_roles": {"shared": [row]}},
        "fundament_roles": [{"role": "installs"}], "fundament_host": "node",
        # The play refuses a host whose OS is not the model's: this one's own.
        "fundament_os": {"name": "this one",
                         "distributions": ["{{ ansible_facts['distribution'] }}"],
                         "release": "{{ ansible_facts['distribution_version'].split('.')[0] }}"}}}
    return run(base, apt, [tier], *flags, env=env)


@pytest.mark.parametrize("flags", [(), ("--tags=installs",)], ids=["whole", "one-role"])
def test_a_check_run_refreshes_the_package_lists_and_changes_nothing_else(tmp_path, flags):
    apt = AptRoot(tmp_path)  # as an image ships it: the directory new, no list in it
    assert not apt.has_lists()
    before = apt.beside_the_lists()
    done = converge_tier(tmp_path, apt, "--check", *flags)
    assert done.returncode == 0, done.stdout + done.stderr
    assert apt.has_lists() and SAID in done.stdout, done.stdout
    assert "the real run starts its unit" in done.stdout, done.stdout
    # One change counted, the install a real run would make; the refresh is not one.
    assert "changed=1 " in done.stdout.split("PLAY RECAP")[1], done.stdout
    assert apt.beside_the_lists() == before
    assert not list((apt.path / "var/cache/apt/archives").glob("*.deb"))


def test_lists_are_asked_again_after_an_hour_and_not_before(tmp_path):
    apt = AptRoot(tmp_path)
    for age, asked in ((0, True), (60, False), (3700, True)):
        if age:
            apt.age_lists(age)
        done = converge_tier(tmp_path, apt, "--check")
        assert done.returncode == 0, done.stdout + done.stderr
        assert (SAID in done.stdout) is asked, (age, done.stdout)


class Refuses(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(401)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def refusing():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Refuses)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()


def refresh(base: Path, apt: AptRoot, args: dict, *flags: str) -> subprocess.CompletedProcess:
    return run(base, apt, [{"hosts": "node", "gather_facts": False, "tasks": [
        {"name": "Refresh", "fundament.linux.apt_lists": args}]}], *flags)


@pytest.mark.parametrize("flags", [("--check",), ()], ids=["check", "real"])
def test_a_source_that_cannot_be_reached_fails_the_refresh_by_name(tmp_path, flags):
    """Every retry asks again: the source that did answer renews the lists directory, which
    must not pass for a refresh."""
    apt = AptRoot(tmp_path)
    apt.sources("deb http://127.0.0.1:1/debian stable main\n")  # nothing listens
    # The role's own task, without its waits for apt's lock.
    [task, _] = yaml.safe_load((PLAYBOOKS.parents[1] / "linux/roles/package_lists/tasks"
                                / "main.yml").read_text())
    done = run(tmp_path, apt, [{"hosts": "node", "tasks": [task | {"delay": 0}]}], *flags)
    assert done.returncode != 0, done.stdout
    assert f"TASK [{TASK}" in done.stdout and "127.0.0.1:1" in done.stdout, done.stdout


@pytest.mark.parametrize("tolerated", [True, False])
def test_only_a_tolerated_source_may_refuse(tmp_path, refusing, tolerated):
    """A fresh Proxmox node's enterprise archive answers 401 until a later role disables it."""
    apt = AptRoot(tmp_path)
    apt.sources(f"deb {refusing}debian stable main\n")
    done = refresh(tmp_path, apt, {"tolerate": [refusing]} if tolerated else {})
    assert (done.returncode == 0) is tolerated, done.stdout + done.stderr
    assert apt.has_lists() and "401" in done.stdout + done.stderr


def test_the_refresh_is_no_role_that_came_to_the_host(tmp_path):
    """The overview takes a host a role came to for one whose roles were checked: a run whose
    --tags selects none of them must not count, though the refresh still runs."""
    apt = AptRoot(tmp_path)
    report = tmp_path / "report.json"
    config = tmp_path / "ansible.cfg"
    config.write_text(f"[defaults]\ncallbacks_enabled = fundament.core.report\n"
                      f"[callback_fundament_report]\npath = {report}\n")
    done = converge_tier(tmp_path, apt, "--check", "--tags=none-of-them",
                         env={"ANSIBLE_CONFIG": str(config)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert SAID in done.stdout
    assert json.loads(report.read_text())["reached"] == []


FUNDAMENT = ROOT / "collections/ansible_collections/fundament"
ENTERPRISE = "deb https://enterprise.proxmox.com/debian/pve trixie pve-enterprise\n"


def real_task(path: str, prefix: str) -> dict:
    [task] = [t for t in yaml.safe_load((FUNDAMENT / path).read_text())
              if t.get("name", "").startswith(prefix)]
    return {k: v for k, v in task.items() if k != "notify"}  # the handler is the role's


@pytest.fixture
def fresh_proxmox_node(tmp_path, refusing):
    """The enterprise archive a fresh node ships, answering 401 as it does without a
    subscription (through a proxy of this machine: no network), and the packages the roles
    install already there, since the test runs no root."""
    apt = AptRoot(tmp_path)
    apt.sources(ENTERPRISE)
    with apt.config.open("a") as handle:
        handle.write(f'Acquire::https::Proxy "{refusing}";\n')
    (apt.path / "var/lib/dpkg/status").write_text("".join(
        f"Package: {name}\nStatus: install ok installed\nVersion: 1\nArchitecture: all\n"
        f"Maintainer: test\nDescription: of the test\n\n"
        for name in ("wireguard", "wireguard-tools", "fixture-kernel")))
    return apt


@pytest.mark.parametrize("role_task", [
    ("network/roles/wireguard/tasks/main.yml", "Install WireGuard"),
    ("linux/roles/boot/tasks/kernel-debian.yml", "Install the wanted kernel"),
    ("linux/roles/base/tasks/packages.yml", "Refresh the package "),
], ids=["wireguard", "boot", "base"])
def test_a_role_before_proxmox_survives_the_enterprise_source_of_a_fresh_node(
        tmp_path, fresh_proxmox_node, role_task):
    """The first converge of a fresh Proxmox node runs these roles' own tasks while its
    enterprise source still answers 401: a refresh of their own would fail the run."""
    task = real_task(*role_task)
    done = run(tmp_path, fresh_proxmox_node, [{
        "hosts": "node", "gather_facts": True,
        "vars": {"base_sources_written": {"changed": True},
                 "base_vendor_converted": {"changed": False},
                 "boot_kernel": {"packages": {"any": ["fixture-kernel"]}}},
        "tasks": [task]}])
    assert done.returncode == 0, done.stdout + done.stderr


def asks_for_lists(node) -> bool:
    if isinstance(node, dict):
        return (any(key in node for key in ("update_cache", "cache_valid_time"))
                or any(asks_for_lists(value) for value in node.values()))
    if isinstance(node, list):
        return any(asks_for_lists(value) for value in node)
    return isinstance(node, str) and "apt-get update" in node


def test_no_role_before_proxmox_asks_apt_for_the_lists_itself():
    """The play refreshed them, tolerating the enterprise source; a role's own refresh does
    not, and fails the first converge of a fresh node. The one that must refresh (its sources
    changed) goes through fundament.linux.apt_lists."""
    rows = yaml.safe_load((ROOT / "python/model/src/fundament_model/catalogue/profiles.yml")
                          .read_text())["profiles"]
    roles = [r["role"] for r in rows["base"]["rows"] if r["phase"] == "os"]
    for row in rows["hypervisor"]["rows"]:
        if row["role"] == "fundament.virt.proxmox":
            break
        roles.append(row["role"])
    asking = []
    for role in roles:
        _, collection, name = role.split(".")
        for tasks in (FUNDAMENT / collection / "roles" / name / "tasks").rglob("*.yml"):
            if asks_for_lists(yaml.safe_load(tasks.read_text())):
                asking.append(str(tasks.relative_to(FUNDAMENT)))
    assert asking == [], asking

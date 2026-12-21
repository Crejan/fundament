"""A reload or a restart is judged by its own end, never by a pause: the roles' own handlers under
the real ansible-playbook, against a service that is slow on purpose. Slow is a count of reads,
so no verdict here depends on how fast the machine is.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml
from stand_in import stand_in

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections/ansible_collections/fundament"
SLOW = 3  # reads after the signal that still answer with the state from before it

# Keeps what it is asked beside the link it runs as; a reload leaves the mark the server reads.
SYSTEMCTL = """#!/bin/sh
here=$(dirname "$0")
case "$*" in
  *NRestarts*) printf 'MainPID=4242\\nNRestarts=%s\\n' "$(cat "$here/restarts")" ;;
  *MainPID*) echo 4242 ;;
  *is-active*) echo active ;;
  *show*) printf 'LoadState=loaded\\nActiveState=active\\n' ;;
  *reload\\ *prometheus*) : > "$here/reloaded" ;;
esac
"""
# One line of `ss -Hltnp` per listener; the first reads find none yet, as before a bind.
SS = """#!/bin/sh
here=$(dirname "$0")
echo >> "$here/ss-reads"
[ "$(wc -l < "$here/ss-reads")" -gt "$(cat "$here/ss-slow")" ] || exit 0
printf 'LISTEN 0 128 0.0.0.0:1 0.0.0.0:* users:(("x",pid=%s,fd=3))\\n' "$(cat "$here/ss-pid")"
"""
QUIET = "#!/bin/sh\nexit 0\n"


def _page(successful: int, stamp: str, started: str = "1.6e+09") -> bytes:
    lines = []
    for name, value in (("process_start_time_seconds", started),
                        ("prometheus_config_last_reload_success_timestamp_seconds", stamp),
                        ("prometheus_config_last_reload_successful", successful)):
        lines += [f"# HELP {name} The last reload.", f"# TYPE {name} gauge", f"{name} {value}"]
    return ("\n".join(lines) + "\n").encode()


@contextlib.contextmanager
def _server(mark: Path, was_good: bool, end: str):
    """The metrics page: until SLOW reads after the signal the state from before, then this
    reload's end. A refused reload leaves the success timestamp where it was. A server that
    died of its files and was started again says 1 with a new timestamp before it has loaded."""
    before = _page(int(was_good), "1.7e+09")
    after = {"taken": _page(1, "1.8e+09"), "refused": _page(0, "1.7e+09"),
             "started_again": _page(1, "1.8e+09", "1.8e+09")}[end]
    reads = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if mark.exists():
                reads.append(None)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(after if len(reads) > SLOW else before)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                     daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def _ready(after: int | None):
    """`/-/ready`: 503 while the server loads, for `after` reads (None: for good), then 200."""
    reads = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            reads.append(None)
            up = after is not None and len(reads) > after
            self.send_response(200 if up and self.path == "/prometheus/-/ready" else 503)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                     daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _converge(tmp: Path, role: str, topic: str, hosts: dict[str, dict], *args: str
              ) -> dict[str, str]:
    """Each host's failure, empty where it passed, of the role's handlers for `topic`."""
    collection, name = role.split(".")
    copy = tmp / "roles" / name
    shutil.copytree(COLLECTIONS / collection / "roles" / name, copy)
    (copy / "tasks" / "main.yml").write_text(yaml.safe_dump(
        [{"name": "Change a file", "ansible.builtin.debug": {"msg": "changed"},
          "changed_when": True, "notify": topic}]))
    # Only the handlers run: none of the role's other inputs is needed.
    (copy / "meta" / "argument_specs.yml").unlink()
    # No sleeping between tries: the stand-ins count them.
    handlers = yaml.safe_load((copy / "handlers" / "main.yml").read_text())
    for task in handlers:
        if "delay" in task:
            task["delay"] = 0
    (copy / "handlers" / "main.yml").write_text(yaml.safe_dump(handlers, width=1000))
    inventory = tmp / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": hosts}}))
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "all", "connection": "local", "gather_facts": False,
        "environment": {"PATH": "{{ bin }}:" + os.environ["PATH"]}, "roles": [name]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles")}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(inventory), str(play),
         *args],        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert "PLAY RECAP" in said, said
    failures = dict(re.findall(r"(?ms)^fatal: \[(\w+)\]: FAILED!(.*?)(?=^[A-Za-z]|\Z)", said))
    return {host: failures.get(host, "") for host in hosts}


def test_a_reload_is_judged_by_its_own_end_not_by_a_pause(tmp_path, can_bind):
    if not can_bind:
        pytest.skip("the stand-in server binds a local port, which this sandbox refuses")
    # host: (the reload before this one was good, how this one ends)
    cases = {"taken": (True, "taken"), "refused": (True, "refused"),
             "mended": (False, "taken"), "still_refused": (False, "refused"),
             "died": (True, "started_again")}
    with contextlib.ExitStack() as servers:
        hosts = {}
        for host, (was_good, end) in cases.items():
            bin_ = tmp_path / host
            stand_in(bin_ / "systemctl", SYSTEMCTL)
            port = servers.enter_context(_server(bin_ / "reloaded", was_good, end))
            hosts[host] = {"bin": str(bin_), "prometheus_port": port}
        failed = _converge(tmp_path, "observability.prometheus", "prometheus: reload", hosts,
                           "-e", json.dumps({"prometheus_reload_tries": SLOW + 2}))
    assert failed["taken"] == ""
    assert failed["mended"] == ""
    assert "has not taken" in failed["refused"]
    assert "has not taken" in failed["still_refused"]
    assert "has not taken" in failed["died"]


def test_a_restart_is_good_only_where_the_process_it_started_answers_ready(tmp_path, can_bind):
    """The unit is Type=simple and comes back by itself: "active" says nothing of a server that
    died of its files."""
    if not can_bind:
        pytest.skip("the stand-in server binds a local port, which this sandbox refuses")
    # host: (reads before ready, whose pid holds the port, restarts systemd counts since)
    cases = {"ready_late": (SLOW, 4242, 0), "never_ready": (None, 4242, 0),
             "died_and_came_back": (0, 4242, 1), "another_answers": (0, 42420, 0)}
    with contextlib.ExitStack() as servers:
        hosts = {}
        for host, (after, pid, restarts) in cases.items():
            bin_ = tmp_path / host
            stand_in(bin_ / "systemctl", SYSTEMCTL)
            stand_in(bin_ / "ss", SS)
            for name, value in (("ss-pid", pid), ("ss-slow", 0), ("restarts", restarts)):
                (bin_ / name).write_text(f"{value}\n")
            hosts[host] = {"bin": str(bin_),
                           "prometheus_port": servers.enter_context(_ready(after))}
        failed = _converge(tmp_path, "observability.prometheus", "prometheus: restart", hosts,
                           "-e", json.dumps({"prometheus_ready_tries": SLOW + 2}))
    assert failed["ready_late"] == ""
    for host in ("never_ready", "died_and_came_back", "another_answers"):
        assert "prometheus did not come up from this restart" in failed[host], host


def test_porter_runs_only_where_the_restarted_process_holds_the_listener(tmp_path, can_bind):
    """The unit is Type=simple: where another program has the port, "active" and an answering
    port are both true before the bind has failed."""
    if not can_bind:
        pytest.skip("the other program's listener binds a local port, which this sandbox refuses")
    # host: (whose pid holds the port, reads before it shows)
    cases = {"own": (4242, 0), "own_late": (4242, SLOW), "another": (42420, 0)}
    with socket.create_server(("127.0.0.1", 0)) as taken:
        port = taken.getsockname()[1]
        hosts = {}
        for host, (pid, slow) in cases.items():
            bin_ = tmp_path / host
            for program, text in (("systemctl", SYSTEMCTL), ("ss", SS), ("systemd-run", QUIET),
                                  ("journalctl", QUIET)):
                stand_in(bin_ / program, text)
            (bin_ / "ss-pid").write_text(f"{pid}\n")
            (bin_ / "ss-slow").write_text(f"{slow}\n")
            hosts[host] = {"bin": str(bin_), "porter_listen": f"0.0.0.0:{port}",
                           "porter_ready_timeout": SLOW + 2}
        failed = _converge(tmp_path, "identity.porter", "porter: check and restart", hosts)
    assert failed["own"] == ""
    assert failed["own_late"] == ""
    assert "does not hold" in failed["another"]

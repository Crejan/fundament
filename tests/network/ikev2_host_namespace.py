"""Run inside `unshare --user --map-root-user --net --mount`: the responder role's tasks under the
real ansible-playbook on a host that has nothing yet, /etc, /run and /usr/sbin overlaid so the
guest is not touched.

`python ikev2_host_namespace.py <plan.json>`; the plan holds `playbook`, `env`, `scratch`,
`systemctl` and `swanctl` (stand-in programs), `program` (the host kit's
fundament-ikev2-crl), `ansible_playbook` and the signer's `crl`, `tls_cert`, `tls_key` and
`port`. The first two runs have no signer; then the signer serves and the installed timer's
command runs. Prints JSON.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import shlex
import ssl
import subprocess
import sys
import threading
from pathlib import Path


def mount(*args: str) -> None:
    subprocess.run(["mount", *args], check=True)


def isolate(plan: dict) -> None:
    mount("-t", "tmpfs", "tmpfs", "/mnt")
    for name, target in (("etc", "/etc"), ("sbin", "/usr/sbin")):
        upper, work = Path("/mnt", name, "upper"), Path("/mnt", name, "work")
        upper.mkdir(parents=True)
        work.mkdir()
        mount("-t", "overlay", "overlay", "-o",
              f"lowerdir={target},upperdir={upper},workdir={work},userxattr", target)
    mount("-t", "tmpfs", "tmpfs", "/run")
    # A directory the guest has already is the guest's root's, which this namespace cannot own.
    for existing in ("/etc/fundament", "/etc/sysctl.d", "/etc/systemd/system",
                     "/usr/local/sbin"):
        if Path(existing).is_dir():
            mount("-t", "tmpfs", "tmpfs", existing)
    mount("--bind", plan["systemctl"], "/usr/bin/systemctl")
    Path("/usr/sbin/swanctl").symlink_to(plan["swanctl"])
    subprocess.run(["ip", "link", "set", "lo", "up"], check=True)


def host() -> dict:
    """What the host holds now."""
    state = Path("/run/units.json")
    units = json.loads(state.read_text()) if state.exists() else {"active": [], "enabled": []}
    return {"running": "strongswan" in units["active"],
            "strongswan_enabled": "strongswan" in units["enabled"],
            "timer": "fundament-ikev2-crl.timer" in units["active"],
            "list": Path("/etc/swanctl/x509crl/fundament-vpn-signer.crl").is_file()}


def converge(plan: dict, *flags: str) -> dict:
    run = subprocess.run([plan["ansible_playbook"], "-i", "localhost,", plan["playbook"], *flags],
                         capture_output=True, text=True, env={**os.environ, **plan["env"]})
    return {"rc": run.returncode, "output": run.stdout + run.stderr, **host()}


def serve(plan: dict) -> None:
    class Signer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = Path(plan["crl"]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", plan["port"]), Signer)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(plan["tls_cert"], plan["tls_key"])
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def main() -> None:
    plan = json.loads(Path(sys.argv[1]).read_text())
    isolate(plan)
    out = {"check": converge(plan, "--check"), "first": converge(plan)}
    for name, run in out.items():
        if run["rc"]:
            sys.exit(f"the {name} run failed:\n{run['output']}")
    serve(plan)
    unit = Path("/etc/systemd/system/fundament-ikev2-crl.service").read_text()
    command = shlex.split(re.search(r"^ExecStart=(.*)$", unit, re.M).group(1))
    timer = subprocess.run(command, capture_output=True, text=True)
    out["timer"] = {"rc": timer.returncode, "output": timer.stdout + timer.stderr, **host()}
    out["second"] = converge(plan)
    print(json.dumps(out))


if __name__ == "__main__":
    main()

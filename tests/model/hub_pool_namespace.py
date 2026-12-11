"""Run inside `unshare --user --map-root-user --net --mount`: the hub's iptables tasks against a
host that holds a real ESP tunnel to a pool client, both ends in network namespaces of one user
namespace, so nothing of the guest's network is touched.

`python hub_pool_namespace.py <plan.json>`; the plan holds `playbook`, `nft` (the responder's
forward table), `pool_address`, `selectors` (the IKEv2 child's traffic selectors, which carry what
goes through the tunnel), `addresses` (the host's own, put on its loopback), `guest` (a machine
behind the host's bridge: `address`, `gateway`), `cases` (`label`, `through` tunnel or clear,
`address`, `port`) and, where a role puts the addresses on the host itself, `address_commands` (each
an argv), run instead of putting them on its loopback. Prints JSON: the second run's `changed` count
and, per label, whether the connection opened. The tunnel's keys are throwaway ones, made here.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
from pathlib import Path

HOST_OUTER, CLIENT_OUTER = "203.0.113.1", "203.0.113.2"
ESP = ["proto", "esp", "mode", "tunnel", "enc", "cbc(aes)"]


def ip(*args: str, netns: str | None = None) -> None:
    prefix = ["ip", "-n", netns] if netns else ["ip"]
    subprocess.run([*prefix, *args], check=True)


def state(src: str, dst: str, spi: str) -> None:
    """One ESP state, on both ends with the same throwaway keys."""
    key, mac = "0x" + secrets.token_hex(32), "0x" + secrets.token_hex(32)
    for netns in (None, "c"):
        ip("xfrm", "state", "add", "src", src, "dst", dst, "spi", spi, *ESP, key, "auth",
           "hmac(sha256)", mac, netns=netns)


def policy(netns: str | None, direction: str, src: str, dst: str, outer: tuple[str, str]) -> None:
    ip("xfrm", "policy", "add", "src", src, "dst", dst, "dir", direction,
       "tmpl", "src", outer[0], "dst", outer[1], "proto", "esp", "mode", "tunnel", netns=netns)


def tunnel(pool_address: str, selectors: list[str]) -> None:
    """ESP from the client's `pool_address` to the child's traffic selectors and back, with the
    policies strongSwan installs for each selector: in and forward at the host, out at both ends'
    sending side. What no selector names leaves the client in clear."""
    state(CLIENT_OUTER, HOST_OUTER, "0x1001")
    state(HOST_OUTER, CLIENT_OUTER, "0x1002")
    pool = f"{pool_address}/32"
    for selector in selectors:
        policy("c", "out", pool, selector, (CLIENT_OUTER, HOST_OUTER))
        policy(None, "in", pool, selector, (CLIENT_OUTER, HOST_OUTER))
        policy(None, "fwd", pool, selector, (CLIENT_OUTER, HOST_OUTER))
        policy(None, "out", selector, pool, (HOST_OUTER, CLIENT_OUTER))
        policy("c", "in", selector, pool, (HOST_OUTER, CLIENT_OUTER))


def opens(pool_address: str, address: str, port: int) -> bool:
    return subprocess.run(
        ["ip", "netns", "exec", "c", "nc", "-z", "-w", "2", "-s", pool_address, address,
         str(port)], capture_output=True).returncode == 0


def main() -> None:
    plan = json.loads(Path(sys.argv[1]).read_text())
    pool, addresses, guest = plan["pool_address"], plan["addresses"], plan["guest"]
    subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/run"], check=True)
    os.makedirs("/run/netns")
    for name in ("c", "g"):
        ip("netns", "add", name)
    ip("link", "add", "v0", "type", "veth", "peer", "name", "v1", "netns", "c")
    ip("link", "add", "v2", "type", "veth", "peer", "name", "v3", "netns", "g")
    ip("addr", "add", f"{HOST_OUTER}/24", "dev", "v0")
    ip("addr", "add", f"{guest['gateway']}/28", "dev", "v2")
    for link in ("v0", "v2", "lo"):
        ip("link", "set", link, "up")
    ip("addr", "add", f"{CLIENT_OUTER}/24", "dev", "v1", netns="c")
    ip("addr", "add", f"{pool}/32", "dev", "lo", netns="c")
    ip("addr", "add", f"{guest['address']}/28", "dev", "v3", netns="g")
    for link in ("v1", "lo"):
        ip("link", "set", link, "up", netns="c")
    for link in ("v3", "lo"):
        ip("link", "set", link, "up", netns="g")
    ip("route", "add", "default", "via", guest["gateway"], netns="g")
    ip("route", "add", f"{pool}/32", "dev", "v0")
    for command in plan.get("address_commands", []):
        subprocess.run(command, check=True)
    if "address_commands" not in plan:
        for address in addresses:
            ip("addr", "add", f"{address}/32", "dev", "lo")
    for address in addresses:
        ip("route", "add", f"{address}/32", "dev", "v1", "src", pool, netns="c")
    ip("route", "add", f"{guest['address']}/32", "via", HOST_OUTER, "dev", "v1", "src", pool,
       netns="c")
    Path("/proc/sys/net/ipv4/ip_forward").write_text("1")
    tunnel(pool, plan["selectors"])
    subprocess.run(["nft", "-f", plan["nft"]], check=True)
    # The guest's ssh daemon, and a port no flow names.
    daemon = subprocess.Popen(["ip", "netns", "exec", "g", sys.executable, "-I", "-c", (
        "import socket, time\nheld = [socket.socket() for _ in (22, 23)]\n"
        f"for sock, port in zip(held, (22, 23)):\n sock.bind(('{guest['address']}', port))\n"
        " sock.listen()\nprint(flush=True)\ntime.sleep(600)")], stdout=subprocess.PIPE)
    assert daemon.stdout.readline(), "the guest's daemon exited"  # it listens once it speaks

    listeners = []
    for address, port in sorted({(c["address"], c["port"]) for c in plan["cases"]
                                 if c["address"] in addresses}):
        listener = socket.socket()
        listener.bind((address, port))
        listener.listen()
        listeners.append(listener)

    env = {**os.environ, "ANSIBLE_LOCAL_TEMP": plan["scratch"], "ANSIBLE_HOME": plan["scratch"]}
    runs = [subprocess.run([plan["ansible_playbook"], plan["playbook"]], env=env,
                           capture_output=True, text=True) for _ in range(2)]
    for run in runs:
        if run.returncode:
            sys.exit(run.stdout + run.stderr)
    changed = int(re.findall(r"changed=(\d+)", runs[1].stdout)[0])
    result = {}
    for case in plan["cases"]:
        if case["through"] == "tunnel":
            result[case["label"]] = opens(pool, case["address"], case["port"])
    # The same address in clear, as a forged one arrives from outside; the host's replies go out
    # in clear too, so a rule that admits it shows as an open connection.
    for netns in (None, "c"):
        ip("xfrm", "policy", "flush", netns=netns)
        ip("xfrm", "state", "flush", netns=netns)
    for case in plan["cases"]:
        if case["through"] == "clear":
            result[case["label"]] = opens(pool, case["address"], case["port"])
    daemon.kill()
    print(json.dumps({"changed": changed, "opened": result}))


main()

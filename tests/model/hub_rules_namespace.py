"""Run inside `unshare --user --map-root-user --net --mount`: the hub's iptables tasks against a
host with a global IPv6 address, a neighbour on its link and listeners on `[::]`, and then the two
writers of its rule files in every order.

`python hub_rules_namespace.py <plan.json>`; the plan holds `ansible_playbook`, `scratch`, `files`,
the playbook `rules` (the firewall's iptables tasks) and `scenarios` (a name and the playbook of
the tasks of the two writers that scenario runs, in order). The rule files are in
`files` instead of `/etc/iptables`, which the playbooks name too, and `netfilter-persistent save`
is a script that does what the Debian package's plugins do (`iptables-save` and `ip6tables-save`
into `rules.v4` and `rules.v6`).
The plan's `migration` is a hub that holds the rules of the old form (one by one, never deleted: a
flow and a scrape source the inputs no longer name, a forward, a ban chain of another writer and its
jump, the fallback door's tagged rule, a container runtime's rules, an IPv6 accept) and the role
run over it, then the same run with no tunnel interface, which must stop before it changes a rule.
Prints JSON: whether the neighbour reached the listeners and resolved the host's link address
before and after the first run, the host's IPv6 policies, the second run's `changed` count, per
scenario the policies the saved files hold and, for the migration, the tables and files after.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

HOST, NEIGHBOUR = "2001:db8:6::1", "2001:db8:6::2"
PORTS = (8006, 111)
FILES = Path()


def sh(*argv: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(argv, check=check, capture_output=True, text=True)


def neighbour(*argv: str, check: bool = True) -> subprocess.CompletedProcess:
    return sh("ip", "netns", "exec", "c", *argv, check=check)


def reaches(port: int) -> bool:
    return neighbour(sys.executable, "-I", "-c", (
        "import socket\ns = socket.socket(socket.AF_INET6)\ns.settimeout(2)\n"
        f"s.connect(('{HOST}', {port}))"), check=False).returncode == 0


def env(plan: dict) -> dict:
    return {**os.environ, "ANSIBLE_LOCAL_TEMP": plan["scratch"], "ANSIBLE_HOME": plan["scratch"]}


def play(plan: dict, name: str) -> str:
    run = subprocess.run([plan["ansible_playbook"], plan[name]], env=env(plan),
                         capture_output=True, text=True)
    if run.returncode:
        sys.exit(run.stdout + run.stderr)
    return run.stdout


def reset() -> None:
    """A host with nothing: every chain empty and accepting, the files gone."""
    for tool in ("iptables", "ip6tables"):
        for chain in ("INPUT", "FORWARD"):
            sh(tool, "-P", chain, "ACCEPT")
        sh(tool, "-F")
        sh(tool, "-X")
    sh("iptables", "-t", "nat", "-F")
    for name in ("rules.v4", "rules.v6"):
        (FILES / name).unlink(missing_ok=True)


def held() -> dict[str, list[str]]:
    """The chain policies of each saved file."""
    return {name: sorted(re.findall(r"^:(\w+) DROP", (FILES / name).read_text(), re.M)
                         if (FILES / name).exists() else [])
            for name in ("rules.v4", "rules.v6")}


# The filter tables as the role left them before it owned chains of its own: one rule per run of a
# task, none ever deleted.
OLD_FORM = [
    ("iptables", "-A", "INPUT", "-s", "203.0.113.0/26", "-d", "192.0.2.1", "-p", "tcp",
     "--dport", "22", "-m", "policy", "--dir", "in", "--pol", "ipsec", "--mode", "tunnel",
     "-m", "comment", "--comment", "a-flow-the-model-dropped", "-j", "ACCEPT"),
    ("iptables", "-I", "INPUT", "1", "-p", "tcp", "--dport", "9100", "-s", "198.51.100.7",
     "-j", "ACCEPT"),
    ("iptables", "-A", "FORWARD", "-s", "10.99.0.0/24", "-d", "192.0.2.9", "-j", "ACCEPT"),
    ("iptables", "-N", "f2b-sshd"),
    ("iptables", "-I", "INPUT", "1", "-p", "tcp", "--dport", "22", "-j", "f2b-sshd"),
    ("iptables", "-I", "INPUT", "1", "-p", "tcp", "--dport", "22", "-m", "comment",
     "--comment", "fundament-wg-fallback", "-j", "ACCEPT"),
    ("iptables", "-A", "FORWARD", "-i", "docker0", "-o", "docker0", "-j", "ACCEPT"),
    ("ip6tables", "-A", "INPUT", "-p", "tcp", "--dport", "80", "-j", "ACCEPT"),
]


def tables() -> dict[str, str]:
    return {tool: "\n".join(line for line in sh(f"{tool}-save", "-t", "filter").stdout.splitlines()
                            if not line.startswith("#"))
            for tool in ("iptables", "ip6tables")}


def migrate(plan: dict) -> dict:
    """The role over the old form: twice (the second run changes nothing), and refused where the
    input holds no ssh accept, with the tables as they were."""
    reset()
    for argv in OLD_FORM:
        sh(*argv)
    play(plan, "migrate")
    changed = int(re.findall(r"changed=(\d+)", play(plan, "migrate"))[0])
    after, files = tables(), {name: (FILES / name).read_text() for name in ("rules.v4", "rules.v6")}
    reset()
    for argv in OLD_FORM:
        sh(*argv)
    before = tables()
    refused = subprocess.run([plan["ansible_playbook"], plan["refused"]], env=env(plan),
                             capture_output=True, text=True)
    return {"after": after, "files": files, "second_run_changed": changed,
            "refused": refused.returncode != 0, "refusal": refused.stdout + refused.stderr,
            "refused_left_the_tables": tables() == before}


def main() -> None:
    plan = json.loads(Path(sys.argv[1]).read_text())
    sh("mount", "-t", "tmpfs", "tmpfs", "/run")
    global FILES
    FILES = Path(plan["files"])
    FILES.mkdir()
    bin_dir = Path(plan["scratch"]) / "bin"
    bin_dir.mkdir()
    (bin_dir / "netfilter-persistent").write_text(
        f"#!/bin/sh\niptables-save > {FILES}/rules.v4\nip6tables-save > {FILES}/rules.v6\n")
    (bin_dir / "netfilter-persistent").chmod(0o755)
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    os.makedirs("/run/netns")
    sh("ip", "netns", "add", "c")
    sh("ip", "link", "add", "v0", "type", "veth", "peer", "name", "v1", "netns", "c")
    sh("ip", "addr", "add", f"{HOST}/64", "dev", "v0", "nodad")
    neighbour("ip", "addr", "add", f"{NEIGHBOUR}/64", "dev", "v1", "nodad")
    sh("ip", "link", "set", "v0", "up")
    sh("ip", "link", "set", "lo", "up")
    neighbour("ip", "link", "set", "v1", "up")
    listeners = []
    for port in PORTS:
        sock = socket.socket(socket.AF_INET6)
        sock.bind(("::", port))
        sock.listen()
        listeners.append(sock)
    # The link carries traffic once the carrier is up and the addresses are no longer tentative.
    for _ in range(20):
        if neighbour("ping", "-6", "-c", "1", "-W", "1", HOST, check=False).returncode == 0:
            break
        time.sleep(0.25)
    before = [reaches(port) for port in PORTS]

    play(plan, "rules")
    changed = int(re.findall(r"changed=(\d+)", play(plan, "rules"))[0])
    # The neighbour forgets the host's link address, then asks again with the policy standing: its
    # solicitation must be admitted, else the entry is FAILED or INCOMPLETE.
    neighbour("ip", "-6", "neigh", "flush", "dev", "v1")
    after = [reaches(port) for port in PORTS]
    table = neighbour("ip", "-6", "neigh", "show", "to", HOST).stdout
    policies = {chain: re.search(rf"-P {chain} (\w+)", sh("ip6tables", "-S", chain).stdout).group(1)
                for chain in ("INPUT", "FORWARD")}

    saved = {}
    for scenario in plan["scenarios"]:
        reset()
        subprocess.run([plan["ansible_playbook"], scenario["playbook"]], env=env(plan), check=True,
                       capture_output=True, text=True)
        saved[scenario["name"]] = held()
    print(json.dumps({
        "reached_before": before, "reached_after": after,
        "neighbour_resolved": bool(re.search(r"lladdr \S+", table)), "policies": policies,
        "changed": changed, "saved": saved, "migration": migrate(plan)}))


main()

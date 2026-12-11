"""Run inside `unshare --user --map-current-user --keep-caps --net`: the controller's namespace,
with one for the gateway, one for the guest on its bridge and one for its WireGuard spoke
(veth pairs stand in for the bridge and the tunnel).

`python gateway_way_namespace.py <plan.json>`. Each host runs sshd as the user of the test and
filters tcp 22 by the model's rules for it; the gateway also admits it on its public address,
the door that is open while its responder is down. The pool does not exist: its address on the
gateway answers nobody until the second half gives the controller one. The one change to the
projection is the login name, since nothing here may log in as root. Prints JSON.
"""

from __future__ import annotations

import dataclasses
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from fundament_cli.converge import cli, ssh, ways
from fundament_cli.converge.ansible_cfg import SSH_CONFIG
from fundament_model import load_site
from fundament_model.inventory import inventory

ME = pwd.getpwuid(os.getuid()).pw_name
HOSTS = ("gw", "guest", "spoke")
PUBLIC = {"vpn.example.net": ["198.18.0.2"], "relay.example.net": ["198.18.1.2"]}


def run(*argv: str, **kw) -> subprocess.CompletedProcess:
    done = subprocess.run(argv, capture_output=True, text=True, **kw)
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(argv)}: {done.stderr}")
    return done


class Namespace:
    """A second network namespace, held open by a process in it."""

    def __init__(self) -> None:
        # `exec`: killing the holder must leave nothing that keeps the caller's pipes open.
        self.holder = subprocess.Popen(
            ["unshare", "--net", "sh", "-c", "echo; exec sleep 600 >/dev/null"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.holder.stdout.readline()  # the namespace exists once the shell speaks

    def __call__(self, *argv: str, **kw) -> subprocess.CompletedProcess:
        return run("nsenter", "-t", str(self.holder.pid), "-n", "--preserve-credentials",
                   *argv, **kw)


def link(here: str, address: str, there: Namespace, name: str, peer: str) -> None:
    run("ip", "link", "add", here, "type", "veth", "peer", "name", name)
    run("ip", "link", "set", name, "netns", str(there.holder.pid))
    run("ip", "addr", "add", address, "dev", here)
    run("ip", "link", "set", here, "up")
    there("ip", "addr", "add", peer, "dev", name)
    there("ip", "link", "set", name, "up")


def inner_link(a: Namespace, a_name: str, address: str, b: Namespace, b_name: str,
               peer: str) -> None:
    a("ip", "link", "add", a_name, "type", "veth", "peer", "name", b_name)
    a("ip", "link", "set", b_name, "netns", str(b.holder.pid))
    for ns, name, held in ((a, a_name, address), (b, b_name, peer)):
        ns("ip", "addr", "add", held, "dev", name)
        ns("ip", "link", "set", name, "up")


def firewall(ns: Namespace, rules: list[dict], door: str | None = None,
             tunnel_only: tuple[str, str] | None = None) -> None:
    """Default drop; the model's rules for tcp 22 in order; the door; nothing forwarded."""
    lines = ["flush ruleset", "table inet t {",
             " chain forward { type filter hook forward priority 0; policy drop; }",
             " chain input { type filter hook input priority 0; policy drop;",
             "  iif lo accept", "  ct state established,related accept"]
    if door is not None:
        lines.append(f"  ip daddr {door} tcp dport 22 accept")
    if tunnel_only is not None:  # (pool, address): reached out of a tunnel of the pool alone
        pool, address = tunnel_only
        lines.append(f"  ip saddr != {pool} ip daddr {address} tcp dport 22 drop")
    for rule in rules:
        match = f"ip saddr {{ {', '.join(rule['sources'])} }} " if rule["sources"] else ""
        if rule["destinations"]:
            match += f"ip daddr {{ {', '.join(rule['destinations'])} }} "
        verdict = "accept" if rule["action"] == "allow" else "drop"
        lines.append(f"  {match}tcp dport 22 {verdict}")
    lines += [" }", "}"]
    ns("nft", "-f", "-", input="\n".join(lines) + "\n")


def keygen(path: Path) -> str:
    run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path))
    return path.with_name(path.name + ".pub").read_text()


def sshd(program: str, ns: Namespace, work: Path, host: str,
         authorized: Path) -> tuple[str, subprocess.Popen]:
    """The host's own sshd and key, listening; the key's public line and the daemon."""
    public = keygen(work / f"{host}-key")
    config = work / f"{host}-sshd_config"
    config.write_text(f"HostKey {work / f'{host}-key'}\nAuthorizedKeysFile {authorized}\n"
                      "PidFile none\nUsePAM no\nStrictModes no\nPasswordAuthentication no\n"
                      "AllowTcpForwarding local\n")
    # In the foreground: a daemonised sshd returns before it listens, this one says when it does.
    daemon = subprocess.Popen(
        ["nsenter", "-t", str(ns.holder.pid), "-n", "--preserve-credentials", program, "-D",
         "-e", "-f", str(config)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    said = []
    for line in daemon.stderr:
        said.append(line)
        if line.startswith(b"Server listening on 0.0.0.0 "):
            break
    else:
        raise SystemExit(f"{host}: sshd exited: {b''.join(said).decode(errors='replace')}")
    threading.Thread(target=daemon.stderr.read, daemon=True).start()  # a full pipe would stop it
    return public, daemon


def main(plan: dict) -> dict:
    program = shutil.which("sshd", path=plan["path"])
    # Short: a Unix socket's path has a hundred bytes.
    with tempfile.TemporaryDirectory(prefix="fw") as tmp:
        work = Path(tmp)
        addresses = plan["addresses"]
        run("ip", "link", "set", "lo", "up")
        gw, guest, spoke = Namespace(), Namespace(), Namespace()
        for ns in (gw, guest, spoke):
            ns("ip", "link", "set", "lo", "up")
        # The controller's public side: to the gateway and to the spoke.
        link("c-gw", "198.18.0.1/30", gw, "public", "198.18.0.2/30")
        link("c-spoke", "198.18.1.1/30", spoke, "public", "198.18.1.2/30")
        inner_link(gw, "bridge", f"{plan['gateway']['guest']}/28", guest, "eth0",
                   f"{addresses['guest']}/28")
        inner_link(gw, "star", f"{plan['gateway']['spoke']}/28", spoke, "wg0",
                   f"{addresses['spoke']}/28")
        gw("ip", "addr", "add", f"{addresses['gw']}/32", "dev", "lo")
        # The controller has no way into the pool but to send it toward the gateway, where
        # nothing answers: as a Mac off the VPN does with a private address.
        run("ip", "route", "add", f"{addresses['gw']}/32", "via", "198.18.0.2")
        firewall(gw, plan["rules"]["gw"], door="198.18.0.2",
                 tunnel_only=("192.0.2.128/27", addresses["gw"]))
        firewall(guest, plan["rules"]["guest"])
        firewall(spoke, plan["rules"]["spoke"])

        authorized = work / "authorized_keys"
        authorized.write_text(keygen(work / "automation"))
        authorized.chmod(0o600)
        started = {h: sshd(program, ns, work, h, authorized)
                   for h, ns in zip(HOSTS, (gw, guest, spoke), strict=True)}
        public = {h: key for h, (key, _) in started.items()}

        site_dir = Path(plan["site"])
        automation = site_dir / "public/site/automation-key.pub"
        automation.parent.mkdir(parents=True, exist_ok=True)
        automation.write_text(authorized.read_text())
        directory = work / "run"
        directory.mkdir(mode=0o700)
        ssh.socket_dir = lambda run_dir: work  # not the caller's home
        ways.CONNECT_SECONDS = 2
        tools = ssh.resolve_tools(plan["path"])
        agent = subprocess.Popen([tools["ssh-agent"], "-D", "-a", str(work / "a")],
                                 stdout=subprocess.PIPE)
        try:
            assert agent.stdout.readline(), "ssh-agent exited"  # printed once it listens
            env = {**os.environ, "SSH_AUTH_SOCK": str(work / "a"), "SHELL": "/bin/sh"}
            os.environ.update(env)
            run(tools["ssh-add"], "-q", str(work / "automation"))

            projected = inventory(load_site(site_dir))
            hosts = {h: dict(v) for h, v in projected.hosts.items()}
            for variables in hosts.values():
                if "ansible_user" in variables:
                    variables["ansible_user"] = ME
                for key in ("fundament_jump", "fundament_behind"):
                    if key in variables:
                        variables[key] = {**variables[key], "user": ME}
            inv = dataclasses.replace(projected, hosts={h: hosts[h] for h in HOSTS})
            halves = {h: ssh.strict_lines(h, public[h]) for h in HOSTS}

            def take(known: dict, targets: list[str]) -> dict:
                lines = [line for found in known.values() for line in found]
                (directory / ssh.SEED_HOSTS).write_text("".join(f"{x}\n" for x in lines))
                (directory / ssh.KNOWN_HOSTS).write_text("")
                modes = {h: ssh.HALF for h in known}
                chosen, taken, said = ways.choose(
                    inv, cli.contacted(inv, targets), known=ssh.known_prints(known, {}), at={},
                    probe=ways.prober(directory, tools, site_dir, modes),
                    resolver=lambda name: PUBLIC.get(name, []))
                (directory / SSH_CONFIG).write_text(
                    ssh.ssh_config(directory, chosen, site_dir, tools["ssh"], modes))
                reached = {}
                for host in targets:
                    done = subprocess.run(
                        [tools["ssh"], "-F", str(directory / SSH_CONFIG), "-l", ME,
                         "-o", "ConnectTimeout=5", chosen.hosts[host]["ansible_host"],
                         "echo $SSH_CONNECTION"], capture_output=True, text=True, env=env,
                        timeout=60)
                    words = done.stdout.split()
                    reached[host] = [words[0], words[2]] if done.returncode == 0 else done.stderr
                return {"ways": taken, "reached": reached, "lines": [w.line for w in said]}

            out = {"down": take(halves, list(HOSTS))}
            out["first"] = take({}, ["gw"])
            # The responder runs and the controller holds an address of the pool.
            run("ip", "addr", "add", "192.0.2.140/32", "dev", "lo")
            run("ip", "route", "replace", f"{addresses['gw']}/32", "via", "198.18.0.2",
                "src", "192.0.2.140")
            gw("ip", "route", "add", "192.0.2.140/32", "via", "198.18.0.1")
            out["up"] = take(halves, ["gw"])
            return out
        finally:
            agent.terminate()
            agent.wait()
            for _, daemon in started.values():
                daemon.terminate()
                daemon.wait()
            for ns in (gw, guest, spoke):
                ns.holder.kill()


if __name__ == "__main__":
    print(json.dumps(main(json.loads(Path(sys.argv[1]).read_text()))))

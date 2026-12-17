#!/usr/bin/env python3
"""Show on a Proxmox node that a fenced guest's file does what the model says, and that nothing
else is fenced. Changes nothing on the node: it reads the files and counters and makes a few
connection attempts from inside the guest. One log; about 30 minutes with the preparation.

Run as root on the node whose datacenter stage ran (`proxmox_firewall_enable: datacenter` or
`node`, the node's own datacenter firewall on), once, at the release candidate, with this file and
`handlib.py` copied to the same directory on the node, in a guest-fenced site's converge:

    python3 guest_fence.py

The script finds the guest itself: the first running guest of this node whose
`/etc/pve/firewall/<vmid>.fw` starts with the product's first line and has `enable: 1`; with
`--vmid N` it takes that one. It needs the guest to be a container (`pct exec`) or a VM with the
guest agent (`qm guest exec`), and bash and `timeout` inside. The last line printed is the log's
path (default /var/log/fundament); send that one file back.

What each line of the log is: `measured:` is read from the node or seen from the guest;
`modelled:` is what the design takes from Proxmox's documentation and this run confirms or
refutes (pve-firewall's guest options and OUT row syntax, whether the classic backend applies
the file to a container's veth as to a VM's tap, the chain and the counters the checks read,
the order of the DROP of the site's prefixes before the internet allow inside one file).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import sys
from pathlib import Path

from handlib import Hand, Stop, refuse_agent

NAME = "guest-fence"
FIREWALL = Path("/etc/pve/firewall")
LOCAL = Path("/etc/pve/local")
FIRST = re.compile(r"# fundament\.virt\.proxmox_firewall ")
# Benchmarking range of RFC 2544: no site and no flow names it, so only the policy meets it.
UNNAMED = "198.18.0.1"
UNNAMED_PORT = "9"
TOOLS = ("pve-firewall", "iptables", "ip6tables", "iptables-save")


def parse_file(text: str) -> tuple[dict[str, str], list[dict[str, str]]]:
    """The [OPTIONS] of a guest file and its OUT rows as dicts (action, flow, -source, ...)."""
    options: dict[str, str] = {}
    rows: list[dict[str, str]] = []
    section = ""
    for raw in text.splitlines():
        line = raw.split(" # ")[0].strip() if raw.startswith("OUT ") else raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("["):
            section = line.strip("[]").upper()
        elif section == "OPTIONS" and ":" in line:
            key, _, value = line.partition(":")
            options[key.strip()] = value.strip()
        elif section == "RULES" and line.startswith("OUT "):
            words = line.split()
            row = {"action": words[1], "flow": raw.partition(" # flow ")[2].strip()}
            row.update(dict(zip(words[2::2], words[3::2], strict=False)))
            rows.append(row)
        elif section == "RULES" and line.split()[0] in ("IN", "|IN"):
            rows.append({"action": "IN"})
    return options, rows


def guest_files(vmid: str | None) -> list[Path]:
    found = sorted(FIREWALL.glob("[0-9]*.fw"), key=lambda p: int(p.stem))
    mine = [p for p in found if FIRST.match(p.read_text())
            and re.search(r"^enable:\s*1\s*$", p.read_text(), re.M)]
    return [p for p in mine if vmid is None or p.stem == vmid]


def guest_conf(vmid: str) -> tuple[str, Path] | None:
    for kind, directory in (("lxc", "lxc"), ("vm", "qemu-server")):
        conf = LOCAL / directory / f"{vmid}.conf"
        if conf.exists():
            return kind, conf
    return None


def inside(hand: Hand, kind: str, vmid: str, command: str, timeout: int = 20) -> int:
    """The exit code of `command` (a bash line) run inside the guest; 124: it timed out."""
    if kind == "lxc":
        return hand.run(["pct", "exec", vmid, "--", "timeout", "5", "bash", "-c", command],
                        timeout=timeout).returncode
    done = hand.run(["qm", "guest", "exec", vmid, "--timeout", str(timeout), "--", "timeout", "5",
                     "bash", "-c", command], timeout=timeout + 10)
    try:
        return int(json.loads(done.stdout).get("exitcode", 1))
    except (ValueError, TypeError):
        raise Stop(f"qm guest exec of {vmid} gave no exit code: is the guest agent running?") \
            from None


def attempt(hand: Hand, kind: str, vmid: str, dest: str, port: str) -> int:
    return inside(hand, kind, vmid, f"exec 3<>/dev/tcp/{dest}/{port}")


def chain_of(hand: Hand, vmid: str) -> tuple[str, str]:
    """The guest's OUT chain in the filter table and where it was found: veth for a container,
    tap for a VM (modelled)."""
    table = hand.out(["iptables-save", "-t", "filter"], show=False)
    names = re.findall(rf"^:((?:veth|tap){vmid}i\d+-OUT) ", table, re.M)
    hand.expect(bool(names), f"modelled: a chain <veth|tap>{vmid}i<n>-OUT exists once the guest "
                "file and the NIC flag are live", f"chains found: {names or 'none'}",
                "the flag or the file is not applied: read `pve-firewall status` and "
                "`pve-firewall compile`")
    return names[0], table


def counters(hand: Hand, chain: str) -> list[dict[str, str]]:
    """The rows of `iptables -L CHAIN -v -n -x`: number, packets, target, protocol, destination,
    and the rest of the line."""
    rows = []
    for line in hand.out(["iptables", "-L", chain, "-v", "-n", "-x", "--line-numbers"],
                         show=False).splitlines():
        words = line.split()
        if len(words) >= 9 and words[0].isdigit():
            rows.append({"num": words[0], "pkts": words[1], "target": words[3], "prot": words[4],
                         "dest": words[9] if len(words) > 9 else "", "rest": " ".join(words[10:])})
    return rows


def pkts(hand: Hand, chain: str, match) -> int:
    rows = [r for r in counters(hand, chain) if match(r)]
    if not rows:
        raise Stop(f"no rule of {chain} that the check reads: modelled chain layout differs",
                   f"the chain, as the log shows it: iptables -L {chain} -v -n -x")
    return sum(int(r["pkts"]) for r in rows)


def body(hand: Hand, a: argparse.Namespace) -> None:
    hand.begin("preconditions", "root, tools, the datacenter firewall, one fenced guest")
    hand.expect(os.geteuid() == 0, "measured: running as root", "run it as root on the node")
    missing = [t for t in TOOLS if not shutil.which(t)]
    hand.expect(not missing, "measured: the tools are there", f"missing: {missing}",
                "run it on a Proxmox node")
    status = hand.out(["pve-firewall", "status"])
    hand.expect(status.startswith("Status: enabled"),
                "measured: pve-firewall's datacenter firewall is on", status,
                "the node's datacenter stage has to have run first (doc/virt.md#the-guest-fence)")
    files = guest_files(a.vmid)
    hand.expect(bool(files), "measured: a guest file of the product's with enable 1 exists",
                f"none for {a.vmid or 'any guest'} in {FIREWALL}",
                "converge the node after the guest states `outbound: fenced`")
    vmid, text = files[0].stem, files[0].read_text()
    found = guest_conf(vmid)
    hand.expect(found is not None, f"measured: guest {vmid} is on this node",
                f"no {vmid}.conf under {LOCAL}")
    kind, conf = found
    hand.say(f"guest {vmid}: a {'container' if kind == 'lxc' else 'VM'}, {conf}")
    cmd = ["pct", "status", vmid] if kind == "lxc" else ["qm", "status", vmid]
    hand.expect("running" in hand.out(cmd), f"measured: guest {vmid} runs",
                "start it, then run again")

    hand.begin("file", f"{files[0]} as the product writes it")
    options, rows = parse_file(text)
    hand.expect(options.get("enable") == "1" and options.get("policy_out") == "DROP"
                and options.get("policy_in") == "ACCEPT",
                "measured: enable 1, policy_in ACCEPT, policy_out DROP", str(options))
    hand.expect(not [r for r in rows if r["action"] == "IN"],
                "measured: no IN row, inbound stays in the guest")
    out = [r for r in rows if r["action"] != "IN"]
    hand.expect(bool(out), "measured: the file has OUT rows", "a fenced guest states none")
    done = hand.run(["pve-firewall", "compile"], show=False)
    hand.expect(done.returncode == 0 and not done.stderr.strip(),
                "modelled: pve-firewall compiles the file with no warning (OUT row syntax, the "
                "options of a guest file)",
                (done.stderr or f"exit {done.returncode}").strip()[:400])

    hand.begin("flags", "the NIC flag and the files agree")
    nets = re.findall(r"^net\d+:.*$", conf.read_text().split("\n[")[0], re.M)
    hand.expect(bool(nets) and all("firewall=1" in n for n in nets),
                f"measured: every NIC of guest {vmid} carries firewall=1", "; ".join(nets))
    unfenced = []
    for directory in ("lxc", "qemu-server"):
        for other in sorted((LOCAL / directory).glob("[0-9]*.conf")):
            if re.search(r"^net\d+:.*firewall=1", other.read_text().split("\n[")[0], re.M):
                mine = FIREWALL / f"{other.stem}.fw"
                if not (mine.exists() and FIRST.match(mine.read_text())):
                    unfenced.append(other.stem)
    hand.expect(not unfenced, "measured: no NIC carries the flag without a guest file of the "
                "product's", f"guests: {unfenced}")

    hand.begin("chain", "the rules the node built from the file")
    chain, table = chain_of(hand, vmid)
    body_text = "\n".join(line for line in table.splitlines() if line.startswith(f"-A {chain} "))
    hand.say(body_text)
    accepts = [r for r in out if r["action"] == "ACCEPT" and r.get("-dest")
               and ":" not in r["-dest"]]
    lost = [d for r in accepts for d in r["-dest"].split(",") if d not in body_text]
    hand.expect(not lost, "modelled: every v4 destination of an ACCEPT row is a rule of the "
                "chain", f"not in the chain: {lost[:5]}")
    ends = (body_text.splitlines() or [""])[-1]
    hand.expect("-j DROP" in ends, "modelled: the chain ends in DROP (policy_out)", ends)

    hand.begin("allowed", "a destination the file admits is not dropped")
    pick = next(((r["-dest"].split(",")[0].split("/")[0], r["-dport"]) for r in accepts
                 if r.get("-p") == "tcp" and r.get("-dport", "").isdigit()
                 and r["-dest"].endswith("/32")), None)
    if pick is None:
        hand.say("the file has no tcp row with a /32 destination and one port; skipped")
    else:
        code = attempt(hand, kind, vmid, *pick)
        hand.expect(code != 124, f"measured: {pick[0]}:{pick[1]} answers or refuses at once, it "
                    "does not time out", f"exit {code}")

    hand.begin("dropped", "a destination no row admits meets the policy")
    open_ = [r for r in out if r["action"] == "ACCEPT" and not r.get("-dest")
             and r.get("-p", "tcp") == "tcp" and not r.get("-dport")]
    if open_ or any(r["action"] == "ACCEPT" and not r.get("-dest") and not r.get("-p")
                    for r in out):
        hand.say("the file admits every port to the internet; this check is not made")
    else:
        last = lambda r: r["target"] == "DROP" and not r["rest"]  # noqa: E731
        before = pkts(hand, chain, last)
        code = attempt(hand, kind, vmid, UNNAMED, UNNAMED_PORT)
        after = pkts(hand, chain, last)
        hand.expect(code != 0 and after > before,
                    f"modelled: the connection to {UNNAMED}:{UNNAMED_PORT} fails and the policy "
                    "DROP's counter rises", f"exit {code}, counter {before} to {after}")

    hand.begin("site prefixes", "an internet allow does not admit a site host")
    drops = [r for r in out if r["action"] == "DROP" and r.get("-dest") and r.get("-dport")
             and ":" not in r["-dest"]]
    if not drops:
        hand.say("the file has no DROP of the site's prefixes (no flow to the internet); skipped")
    else:
        row = drops[0]
        prefix = ipaddress.ip_network(row["-dest"].split(",")[0])
        named = {d for r in accepts for d in r["-dest"].split(",")}
        target = next((str(h) for h in prefix.hosts()
                       if f"{h}/32" not in named and str(h) != str(h).rsplit(".", 1)[0] + ".0"),
                      None)
        if target is None:
            hand.say(f"every address of {prefix} is named by an ACCEPT row; skipped")
        else:
            drop = lambda r: (r["target"] == "DROP" and r["dest"] == str(prefix)  # noqa: E731
                              and f"dpt:{row['-dport']}" in r["rest"])
            before = pkts(hand, chain, drop)
            attempt(hand, kind, vmid, target, row["-dport"])
            after = pkts(hand, chain, drop)
            hand.expect(after > before, f"modelled: {target}:{row['-dport']} meets the DROP of "
                        f"{prefix}, ahead of the internet allow", f"counter {before} to {after}",
                        "the order of the DROP and the allow inside one guest file is not as "
                        "designed")
    hand.say("\nnothing was changed on the node")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--vmid", help="the guest to check, default the first fenced one")
    parser.add_argument("--log-dir", type=Path, default=Path("/var/log/fundament"))
    a = parser.parse_args()
    refuse_agent()
    hand = Hand(NAME, a.log_dir)
    hand.header({"reads": "guest files, NIC flags, chains, counters; changes nothing"})
    return hand.main(lambda: body(hand, a))


if __name__ == "__main__":
    sys.exit(main())

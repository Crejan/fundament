#!/usr/bin/env python3
"""The try of the throwaway host key on one real instance of the provider (doc/cloud.md, "A host
born with a key of the controller's own"). It orders ONE instance and deletes it again.

Run in the controller account, on the Mac, in the site's directory (the one that holds site.yml,
on its main branch, clean):

    python3 tools/probe/verda_first_contact.py --host <the host's model name> [--dry-run]

The host is a cloud VM of the site that the model marks `presence: ephemeral` and places at the
provider (a golden-image builder is one). Billable: the check run names the order and this script
asks once before it makes it. It then shows, step by step, that the instance's first contact
presents exactly the key the controller made for it, that another key is refused, what the
instance keeps of the startup script and the key, that the first converge installs the host's own
key and that the carried line of the throwaway key is gone after it; it reads back what the API
says of the script, and it DELETES the instance on every way out, saying so in its last lines with
the instance's id. It prints no private key (it never holds one). One log under
~/Library/Logs/fundament/, which names addresses and fingerprints, never a key or a token.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from handlib import (
    LOG_DIR,
    Hand,
    Stop,
    own_path,
    passwd_home,
    refuse_agent,
    system_path_option,
)

NAME = "verda-first-contact"
RUNNING = re.compile(r"is (\w+) at (\d{1,3}(?:\.\d{1,3}){3}) \(id ([^)\s]+)\)")
CARRIED = "the line carried for it"
HALF = "its public half"
POLLS, PAUSE = 12, 30
# What the instance may still hold: the script's own delimiter, and a private key anywhere but
# where sshd keeps its host keys. Read-only, on the instance's own disk.
COPIES = (
    "find / -xdev \\( -path /proc -o -path /sys -o -path /dev \\) -prune -o -type f -size -512k "
    "-exec grep -lF THROWAWAY_KEY_END {} + 2>/dev/null; "
    "echo '--- private keys outside /etc/ssh'; "
    "find / -xdev \\( -path /proc -o -path /sys -o -path /dev -o -path /etc/ssh \\) -prune -o "
    "-type f -size -512k -exec grep -lF 'BEGIN OPENSSH PRIVATE KEY' {} + 2>/dev/null; "
    "echo '--- done'"
)


class Try:
    def __init__(self, hand: Hand, args: argparse.Namespace):
        self.hand = hand
        self.a = args
        self.fundament = args.fundament
        self.site = ["--site", str(args.site)] if args.site else []
        self.address = ""
        self.instance = ""
        self.ordered = False
        self.throwaway = ""
        self.work = Path(tempfile.mkdtemp(prefix="verda-first-contact."))
        os.chmod(self.work, 0o700)
        hand.on_exit(lambda: shutil.rmtree(self.work, ignore_errors=True),
                     f"the private directory {self.work} is removed")

    def fund(self, *argv: str) -> list[str]:
        return [self.fundament, *argv]

    def play(self, play: str, *flags: str, stream: bool = False) -> tuple[int, str]:
        argv = self.fund("play", *self.site, f"cloud.{play}", "-e", f"host={self.a.host}", *flags)
        if stream:
            code = self.hand.stream(argv)
            return code, "\n".join(self.hand.streamed)
        done = self.hand.run(argv, timeout=900)
        return done.returncode, done.stdout + done.stderr

    def converge(self, *flags: str) -> tuple[int, str]:
        argv = self.fund("converge", *self.site, "--limit", self.a.host, "--no-hubs", "--tags",
                         "access", "--at", f"{self.a.host}={self.address}", *flags)
        done = self.hand.run(argv, timeout=900)
        return done.returncode, done.stdout + done.stderr

    # -- before anything is ordered ----------------------------------------------------

    def preconditions(self) -> None:
        hand = self.hand
        hand.begin("preconditions")
        hand.found([self.fundament, "ssh", "ssh-keygen", "ssh-keyscan"])
        for program in (self.fundament, "ssh", "ssh-keygen", "ssh-keyscan"):
            hand.expect(shutil.which(program) is not None, f"{program} is on this account's PATH")
        done = hand.run(self.fund("query", *self.site, "host", self.a.host))
        hand.expect(done.returncode == 0, f"{self.a.host} is a host of the site", done.stderr)

    def check_run(self) -> None:
        hand = self.hand
        hand.begin("the check run", "what would be ordered; nothing is ordered")
        code, text = self.play("provision", "--check")
        hand.expect(code == 0, "the check run of the provision ends well", f"exit {code}")
        hand.expect("has no instance and nothing is ordered" in text,
                    f"no instance named like {self.a.host} exists at the provider (a run on "
                    "one that exists would delete it at the end)")
        hand.expect("born with a host key the controller makes" in text,
                    f"the model marks {self.a.host} short-lived at the provider",
                    "its check run does not say the instance is born with a throwaway key",
                    "the host needs `presence: ephemeral` (its own or its class's), and this "
                    "controller's fundament must carry the change that makes the throwaway key "
                    "(`make install` from a checkout that holds it)")

    def cost(self) -> bool:
        hand = self.hand
        hand.begin("the order", "one billable instance")
        hand.say("This run orders ONE instance of the type and location the check run named "
                 "above, spot where it says spot, with the OS volume it names. It is billed by "
                 "the provider from the order until the instance and its volumes are deleted, "
                 "which this script does on every way out; the run takes about 10 to 20 "
                 "minutes. The first converge generates the host's key slot in the store when "
                 "it has none (a commit of the store) and writes its public half into the "
                 "site's public/ files, which stay uncommitted for you to commit or drop.")
        if hand.dry_run:
            hand.would("order the instance")
            hand.note = "dry run: nothing was ordered"
            return False
        if hand.ask("Type order to order the instance; anything else stops.") != "order":
            raise Stop("not confirmed: nothing was ordered")
        return True

    # -- the instance ------------------------------------------------------------------

    def delete(self) -> None:
        """Every way out: the instance and its volumes are deleted, and gone is checked."""
        hand = self.hand
        if not self.ordered:
            return
        code, _ = self.play("delete_cloud_vm")
        _, text = self.play("provision", "--check")
        gone = code == 0 and "has no instance and nothing is ordered" in text
        hand.say(f"instance {self.instance or '(id not read)'} of {self.a.host}: "
                 + ("deleted with its volumes, and the provider holds none named like it now"
                    if gone else "NOT CONFIRMED DELETED: delete it and its volumes in the "
                                 "provider's console now"))
        if not gone:
            raise Stop(f"instance {self.instance} is not confirmed deleted",
                       "delete it and its volumes in the provider's console")
        self.ordered = False

    def order(self) -> None:
        hand = self.hand
        hand.begin("order", "the provision, billable from here")
        # Registered before the order: a failure after the provider took it still deletes.
        hand.on_exit(self.delete, "the instance is deleted")
        self.ordered = True
        code, text = self.play("provision", stream=True)
        found = RUNNING.search(text)
        if found:
            self.address, self.instance = found.group(2), found.group(3)
        hand.expect(code == 0 and found is not None, "the instance is running with an address",
                    f"exit {code}", "the instance, if there is one, is deleted below")
        hand.say(f"instance {self.instance} at {self.address}")
        hand.expect("PRIVATE KEY" not in text and "THROWAWAY_KEY_END" not in text,
                    "the provision's output holds neither the script nor the private key")
        scripts = re.findall(r"startup script[^\n]*", text, re.I)
        hand.say("what the provision read back of the instance's script: "
                 + ("; ".join(scripts) if scripts else "nothing said"))

    def first_contact(self) -> None:
        hand = self.hand
        hand.begin("first contact", "the converge's own probe, strict on the carried line")
        refused = 0
        for n in range(1, POLLS + 1):
            code, text = self.converge("--check")
            if CARRIED in text and code != 3:
                hand.say(f"attempt {n}: the instance presents the line carried for it, the key "
                         "the controller made; sshd answered with another key before it "
                         f"{refused} time(s)")
                hand.say("open point, read on this instance: " + (
                    "the startup script had run by the time sshd first answered here"
                    if refused == 0 else
                    "sshd answered with another key before the script had run; the script "
                    "replaced it and restarted sshd"))
                return
            if "neither its public half nor the line carried" in text or code == 3:
                refused += 1
                hand.say(f"attempt {n}: another key is presented, refused before any play; "
                         f"again in {PAUSE} s (the script may not have run yet)")
                time.sleep(PAUSE)
                continue
            raise Stop("the converge's check run ends in something else than a host-key "
                       f"answer (exit {code})")
        raise Stop(f"the instance never presented the carried key in {POLLS} attempts",
                   "the script did not place the key, or it did not run: see the log")

    def scan(self) -> tuple[str, str]:
        """(known_hosts line under the host's name, fingerprint) of what sshd presents now."""
        hand = self.hand
        done = hand.run(["ssh-keyscan", "-T", "15", "-t", "ed25519", self.address], show=False)
        lines = [ln for ln in done.stdout.splitlines() if " ssh-ed25519 " in ln]
        hand.expect(len(lines) == 1, "sshd presents one ed25519 host key",
                    f"{len(lines)} lines: {done.stderr.strip()}")
        line = f"{self.a.host} " + lines[0].split(" ", 1)[1]
        path = self.work / f"scan-{time.monotonic_ns()}"
        path.write_text(line + "\n")
        fingerprint = hand.out(["ssh-keygen", "-lf", str(path)], show=False).split()[1]
        return line, fingerprint

    def dial(self, known_hosts: Path) -> str:
        done = self.hand.run(
            ["ssh", "-F", "/dev/null", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
             "-o", "StrictHostKeyChecking=yes", "-o", f"HostKeyAlias={self.a.host}",
             "-o", f"UserKnownHostsFile={known_hosts}", "-o", "GlobalKnownHostsFile=/dev/null",
             "-o", "ConnectTimeout=20", f"root@{self.address}", "true"], timeout=60)
        return done.stderr

    def wrong_key(self) -> None:
        hand = self.hand
        hand.begin("another key", "refused strictly under the host's name")
        line, self.throwaway = self.scan()
        hand.say(f"the instance presents {self.throwaway}")
        known = self.work / "presented"
        known.write_text(line + "\n")
        said = self.dial(known)
        hand.expect("Host key verification failed" not in said,
                    "a client that holds the key the instance presents accepts it (the control)",
                    said.strip())
        key = self.work / "wrong"
        hand.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(key)],
                 show=False)
        other = self.work / "other"
        other.write_text(f"{self.a.host} " + " ".join(key.with_suffix(".pub").read_text()
                                                       .split()[:2]) + "\n")
        said = self.dial(other)
        hand.expect("Host key verification failed" in said,
                    "a client that holds another key for the host refuses the instance",
                    said.strip())

    def copies(self) -> None:
        hand = self.hand
        hand.begin("copies on the instance", "what it keeps of the script and the key")
        done = hand.run(self.fund("ssh", *self.site, self.a.host, "--at",
                                  f"{self.a.host}={self.address}", "--", "sh", "-c", COPIES),
                        timeout=600)
        hand.expect(done.returncode == 0, "the session on the instance ran", done.stderr.strip())
        out = done.stdout.split("--- private keys outside /etc/ssh")
        script = [p for p in out[0].split() if p]
        keys = [p for p in out[1].replace("--- done", "").split() if p] if len(out) > 1 else []
        hand.say("paths that still hold the script's delimiter: "
                 + (", ".join(script) if script else "none"))
        hand.say("paths outside /etc/ssh that still hold a private key: "
                 + (", ".join(keys) if keys else "none"))
        hand.note = ("copies left on the instance: " + ", ".join(script + keys)) \
            if script or keys else ""

    def delivery(self) -> None:
        hand = self.hand
        hand.begin("the first converge", "installs the host's own key")
        code, text = self.converge()
        hand.expect(code == 0, "the converge of the host-key phase ends well", f"exit {code}")
        _, now = self.scan()
        hand.expect(now != self.throwaway, "sshd now presents another key than the throwaway one",
                    now)
        hand.say(f"the host's own key: {now}")
        code, text = self.converge("--check")
        hand.expect(HALF in text and CARRIED not in text,
                    "the next run takes the host's public half, no carried line")
        self.carried_gone()
        files = hand.run(["git", "-C", str(self.a.site or "."), "status", "--porcelain",
                          "--", "public"], show=False).stdout.split("\n")
        hand.say("uncommitted public files from this try: " + (", ".join(
            f.strip() for f in files if f.strip()) or "none"))

    def carried_gone(self) -> None:
        """No carried file of this account holds the throwaway key's line any more."""
        hand = self.hand
        root = passwd_home() / ".local" / "state" / "fundament"
        held = []
        for path in sorted(root.glob("*/known_hosts")):
            for line in path.read_text(errors="replace").splitlines():
                if line.split(" ", 1)[0] != self.a.host:
                    continue
                probe = self.work / "line"
                probe.write_text(line + "\n")
                done = hand.run(["ssh-keygen", "-lf", str(probe)], show=False)
                if self.throwaway in done.stdout:
                    held.append(str(path))
        hand.expect(not held, "no carried file holds the throwaway key's line any more",
                    ", ".join(held))

    def body(self) -> None:
        self.preconditions()
        self.check_run()
        if not self.cost():
            return
        try:
            self.order()
            self.first_contact()
            self.wrong_key()
            self.copies()
            self.delivery()
        finally:
            self.delete()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", required=True, help="the cloud VM's model name")
    parser.add_argument("--site", type=Path, help="the site directory (default: the nearest "
                        "site.yml at or above the working directory)")
    parser.add_argument("--dry-run", action="store_true", help="the check run only")
    parser.add_argument("--fundament", default="fundament")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    system_path_option(parser)
    a = parser.parse_args()
    refuse_agent()
    home = passwd_home()
    os.environ["PATH"] = own_path(home, a.system_path)
    hand = Hand(NAME, a.log_dir or home / LOG_DIR, a.dry_run)
    hand.header({"host": a.host, "site": a.site or "(the nearest site.yml)"})
    return hand.main(Try(hand, a).body)


if __name__ == "__main__":
    sys.exit(main())

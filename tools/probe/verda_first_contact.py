#!/usr/bin/env python3
r"""The try of the throwaway host key on one real instance of the provider (doc/cloud.md, "A host
born with a key of the controller's own"). It orders ONE instance and deletes it again.

The step, in full. Where: the Mac, in a shell of the controller account (the account whose
`fundament` opens the site's store; from your own account: `sudo -u <controller> -H -i`). A site
pins a release, and the try needs a tool built from a commit: every product command of a run on
another build refuses it unless it is asked with `fundament --other-release`, which this script
does under --trial. The tool for it is made BESIDE the installed one, in a directory of the try's
own: the installed tool, the one that converges the site, is not touched. COMMIT is the product
commit the try is on (40 digits, the one that holds this script).

1. Make the tool beside the pinned one (once; about 10 minutes; needs git, make, uv and the Python
   the product's .python-version names, as `make install` does). The controller account's clone
   of the product is ~/.local/share/fundament/product (the account's set-up with --trial makes
   it; an account installed from the published wheels has none: clone the product's repository
   there first, `git clone --no-local <URL> ~/.local/share/fundament/product`, the URL being
   what `git remote get-url origin` prints in your own product checkout):

       export PATH="$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
       P=$HOME/.local/share/fundament/product
       T=$HOME/.local/share/fundament/trial-tool
       git -C "$P" fetch origin && git -C "$P" checkout --detach COMMIT && cd "$P"
       make wheels DIST="$T/dist"
       env UV_TOOL_DIR="$T/tool" UV_TOOL_BIN_DIR="$T/bin" uv tool install \
           --python "$(cat .python-version)" --no-python-downloads \
           --find-links "$T/dist" --constraints "$T/dist/constraints.txt" \
           "$T"/dist/fundament_cli-*.whl
       "$T/bin/fundament" --version

   Expect the last line to read `fundament <version> (not a release: ...; built from COMMIT)`.
   `fundament --version` without the path still names the pinned release: the tool installed
   before stays as it was.

2. The dry run (orders nothing; about a minute). Run it from inside the site directory, the one
   that holds site.yml, on its main branch and clean. The script takes the nearest site.yml at
   or above where it is run, says which site that is and stops where there is none:

       python3 "$P/tools/probe/verda_first_contact.py" --host node-builder --trial COMMIT \
           --fundament "$T/bin/fundament" --dry-run

   Expect `RESULT: PASS (dry run: nothing was ordered ...)`. Before it, the cost lines name the
   site, the provider account the order is billed to and the type and location the check run
   printed. The same command without --trial, on a site that pins another release than the tool,
   stops at the check run with the product's own refusal (`a run takes the release it pins`).

3. The try (10 to 20 minutes; BILLABLE): the same command without --dry-run. It asks once; type
   `order` to order, anything else stops with nothing ordered. It ends with `RESULT: PASS` or
   `RESULT: STOPPED at "<step>": <reason>`, and a line `instance <id> of <host>: deleted with its
   volumes` (`NOT CONFIRMED DELETED` says what to delete in the provider's console). The log is
   ~/Library/Logs/fundament/verda-first-contact-<time>-<pid>.log of the controller account: send
   its last 40 lines.

What it costs: one instance of the type and location the check run prints (spot where it says
spot) and its OS volume, from the order until the script's delete, billed to the provider account
the cost lines name. What it leaves: the host's key slot in the store (a commit of the store
clone, made by the first converge; its report names it), the slot's public half under the site's
public/host/<host>/ (uncommitted), the log, and the directory of step 1. Taking it back:
`"$T/bin/fundament" secret --site <site dir> rm host/<host>/ssh-host-key` (it asks for the ref
typed back) removes the slot and its public half (a second store commit); to keep the host's key
instead, commit the public half. Last, `rm -rf "$HOME/.local/share/fundament/trial-tool"` removes
the tool beside the pinned one.

The host is a cloud VM of the site that the model marks `presence: ephemeral` and places at the
provider (a golden-image builder is one). The script shows, step by step, that the instance's
first contact presents exactly the key the controller made for it, that another key is refused,
what the instance keeps of the startup script and the key, that the first converge installs the
host's own key and that the carried line of the throwaway key is gone after it; it reads back
what the API says of the script, and it DELETES the instance on every way out, saying so in its
last lines with the instance's id. It prints no private key (it never holds one). The log names
addresses and fingerprints, never a key or a token.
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
# The product's own words of a host key it refuses before the play (HostKeyRefused). Exit 3 is
# also a stop slot or an automation key that is missing, which no wait repairs.
HOST_KEY_REFUSED = "host key(s) refused before the play"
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


COMMIT = re.compile(r"[0-9a-f]{40}")
# The words a check run's output carries about the order: the head, the image and the volumes.
ORDER_LINES = ("nothing is ordered", "Image ", "OS volume")


def commit_argument(text: str) -> str:
    if not COMMIT.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a product commit: 40 lower-case hex "
                                         "digits")
    return text


def site_directory(given: Path | None) -> Path:
    """The site directory: `--site`, else the nearest one holding site.yml at or above here."""
    if given is not None:
        found = given.resolve()
        if not (found / "site.yml").is_file():
            raise Stop(f"{found} holds no site.yml", "--site names the site directory")
        return found
    here = Path.cwd().resolve()
    for found in (here, *here.parents):
        if (found / "site.yml").is_file():
            return found
    raise Stop(f"no site.yml at or above {here}",
               "run it from inside the site directory, or name it with --site")


def field(text: str, key: str, under: str | None = None) -> str | None:
    """One scalar of a model file written as block YAML (`key: value` at the top, or indented
    under `under:`), for the cost lines only: the product reads the model for everything else."""
    if under is not None:
        block = re.search(rf"^{under}:[ \t]*\n((?:[ \t]+.*\n|[ \t]*\n)+)", text, re.M)
        if block is None:
            return None
        text, indent = block.group(1), r"[ \t]+"
    else:
        indent = ""
    found = re.search(rf"^{indent}{key}:[ \t]*\"?([^\"\n#]*?)\"?[ \t]*(?:#.*)?$", text, re.M)
    return found.group(1) if found and found.group(1) else None


class Try:
    def __init__(self, hand: Hand, args: argparse.Namespace):
        self.hand = hand
        self.a = args
        self.fundament = args.fundament
        self.trial = args.trial
        self.site_dir = site_directory(args.site)
        self.site = ["--site", str(self.site_dir)]
        self.order_lines: list[str] = []
        self.pin = ""
        self.address = ""
        self.instance = ""
        self.ordered = False
        self.throwaway = ""
        self.work = Path(tempfile.mkdtemp(prefix="verda-first-contact."))
        os.chmod(self.work, 0o700)
        hand.on_exit(lambda: shutil.rmtree(self.work, ignore_errors=True),
                     f"the private directory {self.work} is removed")

    def fund(self, *argv: str) -> list[str]:
        """A product command. In a trial every one of them asks for another build than the
        site's pin (`fundament --other-release COMMAND`); without it the product holds the tool
        to the pin and refuses in its own words."""
        return [self.fundament, *(["--other-release"] if self.trial else []), *argv]

    @staticmethod
    def said(text: str) -> str:
        """The last lines a product command printed: its own words of a refusal."""
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        refused = [ln for ln in lines if ln.startswith("refused:")]
        return " | ".join(refused or lines[-3:])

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
        text = (self.site_dir / "site.yml").read_text(errors="replace")
        self.pin = field(text, "release") or "(none read)"
        hand.say(f"site: {field(text, 'name') or '(none read)'} at {self.site_dir}, pins "
                 f"release {self.pin}")
        hand.found([self.fundament, "ssh", "ssh-keygen", "ssh-keyscan"])
        for program in (self.fundament, "ssh", "ssh-keygen", "ssh-keyscan"):
            hand.expect(shutil.which(program) is not None, f"{program} is on this account's PATH")
        version = hand.out([self.fundament, "--version"]).splitlines()[-1:]
        version = version[0] if version else ""
        if self.trial:
            hand.say(f"TRIAL RUN on the product commit {self.trial}: no release, the site pins "
                     f"{self.pin}; the product warns on every command that is given "
                     "--other-release")
            hand.expect(f"built from {self.trial}" in version,
                        f"the tool {self.fundament} is built from the trial commit", version,
                        "make the tool beside the pinned one from that commit (step 1 of this "
                        "script's header, `--help`), and name it with --fundament")
        else:
            hand.say("no --trial: the product holds the tool to the release the site pins and "
                     "refuses in its own words where it is another build")
        done = hand.run(self.fund("query", *self.site, "host", self.a.host))
        hand.expect(done.returncode == 0, f"{self.a.host} is a host of the site", done.stderr)
        # The first converge's pre-flight refuses a host with an input no value is bound to (a
        # tunnel peer's public half that is missing, for one) in every run, before the access
        # phase, and `fundament check` lists it without an address. Which finding is such a
        # refusal the product does not mark, so the lines are shown, never judged.
        found = hand.run(self.fund("check", *self.site)).stdout.splitlines()
        named = [ln.strip() for ln in found if f"host {self.a.host}:" in ln]
        hand.say(f"what `fundament check` lists of {self.a.host}: "
                 + (" | ".join(named) if named else "nothing that names it"))
        if named:
            hand.say("read them before the question: a finding that is a refused input of "
                     f"{self.a.host} stops the first converge at its pre-flight, and the try "
                     "orders for nothing")

    def check_run(self) -> None:
        hand = self.hand
        hand.begin("the check run", "what would be ordered; nothing is ordered")
        code, text = self.play("provision", "--check")
        hand.expect(code == 0, "the check run of the provision ends well",
                    f"exit {code}: {self.said(text)}")
        hand.expect("has no instance and nothing is ordered" in text,
                    f"no instance named like {self.a.host} exists at the provider (a run on "
                    "one that exists would delete it at the end)")
        self.order_lines = [ln.strip() for ln in text.splitlines()
                            if any(word in ln for word in ORDER_LINES)]
        hand.expect("born with a host key the controller makes" in text,
                    f"the model marks {self.a.host} short-lived at the provider",
                    "its check run does not say the instance is born with a throwaway key",
                    "the host needs `presence: ephemeral` (its own or its class's), and the "
                    "tool must be built from a commit that carries the throwaway key")

    def billed_to(self) -> str:
        """The site and the provider account of the host's placement, read from the files as
        written: named before the question, so a wrong account is seen before it is billed."""
        text = (self.site_dir / "site.yml").read_text(errors="replace")
        path = self.site_dir / "hosts" / f"{self.a.host}.yml"
        placed = path.read_text(errors="replace") if path.is_file() else ""
        provider, account = (field(placed, key, "placement") for key in ("provider", "account"))
        if not (provider and account):
            raise Stop(f"{path} does not say its placement's provider and account in block "
                       "style, so the account the order is billed to cannot be named",
                       "nothing was ordered; read it in the file and the check run, and say so")
        return (f"site {field(text, 'name') or '(none read)'} ({self.site_dir}), provider "
                f"{provider}, account {account} (the project whose token the slot "
                f"site/provider/{provider}/{account}/token holds)")

    def cost(self) -> bool:
        hand = self.hand
        hand.begin("the order", "one billable instance")
        hand.say("The order is billed to: " + self.billed_to())
        hand.say("The check run printed what it would order:")
        for line in self.order_lines:
            hand.say("  " + line)
        hand.say("This run orders ONE instance of that type and location, spot where it says "
                 "spot, with the OS volume it names. It is billed by the provider from the "
                 "order until the instance and its volumes are deleted, which this script does "
                 "on every way out; the run takes about 10 to 20 minutes. The first converge "
                 "generates the host's key slot in the store when it has none (a commit of the "
                 "store) and writes its public half into the site's public/ files, which stay "
                 "uncommitted for you to commit or drop (the header of this script says how to "
                 "take both back).")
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
            if code == 3 and HOST_KEY_REFUSED in text:
                refused += 1
                hand.say(f"attempt {n}: another key is presented, refused before any play; "
                         f"again in {PAUSE} s (the script may not have run yet)")
                time.sleep(PAUSE)
                continue
            if code == 3:
                raise Stop("the converge's check run is stopped by something no wait repairs "
                           f"(exit 3): {self.said(text)}",
                           "the product's reason above; nothing is polled again, the instance "
                           "is deleted")
            if CARRIED in text:
                hand.say(f"attempt {n}: the instance presents the line carried for it, the key "
                         "the controller made; sshd answered with another key before it "
                         f"{refused} time(s)")
                hand.say("open point, read on this instance: " + (
                    "the startup script had run by the time sshd first answered here"
                    if refused == 0 else
                    "sshd answered with another key before the script had run; the script "
                    "replaced it and restarted sshd"))
                return
            raise Stop("the converge's check run ends in something else than a host-key "
                       f"answer (exit {code}): {self.said(text)}")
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
        hand.expect(code == 0, "the converge of the host-key phase ends well",
                    f"exit {code}: {self.said(text)}")
        _, now = self.scan()
        hand.expect(now != self.throwaway, "sshd now presents another key than the throwaway one",
                    now)
        hand.say(f"the host's own key: {now}")
        code, text = self.converge("--check")
        hand.expect(HALF in text and CARRIED not in text,
                    "the next run takes the host's public half, no carried line")
        self.carried_gone()
        files = hand.run(["git", "-C", str(self.site_dir), "status", "--porcelain",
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
        try:
            self.run()
        finally:
            if self.trial:
                self.hand.note = "; ".join(filter(None, (
                    self.hand.note, f"TRIAL on product commit {self.trial}, not the pinned "
                    f"release {self.pin}")))

    def run(self) -> None:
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
    parser.add_argument("--trial", type=commit_argument, metavar="COMMIT",
                        help="the product commit the tool named by --fundament is built from, "
                        "40 hex digits: every product command then runs as `fundament "
                        "--other-release ...`; without it the tool must be the release the "
                        "site pins")
    parser.add_argument("--fundament", default="fundament",
                        help="the tool to run (the path of the one made beside the pinned one)")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    system_path_option(parser)
    a = parser.parse_args()
    refuse_agent()
    home = passwd_home()
    os.environ["PATH"] = own_path(home, a.system_path)
    hand = Hand(NAME, a.log_dir or home / LOG_DIR, a.dry_run)
    hand.header({"host": a.host, "site": a.site or "(the nearest site.yml)",
                 "tool": a.fundament, "trial": a.trial or "no (the tool must be the site's pin)"})
    return hand.main(lambda: Try(hand, a).body())


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""The hand check of the controller account and the closed store (doc/operate/new-controller.md).

Run in the operator's own account, on the Mac, in the product's checkout, once at set-up and after
every new wrapping:

    python3 tools/probe/controller_check.py --controller <account> --site <site dir> \\
        --checkout <the store's checkout>

It runs what a script can run and asks you for what only a person sees (the touch dialog, a prompt's
words); every answer, and the text of any dialog you report, goes into the one log. Enter alone and
"as expected" are answers. The six properties, in order; a property that differs stops the run.
Timings have a tolerance (--tolerance). Typed passphrases never reach the script: age asks on the
terminal and reads there. A passphrase step passes only on what age said: a step in which age ended
before it asked stops, naming age's own words. The log's header is the record's environment (macOS,
age, age-plugin-se, the release and the product commit); each property ends with a `RECORD:` line;
the whole is valid for that commit.
What runs as the controller gets a PATH of that account's own bin and the system's, not yours.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from handlib import (
    BOTH_ON_STDERR,
    Hand,
    Stop,
    account_home,
    own_path,
    refuse_agent,
    system_path_option,
    unread,
)

CRYPT_HEADER = b"\x00GITCRYPT\x00"
PROPERTIES = {
    "1": "the_controller_account_is_closed_to_the_operators_account",
    "2": "the_store_opens_by_touch_and_is_locked_after_the_run",
    "3": "a_refused_touch_falls_to_the_passphrase",
    "4": "the_store_is_locked_after_an_interrupted_run",
    "5": "two_runs_do_not_lock_the_store_under_each_other",
    "6": "the_passphrase_alone_opens_a_new_machine",
}
# What to try where a property differs.
NEXT = {
    "1": "the account's home must be mode 0700 (controller_account.py); sudo must ask for a "
    "presence check",
    "2": "no dialog: the touch is not usable in this account, the passphrase is the daily way: say "
    "so in the record; else store_closing.py's wrapping and `unlock` setting",
    "3": "the settings' `unlock` and the store's key.passphrase.age (store_closing.py)",
    "4": "the custody watcher (doc/secret-store/providers.md, closed between runs)",
    "5": "the custody lock files (doc/secret-store/providers.md, closed between runs)",
    "6": "key.passphrase.age in the store's remote, and the passphrase from its custody",
}
NO_PROMPT = ("age did not get as far as judging a passphrase. What it said is above and in this "
             "log; send the log, and open nothing of the store meanwhile")
EXTRA = {"4r": "a reboot in a run: start", "4v": "a reboot in a run: look afterwards"}
# One sudo for the whole pipeline: age has the operator's terminal as its standard input, and the
# key goes from age to git-crypt inside the controller's account. POSIX sh keeps only the last
# status of a pipeline, so each program's is written where it is read from.
TRIAL_PIPE = ('cd "$1" || exit; { age -d key.passphrase.age; echo "age ended $?" >&2; } '
              '| git-crypt unlock -; echo "git-crypt ended $?" >&2')
# What age 1.3.2 says after it has read a passphrase that does not open the file, and nothing else.
AGE_REFUSED = re.compile(r"^age: error: .*incorrect passphrase", re.M)
# As age printed them: ten words joined by hyphens (age 1.3.2, cmd/age/age.go).
AS_PRINTED = ("exactly as age printed it when it was made: the ten words in lower case, joined by "
              "hyphens, no spaces, no quotes")
NO_TERMINAL_LINE = "there is no terminal to type the passphrase on"
# Starts a command with no controlling terminal and nothing on standard input, inside the
# controller's account: sudo itself keeps its terminal and its timestamp. macOS has no setsid(1).
WITHOUT_TERMINAL = ["python3", "-c", "import subprocess, sys; sys.exit(subprocess.run("
                    "sys.argv[1:], stdin=subprocess.DEVNULL, start_new_session=True).returncode)"]
# What the controller's run has for a terminal; it opens and asks nothing.
TERMINAL_PROBE = """
import os, sys
try:
    name = os.ttyname(0)
    held = os.stat(name)
    print(f"the controller's standard input: {name}, owner uid {held.st_uid}, mode "
          f"{held.st_mode & 0o777:o}", file=sys.stderr)
except OSError as exc:
    print(f"the controller's standard input: no terminal ({exc.strerror})", file=sys.stderr)
try:
    os.close(os.open("/dev/tty", os.O_RDWR))
    print(f"/dev/tty in the controller's run (uid {os.getuid()}): opens", file=sys.stderr)
except OSError as exc:
    print(f"/dev/tty in the controller's run (uid {os.getuid()}): refused: {exc.strerror}",
          file=sys.stderr)
"""
STATUS_LINE = "git-crypt: usable {checkout}; closed between runs"
UNLOCK_FAILED = "the unlock command failed; the passphrase opens the store instead, or press Ctrl-C"
NO_HOLDER = "the store was open and no run held it"


class Check:
    def __init__(self, hand: Hand, a):
        self.hand, self.a = hand, a
        self.started: list[int] = []  # pids of runs this check started in the controller account

    # -- running as the controller ---------------------------------------------------------

    def as_c(self, *argv: str, n: bool = False) -> list[str]:
        return ["sudo", *(["-n"] if n else []), "-u", self.a.controller, "-H", "env",
                f"PATH={self.a.path}", *argv]

    def fundament(self, *args: str) -> list[str]:
        return self.as_c(self.a.fundament, *args)

    def status_asking(self) -> subprocess.CompletedProcess:
        """`fundament secret status` where the store may want a passphrase; all it prints is in
        `stderr`."""
        return self.hand.asks(self.as_c(*BOTH_ON_STDERR, self.a.fundament, "secret", "status",
                                        "--site", str(self.a.site)))

    def refresh(self) -> None:
        """Keep sudo's timestamp: the polls below run with -n and fail at once without it."""
        self.hand.terminal(["sudo", "-v"])

    def sentinel_locked(self) -> bool:
        sentinel = str(self.a.checkout / ".fundament-store")
        done = self.hand.run(self.as_c("head", "-c", "10", sentinel, n=True), show=False,
                             binary=True)
        if done.returncode != 0:
            raise Stop("cannot read the sentinel", done.stderr.decode("utf-8", "replace").strip()
                       if isinstance(done.stderr, bytes) else str(done.stderr))
        return done.stdout == CRYPT_HEADER

    def show_sentinel(self) -> None:
        self.hand.say("sentinel, the first 10 bytes: "
                      + ("\\0 G I T C R Y P T \\0 (locked)" if self.sentinel_locked()
                         else "not the git-crypt header (open)"))

    def pids(self, needle: str) -> list[int]:
        """The controller account's processes whose command line holds `needle`, not sudo's own."""
        ask = ["id", "-u", self.a.controller]
        answer = self.hand.run(ask, show=False)
        uid = answer.stdout.strip()
        if answer.returncode != 0 or not uid.isdigit():
            raise unread(ask, answer)
        found = []
        for line in self.hand.out(["ps", "-axo", "pid=,uid=,command="], show=False).splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[1] == uid and needle in parts[2] \
                    and not parts[2].startswith("sudo") and "ps -axo" not in parts[2]:
                found.append(int(parts[0]))
        return found

    # -- a converge in the background, the store open for its length ------------------------

    def start_run(self) -> int:
        """`fundament converge --check` in the background; its pid once the store is open."""
        hand = self.hand
        hand.say("a touch dialog follows: touch the sensor (the run needs the store open)")
        log = tempfile.NamedTemporaryFile("w", prefix="fundament-hand-run-", delete=False)
        hand.on_exit(lambda: os.unlink(log.name), f"removed {log.name}")
        hand.say("$ " + " ".join(self.fundament("converge", "--site", str(self.a.site), "--check"))
                 + "   [in the background]")
        proc = subprocess.Popen(self.fundament("converge", "--site", str(self.a.site), "--check"),
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                start_new_session=True)
        hand.on_exit(lambda: self.end_runs(), "the runs this check started are ended")
        hand.wait_for(lambda: not self.sentinel_locked() or proc.poll() is not None,
                      "the run opened the store", self.a.open_wait)  # a person touches
        hand.expect(proc.poll() is None, "the run was still going when the store was open",
                    f"it ended with {proc.returncode}: {Path(log.name).read_text()[-300:]}",
                    "a converge --check that ends before it can be interrupted needs a site whose "
                    "run takes longer")
        found = self.pids("converge")
        hand.expect(bool(found), "the fundament process is there", "",
                    "no process of the controller account holds `converge`")
        self.started += found
        return found[0]

    def end_runs(self) -> None:
        live = [p for needle in ("converge", "fundament_secrets.custody")
                for p in self.pids(needle)]
        if live:
            self.hand.run(self.as_c("kill", "-9", *map(str, live), n=True), show=False)

    # -- the properties --------------------------------------------------------------------

    def p1(self) -> None:
        hand, a = self.hand, self.a
        home = account_home(hand, a.controller)
        try:
            os.listdir(home)
            hand.expect(False, f"`ls {home}` is refused to this account")
        except PermissionError as exc:
            hand.say(f"as expected: `ls {home}` is refused: {exc}")
        except FileNotFoundError:
            hand.expect(False, f"the controller's home {home} exists")
        hand.run(["sudo", "-k"])
        hand.say("sudo is asked now: it must ask for your password or Touch ID, on the terminal")
        hand.expect(hand.terminal(self.as_c("true")) == 0, f"sudo -u {a.controller} -H true")
        hand.agrees("Did sudo ask for your password or Touch ID before it ran `true`?",
                    "sudo asked for the presence check")

    def p2(self) -> None:
        hand, a = self.hand, self.a
        self.refresh()
        hand.say("a Secure Enclave touch dialog is expected next: look at it, and touch the sensor")
        done = self.status_asking()
        hand.agrees("Did a touch dialog appear? What did it say? (the text goes into the record)",
                    "the touch dialog appeared for a process started by sudo -u", hint=NEXT["2"])
        hand.expect(done.returncode == 0 and STATUS_LINE.format(checkout=a.checkout)
                    in done.stderr, "status says usable, closed between runs",
                    done.stderr.strip())
        hand.wait_for(self.sentinel_locked, "the store is ciphertext after the run")
        self.show_sentinel()

    def p3(self) -> None:
        hand, a = self.hand, self.a
        self.refresh()
        hand.say("(a) CANCEL the touch dialog when it appears, then type the RIGHT passphrase at "
                 f"age's prompt on this terminal, {AS_PRINTED}")
        done = self.status_asking()
        hand.expect(UNLOCK_FAILED in done.stderr,
                    "the line says the passphrase opens the store instead")
        hand.expect(done.returncode == 0 and STATUS_LINE.format(checkout=a.checkout) in done.stderr,
                    "with the right passphrase the store is usable, closed between runs")
        hand.wait_for(self.sentinel_locked, "the store is ciphertext again")
        self.refresh()
        hand.say("(b) CANCEL the dialog, then type a WRONG passphrase, any word")
        done = self.status_asking()
        hand.expect(done.returncode != 0 and AGE_REFUSED.search(done.stderr) is not None,
                    "age asked for the wrong passphrase and refused it",
                    f"exit {done.returncode}: {' / '.join(done.stderr.split(chr(10))).strip(' /')}")
        hand.expect(self.sentinel_locked(), "the store stays closed")
        self.refresh()
        hand.say("(c) no terminal: a touch dialog may appear again; CANCEL it. No prompt follows")
        done = hand.run(self.as_c(*WITHOUT_TERMINAL, a.fundament, "secret", "status", "--site",
                                  str(a.site)), stdin=None)
        # The product's own refusal: sudo or a missing program would end non-zero too.
        hand.expect(done.returncode != 0 and NO_TERMINAL_LINE in done.stdout + done.stderr,
                    "without a terminal: the product's refusal", f"exit {done.returncode}")
        hand.expect(self.sentinel_locked(), "the store stays closed")

    def p4(self) -> None:
        hand, a = self.hand, self.a
        self.refresh()
        hand.say("(a) Ctrl-C: the run starts in the foreground; touch the sensor, wait about ten "
                 "seconds, then press Ctrl-C")
        hand.pause("ready")
        old = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            code = hand.terminal(self.fundament("converge", "--site", str(a.site), "--check"),
                                 preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        finally:
            signal.signal(signal.SIGINT, old)
        hand.say(f"the run ended with {code}")
        hand.wait_for(self.sentinel_locked, "after Ctrl-C the store is ciphertext")
        self.refresh()
        hand.say("(b) kill -9 of the fundament process")
        pid = self.start_run()
        hand.run(self.as_c("kill", "-9", str(pid), n=True))
        hand.wait_for(self.sentinel_locked,
                      "after kill -9 of fundament the watcher locks the store")
        self.refresh()
        hand.say("(c) kill -9 of the fundament process and of the watcher")
        pid = self.start_run()
        watchers = self.pids("fundament_secrets.custody")
        hand.run(self.as_c("kill", "-9", str(pid), *map(str, watchers), n=True))
        self.end_runs()
        hand.say(f"waiting {hand.tolerance:g} s: nobody locks the store now")
        time.sleep(hand.tolerance)
        hand.expect(not self.sentinel_locked(), "the store stays open")
        done = hand.run(self.fundament("secret", "status", "--site", str(a.site)))
        hand.expect(NO_HOLDER in done.stdout + done.stderr,
                    "status says the store was open and no run held it")
        hand.wait_for(self.sentinel_locked, "status closes it at its end")

    def p4r(self) -> None:
        hand = self.hand
        self.refresh()
        self.start_run()
        self.started.clear()  # the reboot ends it, this check must not
        self.hand.cleanups = [c for c in hand.cleanups if "ended" not in c[1]]
        a = self.a
        again = shlex.join(
            ["python3", str(Path(__file__).resolve()), "--controller", a.controller,
             "--site", str(a.site.resolve()), "--checkout", str(a.checkout),
             "--fundament", a.fundament, "--tolerance", f"{a.tolerance:g}",
             *(["--log-dir", str(a.log_dir.resolve())] if a.log_dir else []),
             "--properties", "4v"])
        hand.say("RECORD: 4r: the store is open in a run. REBOOT THE MAC NOW; after the login "
                 f"run `{again}` (this log: {hand.path})")

    def p4v(self) -> None:
        hand, a = self.hand, self.a
        hand.expect(not self.sentinel_locked(),
                    "after the reboot the store is open, nobody holds it")
        done = hand.run(self.fundament("secret", "status", "--site", str(a.site)))
        hand.expect(NO_HOLDER in done.stdout + done.stderr,
                    "status says the store was open and no run held it")
        hand.wait_for(self.sentinel_locked, "status closes it at its end")

    def p5(self) -> None:
        hand, a = self.hand, self.a
        self.refresh()
        pid = self.start_run()
        done = hand.run(self.fundament("secret", "status", "--site", str(a.site)))
        hand.expect(done.returncode == 0, "status ran beside the run", done.stderr.strip())
        hand.expect(not self.sentinel_locked() and bool(self.pids("converge")),
                    "status ended first and left the store open for the run")
        answer = hand.ask("How many touch dialogs appeared for the run and the status together? "
                          "(expected: 1)")
        hand.expect(answer.lower() in ("", "1", "one", "as expected"), "one touch for both", answer)
        hand.run(self.as_c("kill", "-INT", str(pid), n=True))
        hand.wait_for(self.sentinel_locked, "the run ends and the store is ciphertext")

    def p6(self) -> None:
        hand, a = self.hand, self.a
        self.refresh()
        home = account_home(hand, a.controller)
        trial = home / f"fb-trial-{os.getpid()}"
        hand.on_exit(lambda: self.remove_trial(trial),
                     f"removed {trial} (this script's own directory)")
        remote = hand.out(self.as_c("git", "-C", str(a.checkout), "remote", "get-url", "origin",
                                    n=True)).strip()
        hand.expect(bool(remote), "the store's remote is known")
        hand.expect(hand.run(self.as_c("git", "clone", remote, str(trial)), stdin=None).returncode
                    == 0, "git clone of the store's remote")
        sentinel = trial / ".fundament-store"

        self.record_terminal()

        def passphrase_try() -> tuple[str, str, str]:
            """age's and git-crypt's exit status ("" where it never ran) and all they said."""
            said = hand.asks(self.as_c("sh", "-c", TRIAL_PIPE, "sh", str(trial))).stderr
            ended = dict(re.findall(r"^(age|git-crypt) ended (\d+)$", said, re.M))
            return ended.get("age", ""), ended.get("git-crypt", ""), said

        def account(age: str, said: str) -> str:
            words = " / ".join(line for line in said.splitlines()
                               if line and not re.match(r"(age|git-crypt) ended ", line))
            return f"age ended {age or 'not at all'}, and this was said: {words or 'nothing'}"

        hand.say("(a) a WRONG passphrase, any word, at age's prompt `Enter passphrase` (nothing "
                 "shows while you type; then Enter)")
        age, _, said = passphrase_try()
        hand.expect(age not in ("", "0") and AGE_REFUSED.search(said) is not None,
                    "a wrong passphrase is refused: age asked, and said it is wrong",
                    account(age, said), NO_PROMPT)
        head = hand.run(self.as_c("head", "-c", "10", str(sentinel)), binary=True,
                        show=False).stdout
        hand.expect(head == CRYPT_HEADER, "nothing was opened")
        hand.say(f"(b) the RIGHT passphrase, from its custody, {AS_PRINTED}")
        age, crypt, said = passphrase_try()
        hand.expect(age == "0" and crypt == "0", "the right passphrase opens the clone",
                    account(age, said),
                    f"age asked and refused what was typed: type it {AS_PRINTED}"
                    if AGE_REFUSED.search(said) else NO_PROMPT)
        status = hand.run(self.as_c("sh", "-c", 'cd "$1" && git-crypt status', "sh", str(trial)))
        # A status that failed or listed nothing would otherwise read as "nothing unencrypted".
        hand.expect(status.returncode == 0
                    and re.search(r"^\s*encrypted:", status.stdout, re.M) is not None,
                    "git-crypt status lists the clone's files",
                    f"exit {status.returncode}: {(status.stdout + status.stderr).strip()[:300]}")
        plain = re.findall(r"^\s*not encrypted:\s+(.*)$", status.stdout, re.M)
        hand.expect(set(plain) <= {".gitattributes", "key.passphrase.age"},
                    "no file is unencrypted but .gitattributes and key.passphrase.age",
                    ", ".join(plain))

    def record_terminal(self) -> None:
        """What says why a prompt did or did not come: sudo's version, this terminal, and what
        the controller's run has instead. Another terminal there is a pty sudo made."""
        hand = self.hand
        hand.run(["sudo", "-V"])
        try:
            name = os.ttyname(0)
            hand.say(f"this script's terminal: {name}, owner uid {os.stat(name).st_uid}; this "
                     f"script's uid {os.getuid()}")
        except OSError as exc:
            hand.say(f"this script's standard input: no terminal ({exc.strerror})")
        hand.asks(self.as_c("python3", "-c", TERMINAL_PROBE),
                  "a look at the terminal of the controller's run; it asks nothing")

    def remove_trial(self, trial: Path) -> None:
        home = account_home(self.hand, self.a.controller)
        if trial.parent == home and trial.name.startswith("fb-trial-"):
            self.hand.run(self.as_c("rm", "-rf", str(trial)))
        else:
            raise RuntimeError(f"refused to remove {trial}: not this script's directory")


def record_environment(hand: Hand, check: Check) -> None:
    hand.say("environment:")
    hand.run(["sw_vers"])
    hand.say(f"the controller's PATH: {check.a.path}")
    hand.run(check.as_c("sh", "-c", 'for p; do command -v "$p" || echo "$p: not found"; done',
                        "sh", "git", "git-crypt", "age", "age-plugin-se", "ssh"))
    hand.run(check.as_c("age", "--version"))
    hand.run(check.as_c("age-plugin-se", "--version"))
    hand.run(check.fundament("--version"))
    here = Path(__file__).resolve().parent
    hand.run(["git", "-C", str(here), "rev-parse", "HEAD"])


def body(hand: Hand, check: Check, wanted: list[str]) -> None:
    a = check.a
    hand.begin("preconditions")
    hand.expect(os.geteuid() != 0, "run in the operator's own account")
    hand.expect(shutil.which("sudo") is not None, "sudo is on the PATH")
    hand.expect(a.checkout.is_absolute(), "--checkout is an absolute path", str(a.checkout))
    home = account_home(hand, a.controller)
    a.path = own_path(home, a.system_path)
    # The site's clone lies in the controller's home, which this account cannot look into.
    hand.say("sudo asks for your password here, on the terminal, if it asks at all")
    hand.expect(hand.terminal(check.as_c("test", "-d", str(a.site))) == 0,
                "--site is a directory, as the controller account sees it", str(a.site))
    a.fundament = a.fundament or str(home / ".local" / "bin" / "fundament")
    hand.say(f"the controller's fundament: {a.fundament}")
    record_environment(hand, check)
    for name in wanted:
        title = PROPERTIES.get(name, EXTRA.get(name, ""))
        hand.begin(f"property {name}", title)
        try:
            getattr(check, f"p{name}")()
        except Stop as stop:
            stop.hint = stop.hint or NEXT.get(name[0], "")
            raise
        hand.say(f"RECORD: {title}: as expected")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--controller", required=True, help="the controller account")
    parser.add_argument("--site", required=True, type=Path, help="the site directory")
    parser.add_argument("--checkout", required=True, type=Path, help="the store's checkout")
    parser.add_argument("--fundament", help="the controller account's fundament (default "
                        "<its home>/.local/bin/fundament)")
    parser.add_argument("--properties", default=",".join(PROPERTIES),
                        help="comma list of 1 to 6, 4r and 4v (default %(default)s)")
    parser.add_argument("--tolerance", type=float, default=15.0,
                        help="seconds a lock may take (default %(default)s)")
    parser.add_argument("--open-wait", type=float, default=180.0,
                        help="seconds a person may take to touch (default %(default)s)")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    system_path_option(parser)
    a = parser.parse_args()
    refuse_agent()
    wanted = a.properties.split(",")
    if unknown := [w for w in wanted if w not in PROPERTIES and w not in EXTRA]:
        parser.error(f"unknown properties: {unknown}")
    a.site = a.site.resolve()
    a.log_dir = a.log_dir.resolve() if a.log_dir else None
    hand = Hand("controller-check", a.log_dir, tolerance=a.tolerance)
    hand.header({"controller": a.controller, "site": a.site, "checkout": a.checkout,
                 "properties": a.properties})
    os.chdir("/")  # what runs as the controller starts in a directory that account can enter
    check = Check(hand, a)
    return hand.main(lambda: body(hand, check, wanted))


if __name__ == "__main__":
    sys.exit(main())

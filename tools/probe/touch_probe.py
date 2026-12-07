#!/usr/bin/env python3
"""Does a Secure Enclave key of the controller account answer a touch, and in which kind of run?

Run in your own account, an administrator, at the Mac's own screen, in the product's checkout:

    python3 tools/probe/touch_probe.py

It finds its own stage (a finger enrolled for the controller account, that account logged in), says
before each step what you will see and must do, and runs what the stage can show: 1 started with
sudo, the account not logged in; 2 with sudo, logged in; 3 with `launchctl asuser`; 4 in the
account's own session. Each run makes throwaway keys with access control `none` and `any-biometry`
in a directory of its own and removes them; nothing of the store is touched. Where only you can go
on (log the account in, add a finger, switch back) it prints the next step; the same command run
again goes on from there, and it stops as soon as the answer is known. One log per account,
~/Library/Logs/fundament/touch-probe.log, public data only; `--again` starts over.
"""

from __future__ import annotations

import argparse
import datetime
import os
import pwd
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from handlib import (
    LOG_DIR,
    Hand,
    account_home,
    own_path,
    passwd_home,
    refuse_agent,
    system_path_option,
    unread,
)

NAME = "touch-probe"
CONTROLLER = "controller"
# What the controller's own session and the sudo runs read: a directory only this account writes,
# with a path short enough to type in the other session (no clipboard crosses accounts).
SHARED = Path("/tmp/touch-probe")
COPIED = ("handlib.py", "touch_probe.py")
PYTHON = "/usr/bin/python3"
ACCESS = ("none", "any-biometry")
RUNS = {"1": "1-sudo-not-logged-in", "2": "2-sudo-logged-in", "3": "3-asuser-logged-in",
        "4": "4-own-session"}
RESULT_LINE = re.compile(r"^\s*result (\S+) (none|any-biometry): (.+)$", re.M)
MEANING = {
    "as-is": "the touch works with the run command as it is. `unlock` can be set to the enclave "
    "key (nothing to build in the product). Still open: whether the controller account must be "
    "logged in again after each restart.",
    "asuser": "only under `launchctl asuser`: the run command needs `sudo launchctl asuser`; a "
    "change of the pages (for the mayor).",
    "own": "only in the account's own session: a touch needs the controller's own session at every "
    "run. Your choice against the typed passphrase of this machine; recommended: stay with the "
    "passphrase.",
    "none": "no touch with a key of the controller account; age-plugin-se leaves the product's "
    "pages.",
}
INTRO = """what this does: makes throwaway keys in the controller account, tries them, removes them.
Nothing of the store is touched, read or named. About 10 minutes in all, at most; between its
stages it names what only you can do.
WATCH FOR: sudo asking for your password (or Touch ID, if you set that for sudo): that is sudo,
not the probe. Then, in a run, a line "decrypting NOW": a Touch ID dialog may appear; read its
words, then touch the sensor. After each run it asks what you saw. No dialog is an answer too."""


# -- one run, as the controller account ------------------------------------------------------


def command(argv: list[str], env: dict, wait: float, text: str | None = None):
    """(exit code or None where it did not end in `wait` seconds, stdout, stderr). Its own
    process group: `age` starts the plugin, and both are ended together."""
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL if text is None else subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                errors="replace", env=env, preexec_fn=os.setpgrp)
    except FileNotFoundError:
        return 127, "", f"{argv[0]}: not found"
    try:
        out, err = proc.communicate(text, timeout=wait)
        return proc.returncode, out, err
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        return None, out, err
    finally:
        if proc.poll() is None:  # interrupted
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def one_key(say, env: dict, keys: Path, access: str, wait: float) -> str:
    """Make a throwaway key with `access`, encrypt to it, decrypt with it; what happened."""
    identity, sealed = keys / f"{access}.id", keys / f"{access}.age"

    def failed(step: str, code, out: str, err: str) -> str:
        for line in (out + err).splitlines():
            say("  " + line)
        return f"{step} gave no answer in time" if code is None else f"{step} failed"

    code, out, err = command(["age-plugin-se", "keygen", f"--access-control={access}", "-o",
                              str(identity)], env, 60)
    if code != 0:
        return failed("keygen", code, out, err)
    # The identity file is a handle into the Secure Enclave: only its public line is read out.
    found = re.search(r"^# public key: (age1\S+)$", identity.read_text(), re.M)
    if not found:
        return failed("keygen", 0, "", "the identity file names no public key")
    code, out, err = command(["age", "-r", found[1], "-o", str(sealed)], env, 60, "probe\n")
    if code != 0:
        return failed("encrypt", code, out, err)
    if access == "any-biometry":
        say("-- any-biometry: decrypting NOW. If a Touch ID dialog appears, read its words and "
            f"touch the sensor with the finger of the controller account (waiting {wait:.0f} s)")
    code, out, err = command(["age", "-d", "-i", str(identity), str(sealed)], env, wait)
    if code == 0 and out == "probe\n":
        return "works"
    return failed("decrypt", code, "", err)


def probe(say, run: str, a) -> None:
    """The context this process runs in, then one `result` line per access control."""
    env = {**os.environ, "PATH": own_path(passwd_home(), a.system_path)}
    say(f"== {run}: user={pwd.getpwuid(os.geteuid()).pw_name}")
    for argv in (["stat", "-f", "%Su", "/dev/console"], ["launchctl", "managername"],
                 ["sw_vers", "-productVersion"], ["age", "--version"],
                 ["age-plugin-se", "--version"], ["bioutil", "-c"],
                 ["sysadminctl", "-secureTokenStatus", a.controller]):
        code, out, err = command(argv, env, 30)
        say(f"$ {' '.join(argv)}: {' / '.join((out + err).split(chr(10))).strip(' /')} "
            f"[exit {code}]")
    keys = Path(tempfile.mkdtemp(prefix="touch-probe-keys-", dir="/tmp"))
    say(f"throwaway keys in {keys}")
    try:
        for access in ACCESS:
            say(f"result {run} {access}: {one_key(say, env, keys, access, a.wait)}")
    finally:
        shutil.rmtree(keys)
        say(f"removed {keys}")


# -- what the results mean -------------------------------------------------------------------


def parse(text: str) -> dict:
    """{(run, access): what happened}; a later line replaces an earlier one."""
    return {(m[1], m[2]): m[3].strip() for m in RESULT_LINE.finditer(text)}


def done(results: dict, run: str) -> bool:
    return (RUNS[run], "any-biometry") in results


def works(results: dict, run: str) -> bool:
    return results.get((RUNS[run], "any-biometry")) == "works"


def verdict(results: dict) -> str | None:
    """Which run worked decides; None while a run that could still decide is missing."""
    if works(results, "1") or works(results, "2"):
        return "as-is"
    if works(results, "3"):
        return "asuser"
    if done(results, "2") and done(results, "3") and done(results, "4"):
        return "own" if works(results, "4") else "none"
    return None


def asked(hand: Hand, attempt, run: str) -> None:
    """One run and what the person saw of it; again where the person missed the dialog."""
    while True:
        results = attempt()
        hand.ask("Did a Touch ID dialog appear in this run? If so, what did it say? "
                 "(Enter alone: none appeared)")
        if not results.get((run, "any-biometry"), "").startswith("decrypt"):
            return  # it works, or it failed before any dialog could come
        if hand.ask("Run this one again, because you missed the dialog or were too late? "
                    "(y: again; Enter: no)").lower() not in ("y", "yes"):
            return


# -- the operator's account ------------------------------------------------------------------


class Operator:
    def __init__(self, hand: Hand, a):
        self.hand, self.a = hand, a
        self.uid = ""
        self.path = ""  # the controller account's own PATH, never the caller's
        self.keep_copy = False
        self.next = ""  # what only the person can do now; printed after the results, last
        self.account = ["--controller", a.controller] if a.controller != CONTROLLER else []
        self.again = shlex.join(["python3", str(Path(__file__).resolve()), *self.account])

    def as_c(self, *argv: str) -> list[str]:
        return ["sudo", "-u", self.a.controller, "-H", "env", f"PATH={self.path}", *argv]

    def sudo(self) -> None:
        self.hand.expect(self.hand.terminal(["sudo", "-v"]) == 0, "sudo")

    def preconditions(self) -> Path:
        hand, a = self.hand, self.a
        hand.begin("preconditions")
        hand.expect(hand.out(["uname", "-s"]) == "Darwin", "this is a Mac")
        hand.expect(os.geteuid() != 0, "run in your own account, not as root")
        me = pwd.getpwuid(os.geteuid()).pw_name
        console = hand.out(["stat", "-f", "%Su", "/dev/console"])
        hand.expect(console == me, "you are the account at the Mac's screen", console,
                    "run it in a Terminal of your own at the Mac")
        answer = hand.run(["id", "-u", a.controller])
        hand.expect(answer.returncode == 0 and answer.stdout.strip().isdigit(),
                    f"the account {a.controller} exists", answer.stderr.strip())
        self.uid = answer.stdout.strip()
        missing = [t for t in ("age", "age-plugin-se") if not shutil.which(t, path=a.system_path)]
        hand.expect(not missing, "age and age-plugin-se are installed", ", ".join(missing),
                    "brew install " + " ".join(missing))
        home = account_home(hand, a.controller)
        self.path = own_path(home, a.system_path)
        return home

    def logged_in(self) -> bool:
        """A login window process of the account's own: it is logged in, shown or switched away."""
        argv = ["ps", "-axo", "uid=,comm="]
        answer = self.hand.run(argv, show=False)
        if answer.returncode != 0 or not answer.stdout.strip():
            raise unread(argv, answer)
        return any(len(p) == 2 and p[0] == self.uid and Path(p[1]).name == "loginwindow"
                   for p in (line.split(None, 1) for line in answer.stdout.splitlines()))

    def fingers(self) -> int | None:
        """The account's enrolled fingers, None where bioutil does not name the account: its
        output's form is documented nowhere that was read."""
        answer = self.hand.run(["sudo", "bioutil", "-c", "-s"])
        found = re.search(rf"User\s+{self.uid}\s*:\s*(\d+)", answer.stdout)
        return int(found[1]) if answer.returncode == 0 and found else None

    def results(self, home: Path) -> dict:
        """Runs 1 to 3 from this account's log, run 4 from the controller account's."""
        mine = parse(self.hand.path.read_text())
        found = {k: v for k, v in mine.items() if k[0] != RUNS["4"]}
        theirs = str(home / LOG_DIR / f"{NAME}.log")
        if self.hand.run(self.as_c("test", "-e", theirs), show=False).returncode == 0:
            answer = self.hand.run(self.as_c("cat", theirs), show=False)
            self.hand.expect(answer.returncode == 0, f"{theirs} can be read", answer.stderr.strip())
            found.update({k: v for k, v in parse(answer.stdout).items() if k[0] == RUNS["4"]})
        return found

    def place_copy(self) -> None:
        shared = self.a.shared
        try:
            os.mkdir(shared, 0o755)
        except FileExistsError:
            pass
        there = os.lstat(shared)
        self.hand.expect(stat.S_ISDIR(there.st_mode) and there.st_uid == os.geteuid()
                         and not there.st_mode & 0o022,
                         f"{shared} is a directory only this account writes", "",
                         f"look at it (ls -ld {shared}) and remove it")
        os.chmod(shared, 0o755)
        self.hand.on_exit(self.remove_copy, f"{shared}: removed unless run 4 is still to come")
        for name in COPIED:
            (shared / name).unlink(missing_ok=True)
            shutil.copyfile(Path(__file__).resolve().parent / name, shared / name)
            os.chmod(shared / name, 0o644)

    def remove_copy(self) -> None:
        if self.keep_copy:
            return
        for name in COPIED:
            (self.a.shared / name).unlink(missing_ok=True)
        self.a.shared.rmdir()

    def sudo_run(self, run: str) -> None:
        hand, a = self.hand, self.a
        argv = self.as_c(PYTHON, str(a.shared / "touch_probe.py"), "--worker", RUNS[run],
                         "--controller", a.controller, "--wait", f"{a.wait:g}",
                         "--system-path", a.system_path)
        if run == "3":
            argv = ["sudo", "launchctl", "asuser", self.uid, *argv]
        hand.begin(f"run {run}", RUNS[run])

        def attempt() -> dict:
            self.sudo()
            hand.say("WATCH FOR: a Touch ID dialog after the line `decrypting NOW`")
            code = hand.stream(argv, cwd="/")
            results = parse("\n".join(hand.streamed))
            hand.expect((RUNS[run], "any-biometry") in results, "the run gave its result lines",
                        f"exit {code}")
            return results

        asked(hand, attempt, RUNS[run])

    def by_hand_log_in(self) -> None:
        a = self.a
        self.next = f"""
NEXT, by you (about 5 minutes). The menu names are those of Apple's pages for macOS 27, not tried:
  1. If there is no user menu in the menu bar: Apple menu > System Settings > Menu Bar, and turn
     on Fast User Switching.
  2. In that menu choose the account {a.controller} (shown by its full name) and type its password.
     Its desktop appears; skip every Apple Account step. Do NOT log your own account out.
  3. There: Apple menu > System Settings > Touch ID & Password > Add Fingerprint, one finger.
     (A Mac keeps at most five fingerprints in all.)
  4. Switch back to your own account with the same menu. Do NOT log {a.controller} out.
  5. Here, run the same command again:  {self.again}"""
        self.hand.note = "this stage is done; follow NEXT above, then the same command"

    def by_hand_own_session(self) -> None:
        a = self.a
        short = shlex.join(["python3", str(a.shared / "touch_probe.py"), *self.account])
        self.next = f"""
NEXT, by you (about 3 minutes):
  1. Switch to the account {a.controller} (the user menu in the menu bar).
  2. There open Terminal and type:  {short}
     WATCH FOR: after `decrypting NOW`, maybe a Touch ID dialog. It asks what you saw and ends
     with RESULT: PASS.
  3. Switch back to your own account without logging {a.controller} out.
  4. Here, run the same command again:  {self.again}"""
        self.keep_copy = True
        self.hand.note = "this stage is done; follow NEXT above, then the same command"

    def summary(self, results: dict, answer: str | None) -> None:
        hand = self.hand
        hand.begin("results")
        for (run, access), what in sorted(results.items()):
            hand.say(f"result {run} {access}: {what}")
        if (RUNS["1"], "none") in results and not works(results, "1"):
            if results[(RUNS["1"], "none")] == "works":
                hand.say("meaning of run 1: `none` works and any-biometry does not: the enclave is "
                         "reached, the finger was the obstacle there")
            else:
                hand.say("meaning of run 1: `none` fails: the sudo-started context itself, or an "
                         "account never logged in")
        if answer:
            hand.say(f"meaning: {MEANING[answer]}")
            hand.note = f"the answer is known: {answer}"

    def stages(self, home: Path) -> None:
        """Every run this stage can show, until the answer is known or a person must act."""
        hand = self.hand
        self.place_copy()  # first: its cleanup also removes what an earlier stage left
        results = self.results(home)
        if verdict(results):
            return
        logged_in = self.logged_in()
        self.sudo()
        fingers = self.fingers()
        hand.begin("stage")
        hand.say(f"the account {self.a.controller} is logged in: {'yes' if logged_in else 'no'}")
        known = "bioutil does not say" if fingers is None else fingers
        hand.say(f"fingers enrolled for it: {known}")
        hand.say("this script runs in your account's session, not in the controller's own")
        if not done(results, "1"):
            if logged_in:
                hand.say("run 1 is not shown: it needs the account not logged in")
            else:
                self.sudo_run("1")
                results = self.results(home)
                if verdict(results):
                    return
        # Asked also where bioutil says none: what it shows of another account was not tried.
        if logged_in and not fingers:
            fingers = int(hand.ask(f"Did you add a fingerprint in the account {self.a.controller}? "
                                   "(y or n)").lower() in ("y", "yes"))
        if not logged_in or not fingers:
            self.by_hand_log_in()
            return
        for run in ("2", "3"):
            if not done(results, run):
                self.sudo_run(run)
                results = self.results(home)
                if verdict(results):
                    return
        if not done(results, "4"):
            self.by_hand_own_session()

    def body(self) -> None:
        for line in INTRO.splitlines():
            self.hand.say(line)
        home = self.preconditions()
        self.sudo()
        if self.a.again:
            theirs = str(home / LOG_DIR / f"{NAME}.log")
            if self.hand.run(self.as_c("test", "-e", theirs), show=False).returncode == 0:
                self.hand.run(self.as_c("mv", theirs, f"{theirs}.old-{stamp()}"))
        self.stages(home)
        results = self.results(home)
        self.summary(results, verdict(results))
        if self.next:
            self.hand.say(self.next)


# -- the controller account's own session ----------------------------------------------------


def own_session(hand: Hand, a) -> None:
    for line in INTRO.splitlines():
        hand.say(line)
    hand.begin("run 4", "in the controller account's own session")
    console = hand.out(["stat", "-f", "%Su", "/dev/console"])
    hand.expect(console == a.controller and not os.environ.get("SUDO_USER"),
                "this Terminal is in the controller account's own session",
                f"at the screen: {console}",
                f"switch to the account {a.controller}, open Terminal there, run the command again")

    def attempt() -> dict:
        lines: list[str] = []

        def say(text: str) -> None:
            lines.append(text)
            hand.say(text)

        probe(say, RUNS["4"], a)
        return parse("\n".join(lines))

    asked(hand, attempt, RUNS["4"])
    hand.say("\nNEXT: switch back to your own account WITHOUT logging this one out, and run the "
             "probe's command there again")
    hand.note = "run 4 is done; switch back and run the command in your own account"


def stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--controller", default=CONTROLLER,
                        help="the controller account (default %(default)s)")
    parser.add_argument("--again", action="store_true", help="set the earlier results aside")
    parser.add_argument("--wait", type=float, default=90.0,
                        help="seconds a Touch ID dialog is waited for (default %(default)s)")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    parser.add_argument("--shared", type=Path, default=SHARED, help=argparse.SUPPRESS)
    system_path_option(parser)
    parser.add_argument("--worker", choices=list(RUNS.values()), help=argparse.SUPPRESS)
    a = parser.parse_args()
    refuse_agent()
    if a.worker:
        os.chdir("/")
        probe(lambda text: print(text, flush=True), a.worker, a)
        return 0
    a.log_dir = a.log_dir.resolve() if a.log_dir else passwd_home() / LOG_DIR
    log = a.log_dir / f"{NAME}.log"
    if a.again and log.exists():
        log.rename(log.with_name(f"{log.name}.old-{stamp()}"))
    hand = Hand(NAME, a.log_dir, one_file=True)
    hand.header({"controller": a.controller})
    os.chdir("/")  # what runs as the controller starts in a directory that account can enter
    if pwd.getpwuid(os.geteuid()).pw_name == a.controller:
        return hand.main(lambda: own_session(hand, a))
    operator = Operator(hand, a)
    return hand.main(operator.body)


if __name__ == "__main__":
    sys.exit(main())

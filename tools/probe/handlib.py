"""What the operator's hand scripts of the Mac share: one log, a result line, cleanup on every exit.

Stdlib only and Python 3.9 (the interpreter macOS ships with its command line tools): these
scripts run before `fundament` is installed. A script is copied to the Mac together with this
module, which sits beside it.

The rules every script keeps: it refuses where an agent session runs it (`CLAUDECODE`), checks its
preconditions before it changes anything, writes ONE log under `~/Library/Logs/fundament/`, ends
the log with `RESULT: PASS` (a note in parentheses where a dry run has one) or
`RESULT: STOPPED at "<step>": <reason>`, runs its cleanups on every
exit (an error, Ctrl-C, a TERM), and never writes a secret, a key or a passphrase into the log:
what a person must see, such as the words age makes, appears on the terminal only (a child that
inherits the terminal), and every line that is logged is cut of what looks like a value. A command
during which a passphrase may be asked goes through `Hand.asks`: the typed bytes go from the
terminal to the program that asks and never pass a script.

What runs as the controller account gets a PATH of its own (`own_path`), never the caller's,
which sudo can hand over: a program the caller can change would run as the controller.
"""

from __future__ import annotations

import argparse
import datetime
import os
import platform
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

# Beside the script, in this order: what the controller account's set-up installs for the
# account's own use (store_closing.py runs there).
SCRIPTS = ("handlib.py", "controller_account.py", "install_release.py", "store_closing.py",
           "controller_check.py")
LOG_DIR = Path("Library/Logs/fundament")
# After the account's own bin: the system's directories, then Homebrew's, for what macOS has
# none of (git-crypt, age, uv), so nothing there stands in for a system program. What an
# administrator can change under /opt/homebrew is the accepted limit
# (doc/adr/controller-keeps-its-tools-under-homebrews-prefix.md).
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"

# In front of a command for `Hand.asks` whose standard output is wanted too: both come back on
# standard error, and sudo keeps the terminal as its standard output.
BOTH_ON_STDERR = ["sh", "-c", 'exec "$@" >&2', "sh"]

CUTS = [
    (
        re.compile(
            # Not cut: age's reason after `could not read passphrase:`, and a record's name.
            r"""(?<!could not read )(?<!falls_to_the_)"""
            r"""((?:auth)?token|password|passwd|passphrase|secret|ticket)"""
            r"""(["']?\s*[:=]\s*["']?)[^"'\s,&}]+""",
            re.I,
        ),
        r"\1\2[cut]",
    ),
    (re.compile(r"AGE-(?:PLUGIN-[A-Z]+-|SECRET-KEY-)[A-Z0-9]+"), "[cut]"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "[cut]"),
]


class Stop(Exception):
    """A step differs from what it must show, or cannot be done."""

    def __init__(self, reason: str, hint: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.hint = hint


def passwd_home() -> Path:
    """The account's own home, not $HOME: the store anchors at the passwd home too."""
    return Path(pwd.getpwuid(os.geteuid()).pw_dir)


def own_path(home: Path, system: str = SYSTEM_PATH) -> str:
    """The PATH of what runs in the account whose home is `home`."""
    return f"{home / '.local' / 'bin'}{os.pathsep}{system}"


def system_path_option(parser) -> None:
    """For the scripts' tests, whose stand-ins lie in a directory of their own."""
    parser.add_argument("--system-path", default=SYSTEM_PATH, help=argparse.SUPPRESS)


def unread(argv: list[str], done: subprocess.CompletedProcess) -> Stop:
    """A command answered in a shape no script reads: name it and what it printed."""
    printed = " / ".join((done.stdout + "\n" + done.stderr).split("\n")).strip(" /")
    return Stop(f"`{' '.join(argv)}` gave an answer this script cannot read: exit "
                f"{done.returncode}, printed: {printed or 'nothing'}")


def dscl(hand: Hand, record: str, key: str, *, show: bool = True) -> str | None:
    """One attribute of a directory record, None where the record or the attribute is missing.

    A missing attribute is `No such key: <key>`, which can come on stderr with exit 0 and an
    empty stdout. A value with spaces or lines starts on the line after `<key>:`, and an
    attribute of the native kind has its prefix before the name."""
    argv = ["dscl", ".", "-read", record, key]
    done = hand.run(argv, show=show)
    out = done.stdout.strip()
    missing = f"No such key: {key}"
    if out == missing or (not out and done.returncode == 0):
        return None
    if done.returncode != 0 and any(word in done.stdout + done.stderr
                                    for word in (missing, "eDSRecordNotFound")):
        return None
    found = re.match(rf"(?:dsAttrType\w+:)?{re.escape(key)}:(.*)\Z", out, re.S)
    if done.returncode != 0 or not found:
        raise unread(argv, done)
    return found.group(1).strip()


def account_home(hand: Hand, account: str) -> Path:
    """An account's home as the directory service has it (`~name` needs the account known to
    this process's passwd view; dscl is the Mac's own answer)."""
    home = dscl(hand, f"/Users/{account}", "NFSHomeDirectory", show=False)
    if not home:
        raise Stop(f"the account {account} has no home in the directory service")
    return Path(home)


def refuse_agent() -> None:
    if os.environ.get("CLAUDECODE"):
        sys.exit("refused: an agent session (CLAUDECODE is set) does not run the operator's "
                 "hand scripts; run it in a Terminal of your own")


def install_scripts(source: Path, dest: Path) -> list[Path]:
    """Copy the scripts beside this module to `dest`, mode 0700 for the directory."""
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o700)
    done = []
    for name in SCRIPTS:
        shutil.copyfile(source / name, dest / name)
        os.chmod(dest / name, 0o700)
        done.append(dest / name)
    return done


class Hand:
    """One run: its log, its current step, its cleanups."""

    def __init__(self, name: str, log_dir: Path | None = None, dry_run: bool = False,
                 tolerance: float = 15.0, to_file: bool = True, one_file: bool = False):
        """`to_file` False: the run's lines go to the terminal only, for a child of a run
        whose parent logs them (the controller account's half of the set-up). `one_file`: every
        run appends to `<name>.log`, for a script that goes on over several runs."""
        self.name = name
        self.dry_run = dry_run
        self.tolerance = tolerance
        self.step = "start"
        self.cleanups: list = []
        self.file = None
        self.path = None
        self.streamed: list[str] = []  # the lines of the last stream()
        self.note = ""  # what the result line adds to a PASS
        if to_file:
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            directory = log_dir if log_dir is not None else passwd_home() / LOG_DIR
            directory.mkdir(parents=True, exist_ok=True)
            os.chmod(directory, 0o700)
            self.path = directory / (f"{name}.log" if one_file
                                     else f"{name}-{stamp}-{os.getpid()}.log")
            self.file = open(self.path, "a", buffering=1)  # noqa: SIM115 - closed in main()
            os.chmod(self.path, 0o600)

    # -- the log -----------------------------------------------------------------------

    def say(self, text: str = "", *, plain: bool = False) -> None:
        """`plain`: not cut, for a public value wanted whole (a release's checksum)."""
        for old, new in () if plain else CUTS:
            text = old.sub(new, text)
        if self.file:
            self.file.write(text + "\n")
        print(text, flush=True)

    def begin(self, step: str, what: str = "") -> None:
        self.step = step
        self.say(f"\n## {step}" + (f": {what}" if what else ""))

    def expect(self, ok: bool, what: str, differing: str = "", hint: str = "") -> None:
        if ok:
            self.say(f"as expected: {what}")
            return
        self.say(f"DIFFERS: {what}" + (f": {differing}" if differing else ""))
        raise Stop(what + (f" ({differing})" if differing else ""), hint)

    def header(self, args: dict) -> None:
        self.say(f"# {self.name}: {datetime.datetime.now().isoformat(timespec='seconds')}")
        self.say(f"host: {platform.node()}  user: {pwd.getpwuid(os.geteuid()).pw_name}  "
                 f"{platform.system()} {platform.mac_ver()[0] or platform.release()}")
        self.say("python: " + platform.python_version())
        for key, value in args.items():
            self.say(f"{key}: {value}")
        if self.dry_run:
            self.say("dry run: nothing is changed; each change reads `would: ...`")

    # -- commands ----------------------------------------------------------------------

    def run(self, argv: list[str], *, show: bool = True, timeout: float = 600,
            stdin=subprocess.DEVNULL, new_session: bool = False, env: dict | None = None,
            cwd: str | None = None, binary: bool = False,
            input_text: str | None = None) -> subprocess.CompletedProcess:
        """Run `argv`, log it and its output; a missing program is exit 127, a timeout 124."""
        if show:
            self.say("$ " + " ".join(argv))
        try:
            done = subprocess.run(argv, capture_output=True, text=not binary, timeout=timeout,
                                  stdin=stdin if input_text is None else None,
                                  input=input_text, start_new_session=new_session, check=False,
                                  env={**os.environ, **(env or {})}, cwd=cwd)
        except FileNotFoundError:
            done = subprocess.CompletedProcess(argv, 127, "" if not binary else b"",
                                               f"{argv[0]}: not found")
        except subprocess.TimeoutExpired:
            done = subprocess.CompletedProcess(argv, 124, "" if not binary else b"",
                                               f"timed out after {timeout} s")
        if show:
            if binary:
                self.say(f"  [{len(done.stdout)} bytes of output not shown]")
                text = done.stderr if isinstance(done.stderr, str) else done.stderr.decode(
                    "utf-8", "replace")
            else:
                text = done.stdout + done.stderr
            for line in text.splitlines():
                self.say("  " + line)
            self.say(f"  [exit {done.returncode}]")
        return done

    def stream(self, argv: list[str], *, env: dict | None = None, cwd: str | None = None) -> int:
        """A long command: its lines are logged as they come, so the person sees progress."""
        self.say("$ " + " ".join(argv))
        self.streamed = []
        try:
            proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    stdin=subprocess.DEVNULL, text=True, cwd=cwd,
                                    env={**os.environ, **(env or {})})
        except FileNotFoundError:
            self.say(f"  {argv[0]}: not found")
            return 127
        assert proc.stdout is not None
        for line in proc.stdout:
            self.streamed.append(line.rstrip("\n"))
            self.say("  " + line.rstrip("\n"))
        code = proc.wait()
        self.say(f"  [exit {code}]")
        return code

    def found(self, programs: list[str]) -> None:
        """Where each program lies on this run's PATH."""
        for name in programs:
            self.say(f"found: {name}: {shutil.which(name) or 'not on the PATH'}")

    def out(self, argv: list[str], **kw) -> str:
        return self.run(argv, **kw).stdout.strip()

    def terminal(self, argv: list[str], *, stdin=None, **kw) -> int:
        """A command that talks to the person on the terminal (a password prompt, the words age
        makes): it inherits stdin, stdout and stderr, so what it prints is shown and never
        logged. The log has the command and its exit code."""
        self.say("$ " + " ".join(argv) + "   [on the terminal, not logged]")
        code = subprocess.run(argv, stdin=stdin, check=False, **kw).returncode
        self.say(f"  [exit {code}]")
        return code

    def asks(self, argv: list[str], what: str = "") -> subprocess.CompletedProcess:
        """A command during which a program may ask for a passphrase. Its standard input and
        output stay this terminal, so the program has one to ask on, by /dev/tty or on its
        standard input; what it writes to standard error is shown, logged and returned
        (`stderr`). age writes its prompt to the terminal and its errors to standard error.
        `what` is logged for a command too long to show."""
        self.say("$ " + (what or " ".join(argv)) + "   [on this terminal]")
        said = []
        proc = subprocess.Popen(argv, stderr=subprocess.PIPE, text=True, errors="replace")
        assert proc.stderr is not None
        for line in proc.stderr:
            said.append(line)
            self.say("  " + line.rstrip("\n"))
        code = proc.wait()
        self.say(f"  [exit {code}]")
        return subprocess.CompletedProcess(argv, code, "", "".join(said))

    def would(self, what: str) -> bool:
        """True where the change is made; in a dry run it is only said."""
        if self.dry_run:
            self.say(f"would: {what}")
            return False
        self.say(f"doing: {what}")
        return True

    # -- the person --------------------------------------------------------------------

    def ask(self, question: str) -> str:
        """A person answers what only they see. The answer is logged: an empty one and
        "as expected" are answers. Never a password."""
        self.say(f"ask: {question}")
        self.say("(never type a password or a passphrase here; Enter alone is an answer)")
        if not sys.stdin.isatty():
            raise Stop("no terminal to ask on", "run it in a Terminal")
        try:
            answer = input("> ").strip()
        except EOFError:
            raise Stop("the terminal closed while a question was open") from None
        self.say(f"answer: {answer!r}")
        return answer

    def agrees(self, question: str, what: str, hint: str = "") -> str:
        """Ask; "", "y", "yes" and "as expected" are yes, anything else differs and is logged
        with its words (the text of a dialog goes in as the answer)."""
        answer = self.ask(question + " (Enter or y: as expected; else say what you saw)")
        self.expect(answer.lower() in ("", "y", "yes", "as expected"), what, answer, hint)
        return answer

    def pause(self, text: str) -> None:
        self.say(f"ask: {text} (Enter when done)")
        if not sys.stdin.isatty():
            raise Stop("no terminal to ask on", "run it in a Terminal")
        input("> ")

    # -- time and cleanup --------------------------------------------------------------

    def wait_for(self, check, what: str, tolerance: float | None = None) -> float:
        """Poll `check()` until true or the tolerance is over; the seconds it took, else Stop."""
        limit = self.tolerance if tolerance is None else tolerance
        start = time.monotonic()
        while True:
            if check():
                took = time.monotonic() - start
                self.say(f"as expected: {what} (after {took:.1f} s, tolerance {limit:g} s)")
                return took
            if time.monotonic() - start > limit:
                self.say(f"DIFFERS: {what}: not within {limit:g} s")
                raise Stop(f"{what}: not within {limit:g} s")
            time.sleep(0.25)

    def on_exit(self, fn, what: str) -> None:
        self.cleanups.append((fn, what))

    def _cleanup(self) -> None:
        while self.cleanups:
            fn, what = self.cleanups.pop()
            try:
                fn()
                self.say(f"cleanup: {what}")
            except Exception as exc:  # noqa: BLE001 - every cleanup runs, each failure is told
                self.say(f"cleanup FAILED: {what}: {exc}")

    # -- the end -----------------------------------------------------------------------

    def main(self, body) -> int:
        """Run `body`; cleanup always; the last line of the log is the result."""
        def term(signum, frame):  # a TERM ends like Ctrl-C: through the cleanups
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, term)
        result, code, hint = "PASS", 0, ""
        try:
            body()
            if self.note:
                result = f"PASS ({self.note})"
        except Stop as stop:
            result, code, hint = f'STOPPED at "{self.step}": {stop.reason}', 1, stop.hint
        except KeyboardInterrupt:
            result, code = f'STOPPED at "{self.step}": interrupted', 1
        except Exception as exc:  # noqa: BLE001 - the log must end in a result
            result, code = f'STOPPED at "{self.step}": {type(exc).__name__}: {exc}', 1
        finally:
            self._cleanup()
        if hint:
            self.say(f"next: {hint}")
        self.say(f"RESULT: {result}")
        if self.file:
            self.file.close()
            print(f"\nthe log: {self.path}", flush=True)
        return code

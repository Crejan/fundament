"""`fundament secret hold`: a script's whole run on one opening of the store.

A throwaway store as `init-store` makes it, closed between runs by a passphrase copy of its
key, and `fundament` run on a pseudo-terminal of its own, as the operator's session is. The
passphrase is asked by the real `age` where it is installed, and always by a stand-in that asks
as `age` does.
"""

from __future__ import annotations

import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import home_guard
import pytest
from stand_in import stand_in

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")

PASSPHRASE = "made-up-words-for-a-throwaway-store"
PROMPT = b"Enter passphrase:"
HEADER = b"\0GITCRYPT\0"
REFS = ["account/idp-bind/password", "account/svc-bind/password",
        "account/access-exporter/password"]

# `age -d FILE` as age 1.3.2 asks (internal/term): /dev/tty, else standard input where that is a
# terminal. Here the "wrapped" file is the key itself.
ASKING_AGE = f'''#!/usr/bin/env python3
import os, sys, termios
try:
    fd = os.open("/dev/tty", os.O_RDWR)
except OSError:
    if not os.isatty(0):
        sys.exit("age: error: standard input is not a terminal, and /dev/tty is not available")
    fd = 0
as_it_was = termios.tcgetattr(fd)
quiet = termios.tcgetattr(fd)
quiet[3] &= ~termios.ECHO  # age shows nothing of what is typed
termios.tcsetattr(fd, termios.TCSANOW, quiet)
os.write(fd, b"Enter passphrase: ")
typed = b""
try:
    while not typed.endswith(b"\\n"):
        typed += os.read(fd, 1) or b"\\n"
finally:
    termios.tcsetattr(fd, termios.TCSANOW, as_it_was)
if typed.strip() != b"{PASSPHRASE}":
    sys.exit("age: error: incorrect passphrase")
sys.stdout.buffer.write(open(sys.argv[-1], "rb").read())
'''

# Its standard input becomes the controlling terminal of a session of its own, then the command,
# with a terminal's signals: a test run started in the background hands them down ignored.
ON_A_TERMINAL = ("import os, signal, sys; os.login_tty(0); "
                 "[signal.signal(n, signal.SIG_DFL) for n in "
                 "(signal.SIGHUP, signal.SIGINT, signal.SIGQUIT)]; "
                 "os.execvp(sys.argv[1], sys.argv[1:])")


class Terminal:
    """A program on a pseudo-terminal of its own, and everything the terminal showed."""

    def __init__(self, argv: list[str], env: dict[str, str], cwd: Path) -> None:
        self.master, slave = os.openpty()
        self.process = subprocess.Popen([sys.executable, "-c", ON_A_TERMINAL, *argv],
                                        stdin=slave, env=env, cwd=cwd)
        os.close(slave)
        self.shown = b""

    def _read(self) -> bool:
        """What is there now; False once nothing holds the terminal's other end."""
        if self.master < 0:
            return False
        if select.select([self.master], [], [], 0.05)[0]:
            try:
                chunk = os.read(self.master, 4096)
            except OSError:
                return False
            self.shown += chunk
            return bool(chunk)
        return True

    def expect(self, text: bytes, count: int = 1, seconds: float = 60) -> None:
        deadline = time.monotonic() + seconds
        while self.shown.count(text) < count:
            assert time.monotonic() < deadline and self._read(), (text, self.shown)

    def type(self, line: str) -> None:
        os.write(self.master, line.encode())

    def answer(self, passphrase: str = PASSPHRASE, count: int = 1) -> None:
        self.expect(PROMPT, count)
        self.type(passphrase + "\n")

    def end(self, seconds: float = 90) -> int:
        deadline = time.monotonic() + seconds
        while self.process.poll() is None:
            assert time.monotonic() < deadline, self.shown
            if not self._read():
                time.sleep(0.05)
        while self.master >= 0 and select.select([self.master], [], [], 0)[0] and self._read():
            pass
        return self.process.returncode

    def close(self) -> None:
        if self.master >= 0:
            os.close(self.master)
            self.master = -1

    def stop(self) -> None:
        self.close()
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()


class Site:
    """A site in a repository of its own and its store, closed between runs."""

    def __init__(self, home: Path, age: str) -> None:
        self.home = home
        self.directory = home / "repo" / "example"
        self.store = home / ".config" / "fundament" / "secrets" / "example.example.org"
        self.work = home / "work"
        bin_ = home / "bin"
        for path in (self.work, bin_):
            path.mkdir()
        (bin_ / "fundament.py").write_text(
            "import sys\nfrom fundament_cli import main\nsys.exit(main())\n")
        # `fundament` on PATH, its home pinned to the test's as home_guard pins it.
        shim = stand_in(bin_ / "fundament",
                        f'#!/bin/sh\nexec {shlex.quote(sys.executable)} '
                        f'{shlex.quote(home_guard.__file__)} "$(dirname "$0")/fundament.py" "$@"\n')
        self.fundament = str(shim)
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("GIT_", "FUNDAMENT_")) and k != "CLAUDECODE"}
        self.env.update(HOME=str(home), PATH=f"{bin_}{os.pathsep}{self.env['PATH']}",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
        if age == "stand-in":
            stand_in(bin_ / "age", ASKING_AGE)
        self._make(real=age == "age")

    def run(self, *argv: str | Path, cwd: Path | None = None) -> None:
        subprocess.run([str(a) for a in argv], cwd=cwd or self.work, env=self.env, check=True,
                       capture_output=True, stdin=subprocess.DEVNULL, timeout=120)

    def _make(self, *, real: bool) -> None:
        shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example",
                        self.directory)
        with open(self.directory / "site.yml", "a") as handle:
            handle.write("secrets: {type: git-crypt}\n")
        self.run("git", "init", "-q", "--template=", "-b", "main", cwd=self.directory.parent)
        self.run("git", "add", "-A", cwd=self.directory.parent)
        self.run("git", "commit", "-qm", "site", cwd=self.directory.parent)
        remote = self.home / "remote.git"
        self.run("git", "init", "-q", "--bare", "--template=", remote)
        self.run(self.fundament, "secret", "init-store", "--site", self.directory,
                 "--remote", remote)
        with open(self.store / ".gitattributes", "a") as handle:
            handle.write("key.passphrase.age !filter !diff\n")
        key = self.work / "store.key"
        self.run("git-crypt", "export-key", key, cwd=self.store)
        wrapped = self.store / "key.passphrase.age"
        if real:
            age = Terminal(["age", "-p", "-o", str(wrapped), str(key)], self.env, self.work)
            try:
                age.expect(b"Enter passphrase")
                age.type(PASSPHRASE + "\n")
                age.expect(b"Confirm passphrase")
                age.type(PASSPHRASE + "\n")
                assert age.end() == 0, age.shown
            finally:
                age.stop()
            key.unlink()
        else:
            key.rename(wrapped)
        self.run("git", "add", ".gitattributes", wrapped.name, cwd=self.store)
        self.run("git", "commit", "-qm", "store: key under a passphrase", cwd=self.store)
        self.run("git", "push", "-q", cwd=self.store)
        self.run("git-crypt", "lock", cwd=self.store)
        assert self.closed()

    def closed(self) -> bool:
        """Ciphertext in the checkout and no key left in the git dir."""
        keys = self.store / ".git" / "git-crypt" / "keys"
        return (self.store / ".fundament-store").read_bytes().startswith(HEADER) and not (
            keys.is_dir() and any(keys.iterdir()))

    def closes_within(self, seconds: float = 30) -> bool:
        deadline = time.monotonic() + seconds
        while not self.closed() and time.monotonic() < deadline:
            time.sleep(0.1)
        return self.closed()

    def secret(self, op: str, *args: str) -> str:
        return shlex.join(["fundament", "secret", op, "--site", str(self.directory), *args])

    def hold(self, script: str) -> list[str]:
        return [self.fundament, "secret", "hold", "--site", str(self.directory), "--",
                "sh", "-ec", script]


@pytest.fixture(params=["stand-in", "age"])
def site(request, tmp_path):
    if request.param == "age" and shutil.which("age") is None:
        pytest.skip("age is not installed")
    return Site(tmp_path, request.param)


@pytest.fixture
def terminal(site):
    opened: list[Terminal] = []

    def start(argv: list[str]) -> Terminal:
        opened.append(Terminal(argv, site.env, site.work))
        return opened[-1]
    yield start
    for one in opened:
        one.stop()


def wait_for(path: Path, seconds: float = 60) -> str:
    deadline = time.monotonic() + seconds
    while not (path.exists() and path.read_text().endswith("\n")):
        assert time.monotonic() < deadline, path
        time.sleep(0.05)
    return path.read_text().strip()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# How the held script is ended, and the status `hold` then ends with.
ENDS = {"its exit": 0, "a failure": 7, "a signal to the command": -signal.SIGTERM,
        "Ctrl-C": -signal.SIGINT, "TERM to the holder": -signal.SIGTERM,
        "HUP to the holder": -signal.SIGHUP, "the terminal closed": -signal.SIGHUP}


@pytest.mark.parametrize("end", ENDS)
def test_a_held_script_opens_the_store_once_and_leaves_it_closed_at_every_end(site, terminal,
                                                                              end):
    held = site.work / "held"
    # Six calls of the product cost the test most of its time, and one end proves that they
    # share the opening; the other ends only need the store open until they come.
    calls = [*(site.secret("init", ref) for ref in REFS), site.secret("status"),
             site.secret("exists", REFS[0]), site.secret("list")] if end == "its exit" else []
    last = {"its exit": "exit 0", "a failure": "exit 7",
            "a signal to the command": "kill -TERM $$"}.get(end, "exec sleep 60")
    run = terminal(site.hold("\n".join([*calls, f"echo $$ > {held}", last])))
    run.answer()
    pid = int(wait_for(held))
    if last == "exec sleep 60":
        assert not site.closed()
        if end == "Ctrl-C":
            run.type("\x03")
        elif end == "the terminal closed":
            run.close()
        else:
            run.process.send_signal(signal.SIGTERM if end.startswith("TERM") else signal.SIGHUP)
    assert run.end() == ENDS[end], run.shown
    # At once, with no wait for a watcher: `hold` itself closes before it ends.
    assert site.closed(), run.shown
    assert not alive(pid)
    assert PASSPHRASE.encode() not in run.shown
    if end != "the terminal closed":
        assert run.shown.count(PROMPT) == 1, run.shown  # with its calls, one opening
        assert b"the git-crypt store is closed" in run.shown


def test_an_interrupt_sent_to_the_holder_alone_is_the_commands_to_answer(site, terminal):
    """The terminal sends Ctrl-C to both; the holder passes none on, and holds as long as its
    command runs."""
    held, go = site.work / "held", site.work / "go"
    run = terminal(site.hold(f"echo $$ > {held}\nwhile [ ! -e {go} ]; do sleep 0.1; done"))
    run.answer()
    wait_for(held)
    run.process.send_signal(signal.SIGINT)
    time.sleep(0.5)
    assert run.process.poll() is None and not site.closed()
    go.touch()
    assert run.end() == 0 and site.closed(), run.shown


def test_a_killed_holder_leaves_the_closing_to_its_watcher(site, terminal):
    """SIGKILL: the store is closed under the command, which goes on; what it then calls asks
    anew, and closes at its own end."""
    holder, go, code = site.work / "holder", site.work / "go", site.work / "code"
    script = (f"echo $PPID > {holder}\nwhile [ ! -e {go} ]; do sleep 0.1; done\n"
              f"{site.secret('list')} && echo 0 > {code} || echo $? > {code}")
    # A shell leads the session, as the operator's does, so the holder's death hangs up nothing.
    run = terminal(["sh", "-c", f"{shlex.join(site.hold(script))}; echo ended $?; "
                    f"while [ ! -e {code} ]; do sleep 0.1; done"])
    run.answer()
    os.kill(int(wait_for(holder)), signal.SIGKILL)
    run.expect(b"ended 137")
    assert site.closes_within(), run.shown
    go.touch()
    run.answer(count=2)
    assert wait_for(code) == "0", run.shown
    assert run.end() == 0 and site.closed(), run.shown


def test_a_command_under_a_hold_opens_nothing_and_a_hold_inside_it_closes_nothing(site,
                                                                                terminal):
    inner = shlex.join([site.fundament, "secret", "hold", "--site", str(site.directory), "--",
                        "true"])
    run = terminal(site.hold(f"{inner}\n{site.secret('list')}"))
    run.answer()
    assert run.end() == 0 and site.closed(), run.shown
    assert run.shown.count(PROMPT) == 1
    assert b"the command exited 0; the git-crypt store is still open" in run.shown


@pytest.mark.parametrize("refusal", ["no terminal", "an agent's session", "a wrong passphrase",
                                     "no such program", "no command", "TERM at the prompt"])
def test_a_hold_that_cannot_open_runs_nothing_and_leaves_the_store_closed(site, terminal,
                                                                          refusal):
    ran = site.work / "ran"
    argv = site.hold(f"touch {ran}")
    if refusal == "no terminal":
        done = subprocess.run(argv, env=site.env, cwd=site.work, stdin=subprocess.DEVNULL,
                              capture_output=True, start_new_session=True, timeout=60,
                              check=False)
        code, shown = done.returncode, done.stderr
    else:
        if refusal == "an agent's session":
            site.env["CLAUDECODE"] = "1"
        elif refusal == "no such program":
            argv = [*argv[:argv.index("--") + 1], "no-such-program-here"]
        elif refusal == "no command":
            argv = argv[:argv.index("--")]
        run = terminal(argv)
        if refusal == "a wrong passphrase":
            run.answer("not-the-words")
        elif refusal == "TERM at the prompt":
            run.expect(PROMPT)
            run.process.send_signal(signal.SIGTERM)
        code, shown = run.end(), run.shown
        if refusal not in ("a wrong passphrase", "TERM at the prompt"):
            assert PROMPT not in shown
    want = {"no such program": 2, "no command": 2, "TERM at the prompt": 128 + signal.SIGTERM}
    assert code == want.get(refusal, 4), shown
    assert not ran.exists()
    assert site.closes_within()


def test_the_commands_words_are_its_own(site, terminal):
    """Options and a `--` after the first `--` reach the command as they stand."""
    said = site.work / "said"
    run = terminal([site.fundament, "secret", "--site", str(site.directory), "hold", "--",
                    "sh", "-c", f'printf "%s " "$@" > {said}', "sh", "--site", "--", "-h"])
    run.answer()
    assert run.end() == 0, run.shown
    assert said.read_text() == "--site -- -h "

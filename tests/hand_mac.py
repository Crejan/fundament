"""A stand-in Mac for the flow tests of the operator's hand scripts (tools/probe/controller_*.py,
store_closing.py, store_end.py, touch_probe.py): one program the tests link under the names of the
Mac's commands (dscl, sudo, sysadminctl, id, uname, sw_vers, ps, stat, launchctl, bioutil, uv,
make) and of the tools the store uses (git-crypt, age, age-plugin-se, fundament). It models what
the scripts read and write, not a Mac: the directory service is a few files, sudo runs what follows
its options as the caller, the store's lock is the sentinel file's first bytes, and `fundament`
opens and closes it the way the custody does (a holder per run, a watcher that locks after its run
is killed, a status that finds an open store nobody holds).

`age -d` of a passphrase asks as age 1.3.2 does (internal/term): on /dev/tty, else on standard
input where that is a terminal, else not at all; the prompt and what is typed go through a real
pseudo-terminal, the script's controlling one. `sudo` can be made to change what is not known about
the real one on the Mac (state `sudo-terminal`): `no-open`, the controller's processes cannot open
the terminal by name and have only what they were handed; `one-at-a-time`, of two sudo processes
running on one terminal neither command can read from it. Both are suppositions, not observations:
the scripts must ask under each.

What only a real Mac shows stays unverified: macOS's own dialogs and sysadminctl, sudo's PATH,
timestamp and pseudo-terminal, who may open whose terminal, the Secure Enclave, the touch from
another account.
"""

from __future__ import annotations

import fcntl
import os
import pty
import select
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

from stand_in import stand_in

COMMANDS = ["dscl", "sudo", "sysadminctl", "id", "uname", "sw_vers", "ps", "uv", "make",
            "git-crypt", "age", "age-plugin-se", "fundament", "ssh", "ssh-agent", "ssh-add",
            "stat", "launchctl", "bioutil"]
HEADER = b"\x00GITCRYPT\x00" + b"\x00" * 6
PLAIN = b'{"format": 1, "site": "example"}'
PASSPHRASE = "right-made-up-words"  # the program's own, below
WRONG = "wrong-made-up-words"

PROGRAM = r'''#!/usr/bin/env python3
import os, subprocess, sys, time
from pathlib import Path

me = Path(sys.argv[0])
name = me.name
bin_dir = me.parent
state = bin_dir / "state"
args = sys.argv[1:]
HEADER = b"\x00GITCRYPT\x00" + b"\x00" * 6
PLAIN = b'{"format": 1, "site": "example"}'
PASSPHRASE = "right-made-up-words"


def read(key, default=None):
    path = state / key
    return path.read_text().strip() if path.exists() else default


def pop(key):
    """The first line of a state file, taken out of it."""
    path = state / key
    lines = path.read_text().splitlines() if path.exists() else []
    if not lines:
        return None
    path.write_text("\n".join(lines[1:]) + ("\n" if lines[1:] else ""))
    return lines[0]


def note(key, text):
    with open(state / key, "a") as out:
        out.write(text + "\n")


def alive(pid):
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def age_error(text):
    print(f"age: error: {text}", file=sys.stderr)
    print("age: report unexpected or unhelpful errors at https://filippo.io/age/report",
          file=sys.stderr)
    sys.exit(1)


def ask_passphrase():
    """age's way to the person: /dev/tty, else a terminal on standard input; no echo."""
    import termios

    asked = len((read("asked") or "").split())  # prompts so far, in this test
    if read("age-before-asking") and asked >= int(read("asks-first", "0")):
        age_error(read("age-before-asking"))
    note("asked", "once")
    if read("sudo-terminal") == "one-at-a-time":
        time.sleep(0.5)  # a second sudo of a pipeline is there by now
        if len([p for p in (read("sudo-live") or "").split() if alive(p)]) > 1:
            age_error("could not read passphrase: input/output error")
    try:
        fd = os.open("/dev/tty", os.O_RDWR)
    except OSError as exc:
        if not os.isatty(0):
            age_error("could not read passphrase: standard input is not a terminal, and "
                      f"/dev/tty is not available: {exc}")
        fd = 0
    cooked = termios.tcgetattr(fd)
    silent = list(cooked)
    silent[3] &= ~termios.ECHO
    termios.tcsetattr(fd, termios.TCSANOW, silent)
    try:
        os.write(fd, b"Enter passphrase: ")
        typed = b""
        while not typed.endswith(b"\n"):
            byte = os.read(fd, 1)
            if not byte:
                break
            typed += byte
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, cooked)
    return typed.decode().rstrip("\n")


def terminal():
    try:
        os.close(os.open("/dev/tty", os.O_RDWR))
    except OSError:
        return os.isatty(0)
    return True


def sentinel():
    return Path(read("checkout")) / ".fundament-store"


def is_open():
    return not sentinel().read_bytes().startswith(b"\x00GITCRYPT")


def holders():
    path = state / "holders"
    return [p for p in (path.read_text().split() if path.exists() else []) if alive(p)]


# The kind of run a Secure Enclave key is used in: by sudo, under launchctl asuser, or neither.
context = os.environ.get("STAND_IN_CONTEXT", "own")

if name == "stat":
    import pwd
    print(read("console") or pwd.getpwuid(os.getuid()).pw_name)
elif name == "launchctl":
    if args[:1] == ["asuser"]:
        env = {**os.environ, "STAND_IN_CONTEXT": "asuser"}
        sys.exit(subprocess.run(args[2:], env=env, check=False).returncode)
    print("Aqua")
elif name == "bioutil":
    if not read("bioutil-silent"):
        print(f"User {os.getuid()}: {read('fingers', '0')} biometric template(s)")
elif name == "uname":
    print("Darwin")
elif name == "sw_vers":
    print("15.1" if args[:1] == ["-productVersion"] else "ProductName: macOS\nProductVersion: 15.1")
elif name == "id":
    if args[:1] == ["-Gn"]:
        print(read("groups", "staff admin"))
    elif args[:1] == ["-u"]:
        print(os.getuid())
elif name == "dscl":
    record, key = args[2], args[3]
    if record == "/Groups/admin":
        print("GroupMembership: " + read("admins", "root operator"))
    else:
        value = read("dscl-" + key)
        if read("dscl-UniqueID") is None:
            print("<dscl_cmd> DS Error: -14136 (eDSRecordNotFound)", file=sys.stderr)
            sys.exit(56)
        if value is None:  # exit 0, stdout empty: macOS 27.2.1, recorded 2026-12-07
            stream = sys.stdout if read("no-such-key-on-stdout") else sys.stderr
            print(f"No such key: {key}", file=stream)
        else:
            print(f"{key}: {value}")
elif name == "sysadminctl":
    if args[:1] == ["-secureTokenStatus"]:
        sys.exit(0)
    if read("sysadminctl-fails"):
        sys.exit(1)
    home = Path(read("new-home"))
    home.mkdir(mode=0o755, exist_ok=True)
    (state / "dscl-UniqueID").write_text("503\n")
    (state / "dscl-NFSHomeDirectory").write_text(str(home) + "\n")
elif name == "sudo":
    env = dict(os.environ)
    rest = list(args)
    while rest and rest[0].startswith("-"):
        flag = rest.pop(0)
        if flag in ("-k", "-v"):
            sys.exit(0)
        if flag == "-V":
            print("Sudo version 1.9.0 (stand-in)")
            sys.exit(0)
        if flag == "-u":
            user = rest.pop(0)
            env["LOGNAME"] = env["USER"] = user
            env.setdefault("STAND_IN_CONTEXT", "sudo")
        if flag == "-H":
            env["HOME"] = read("controller-home")
    note("sudo-calls", " ".join(args))
    note("sudo-live", str(os.getpid()))
    alone = read("sudo-terminal") == "no-open"  # a session of its own has no /dev/tty
    # A parent that reaps, as sudo is: a killed command is not a zombie the custody still sees.
    sys.exit(subprocess.run(rest, env=env, check=False,
                            start_new_session=alone).returncode)
elif name == "ps" and "uid=,comm=" in args:
    window = "/System/Library/CoreServices/loginwindow.app/Contents/MacOS/loginwindow"
    print(f"0 {window}")
    if read("logged-in"):
        print(f"{os.getuid()} {window}")
elif name == "ps":
    for line in (state / "procs").read_text().splitlines() if (state / "procs").exists() else []:
        pid = line.split()[0]
        if alive(pid):
            print(f"{pid} {os.getuid()} {line.split(None, 1)[1]}")
elif name == "uv":
    print(read("bin-dir"))
elif name == "make":
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                            check=True).stdout.strip()
    target = Path(read("bin-dir")) / "fundament"
    target.write_text(f'#!/bin/sh\necho "fundament 0.7.0 (built from {commit})"\n')
    target.chmod(0o755)
elif name in ("ssh", "ssh-agent", "ssh-add"):
    pass
elif name == "age-plugin-se":
    if args[:1] == ["--version"]:
        print("age-plugin-se 0.1")
    else:
        out = args[args.index("-o") + 1]
        access = next(a.split("=", 1)[1] for a in args if a.startswith("--access-control="))
        if access == "any-biometry" and context in read("keygen-fails", "").split():
            print("age-plugin-se: error: Authentication failure")
            sys.exit(255)
        Path(out).write_text(f"# access control: {access}\n# public key: age1se1qabcdef0123\n"
                             "AGE-PLUGIN-SE-1SECRETSECRET\n")
        print("Public key: age1se1qabcdef0123", file=sys.stderr)
elif name == "git-crypt":
    if args[:2] == ["export-key", "-"]:
        sys.stdout.write("KEYBYTES")
    elif args[:1] == ["status"]:
        print(read("crypt-status", "    encrypted: a\nnot encrypted: .gitattributes"))
    elif args[:2] == ["unlock", "-"]:
        if sys.stdin.read() != "KEYBYTES":
            print("git-crypt: error: key is not for this repository", file=sys.stderr)
            sys.exit(1)
        Path(".fundament-store").write_bytes(PLAIN)
elif name == "age":
    if args[:1] == ["--version"]:
        print("v1.2.0")
    elif args[0] == "-p":
        if sys.stdin.read() != "KEYBYTES":
            sys.exit(1)
        wrapped = "age-encryption.org/v1\n-> scrypt abc 18\nbody\n"
        Path(args[args.index("-o") + 1]).write_text(wrapped)
        print('age: using autogenerated passphrase "WORD-WORD-WORD"', file=sys.stderr)
    elif args[0] == "-r":
        data = sys.stdin.read()
        if data == "probe\n":
            Path(args[args.index("-o") + 1]).write_text("sealed probe")
            sys.exit(0)
        if data != "KEYBYTES":
            sys.exit(1)
        Path(args[args.index("-o") + 1]).write_text("age-encryption.org/v1\n-> piv-p256 x\nbody\n")
    elif args[0] == "-d":
        if Path(args[-1]).read_text() == "sealed probe":  # touch_probe.py's throwaway key
            biometry = "any-biometry" in Path(args[2]).read_text()
            if biometry and context not in read("se-works", "").split():
                print("age: error: Authentication failure", file=sys.stderr)
                sys.exit(1)
            print("probe")
        elif "-i" in args:  # the touch
            if read("touch-refused"):
                print("age: error: touch refused", file=sys.stderr)
                sys.exit(1)
            sys.stdout.write("KEYBYTES")
        else:
            if ask_passphrase() != PASSPHRASE:
                age_error("incorrect passphrase")
            sys.stdout.write("KEYBYTES")
elif name == "fundament":
    sub = args[0]
    if sub == "--version":
        print("fundament 0.7.0 (built from abc1234def)")
    elif sub == "controller":  # check's lines; the real command's: tests/cli
        checkout = read("checkout")
        url = subprocess.run(["git", "-C", checkout, "remote", "get-url", "origin"],
                             capture_output=True, text=True, check=True).stdout.strip()
        where, mode = read("clone-where", "fresh"), read("clone-mode", "0700")
        automation = read("automation-key", "is in the store")
        print("ok: converge settings: the defaults (no " + read("controller-home")
              + "/.config/fundament/secrets/converge/site.example.org.toml): state s, output o")
        print(("ok" if where == "fresh" else "finding") + f": store clone: {checkout}, remote "
              f"{url}, upstream origin/main, {where}, unlocked, mode {mode}")
        print(("ok" if automation == "is in the store" else "finding")
              + f": automation key: site/automation-key {automation}")
        sys.exit(int(read("check-exit", "1")))
    elif sub == "secret":
        checkout = read("checkout")
        if not holders() and not is_open():
            if read("touch", "ok") == "ok":
                note("touches", "touch")
            else:  # the product's fallback; tests/secret_store has the real one
                if not terminal():
                    print("git-crypt: locked: closed; the unlock command failed and there is no "
                          "terminal to type the passphrase on")
                    sys.exit(4)
                print("fundament: the unlock command failed; the passphrase opens the store "
                      "instead, or press Ctrl-C", file=sys.stderr, flush=True)
                fallback = subprocess.run(
                    ["age", "-d", str(Path(checkout) / "key.passphrase.age")],
                    stdin=None if os.isatty(0) else subprocess.DEVNULL, stdout=subprocess.PIPE,
                    check=False)
                if fallback.returncode != 0:
                    print("fundament: the store stays closed", file=sys.stderr)
                    sys.exit(4)
            sentinel().write_bytes(PLAIN)
        elif not holders():
            print("the store was open and no run held it (a run was killed, or closing between "
                  "runs is new here); using it and closing it at the end", file=sys.stderr)
        print(f"git-crypt: usable {checkout}; closed between runs")
        if not holders():
            sentinel().write_bytes(HEADER)
    elif sub == "converge":
        needs_touch = not is_open()
        if needs_touch:
            if read("touch", "ok") != "ok":
                sys.exit(4)
            note("touches", "touch")
        note("holders", str(os.getpid()))
        note("procs", f"{os.getpid()} {me} converge --site x --check")
        watcher = (
            "# fundament_secrets.custody\n"
            "import os, sys, time\n"
            "parent, state, sentinel = sys.argv[1:4]\n"
            "def alive(p):\n"
            "    try:\n        os.kill(int(p), 0)\n    except OSError:\n        return False\n"
            "    return True\n"
            "while alive(parent):\n    time.sleep(0.1)\n"
            "time.sleep(0.2)\n"
            "open(sentinel, 'wb').write(b'\\x00GITCRYPT\\x00' + b'\\x00' * 6)\n")
        proc = subprocess.Popen([sys.executable, "-c", watcher, str(os.getpid()), str(state),
                                 str(sentinel())], start_new_session=True)
        note("procs", f"{proc.pid} python3 -c fundament_secrets.custody watcher")

        def close(*_):
            sentinel().write_bytes(HEADER)
            proc.kill()
            sys.exit(130)

        import signal
        signal.signal(signal.SIGINT, close)
        signal.signal(signal.SIGTERM, close)
        sentinel().write_bytes(PLAIN)  # last: a run seen open is registered and watched
        started = time.time()
        while True:
            time.sleep(0.1)
            if os.isatty(0) and time.time() - started > 1.5:  # a person pressed Ctrl-C
                close()
'''


class Mac:
    """A scratch Mac: the stand-in commands on a PATH of their own, the controller's home, a
    store (a bare remote and a checkout), and the answers a person would give."""

    def __init__(self, base: Path):
        self.base = base
        self.bin = base / "bin"
        self.state = self.bin / "state"
        self.state.mkdir(parents=True)
        for command in COMMANDS:
            stand_in(self.bin / command, PROGRAM)
        self.home = base / "controller-home"
        self.home.mkdir(mode=0o755)
        self.checkout = self.home / ".config" / "fundament" / "secrets" / "site.example.org"
        self.settings = self.checkout.parent / "site.example.org.toml"
        self.log_dir = base / "logs"
        self.pam = base / "sudo_local"
        self.put("dscl-UniqueID", "502")
        self.put("dscl-NFSHomeDirectory", str(self.home))
        self.put("controller-home", str(self.home))
        self.put("new-home", str(self.home))
        self.uv_bin = base / "uv-bin"  # where `make install` puts fundament: not a stand-in link
        self.uv_bin.mkdir()
        self.put("bin-dir", str(self.uv_bin))
        self.put("checkout", str(self.checkout))

    @property
    def system_path(self) -> str:
        """What the scripts take for the system's directories: the stand-ins, then the real."""
        return f"{self.bin}:/usr/bin:/bin"

    def put(self, key: str, text: str) -> None:
        (self.state / key).write_text(text + "\n")

    def drop(self, key: str) -> None:
        (self.state / key).unlink(missing_ok=True)

    def env(self, **extra: str) -> dict[str, str]:
        base = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
        return {**base, "PATH": f"{self.bin}:{os.environ['PATH']}",
                "PYTHONDONTWRITEBYTECODE": "1", "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.org", **extra}

    def git(self, cwd: Path, *args: str) -> str:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                              check=True, env={**os.environ, "GIT_AUTHOR_NAME": "t",
                                               "GIT_AUTHOR_EMAIL": "t@example.org",
                                               "GIT_COMMITTER_NAME": "t",
                                               "GIT_COMMITTER_EMAIL": "t@example.org"})
        return done.stdout.strip()

    def store(self, *, passphrase_copy: bool = False) -> Path:
        """A bare remote and a clone of it at the checkout path, unlocked (a plaintext
        sentinel). With `passphrase_copy` the remote holds key.passphrase.age, as the closing
        leaves it, and the checkout is as a clone locked would be."""
        remote = self.base / "store.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        work = self.base / "seed"
        subprocess.run(["git", "clone", "-q", str(remote), str(work)], check=True,
                       capture_output=True)
        (work / ".gitattributes").write_text("** filter=git-crypt diff=git-crypt\n"
                                             ".gitattributes !filter !diff\n")
        (work / ".fundament-store").write_bytes(HEADER if passphrase_copy else PLAIN)
        files = [".gitattributes", ".fundament-store"]
        if passphrase_copy:
            with open(work / ".gitattributes", "a") as out:
                out.write("key.passphrase.age !filter !diff\n")
            (work / "key.passphrase.age").write_text("age-encryption.org/v1\n-> scrypt a 18\nb\n")
            files.append("key.passphrase.age")
        self.git(work, "add", *files)
        self.git(work, "commit", "-q", "-m", "seed")
        self.git(work, "push", "-q", "origin", "HEAD:main")
        self.checkout.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "-q", str(remote), str(self.checkout)], check=True,
                       capture_output=True)
        self.git(self.checkout, "branch", "-q", "--set-upstream-to=origin/main", "main")
        if passphrase_copy:
            (self.checkout / ".fundament-store").write_bytes(HEADER)
        return remote

    def sentinel_open(self) -> bool:
        return not (self.checkout / ".fundament-store").read_bytes().startswith(b"\x00GITCRYPT")

    def run(self, script: Path, *args: str, answers: list[str] | None = None,
            typed: list[str] | None = None, env: dict[str, str] | None = None,
            timeout: float = 120):
        """The script on a terminal of its own (stdin and stderr are a pty, its controlling
        one): what it prints on stdout, what appears on the terminal, the exit code. `answers`
        are typed at once, `typed` one line each time age's passphrase prompt appears."""
        master, slave = pty.openpty()
        proc = subprocess.Popen([sys.executable, str(script), *args], stdin=slave,
                                stdout=subprocess.PIPE, stderr=slave, text=True,
                                env=self.env(**(env or {})), cwd=str(self.base),
                                start_new_session=True,
                                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(slave)
        for answer in answers or []:
            os.write(master, (answer + "\n").encode())
        shown = b""
        typed, sent = list(typed or []), 0
        deadline = time.time() + timeout
        chunks: list[str] = []
        reader = threading.Thread(target=lambda: chunks.append(proc.stdout.read()))
        reader.start()
        while proc.poll() is None and time.time() < deadline:
            ready, _, _ = select.select([master], [], [], 0.1)
            if ready:
                try:
                    shown += os.read(master, 4096)
                except OSError:
                    break
            if typed and shown.count(b"Enter passphrase: ") > sent:
                os.write(master, (typed.pop(0) + "\n").encode())
                sent += 1
        proc.wait(timeout=5)
        reader.join(5)
        out = "".join(chunks)
        try:
            while select.select([master], [], [], 0.05)[0]:
                shown += os.read(master, 4096)
        except OSError:
            pass
        os.close(master)
        return proc.returncode, out, shown.decode("utf-8", "replace")

    def last_log(self) -> str:
        logs = sorted(self.log_dir.glob("*.log"), key=lambda p: p.stat().st_mtime)
        return logs[-1].read_text() if logs else ""

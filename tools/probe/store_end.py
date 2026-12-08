#!/usr/bin/env python3
"""End a store clone in the operator's account (doc/operate/new-controller.md, "End a store clone
in the operator's account"). Removing cannot be undone.

Run in the operator's own account, on the Mac, in the product's checkout:

    python3 tools/probe/store_end.py --site <site dir> [--controller <account>] [--dry-run]

--site is the site directory of the controller account's clone. The store's name, the controller's
checkout and its remote come from `fundament controller check` there, which opens the store: the
touch dialog or the passphrase prompt is on this terminal.

Nothing is removed unless all three hold: the controller's clone is usable and level with the
remote; a log of controller_check.py in this account records property 6 for that clone, no older
than the last change of key.passphrase.age; the old clone has no commit, stash, file or worktree of
its own. Then the paths are listed and one question is asked. --dry-run ends after the list.
It looks under ~/.config/fundament/secrets only: no download, password manager or backup. One log
under ~/Library/Logs/fundament/, which names refs and paths, never a key or a passphrase.
"""

from __future__ import annotations

import argparse
import json
import os
import pwd
import re
import shlex
import shutil
import signal
import sys
import time
from pathlib import Path

from controller_check import PROPERTIES
from handlib import (
    BOTH_ON_STDERR,
    LOG_DIR,
    Hand,
    Stop,
    account_home,
    own_path,
    passwd_home,
    refuse_agent,
    system_path_option,
)

# What `fundament controller check` prints (tests/cli/test_controller_cli.py holds these to it).
CLONE_LINE = re.compile(r"^ok: store clone: (?P<checkout>/.+?), remote (?P<remote>.+), "
                        r"upstream \S+, fresh, unlocked, mode 0700$", re.M)
STORE_NAME = re.compile(r"^(?:ok|finding): converge settings: .*?/secrets/converge/"
                        r"(?P<key>[A-Za-z0-9][A-Za-z0-9._-]*)(?:\+[^/\s]+)?\.toml\b", re.M)
AUTOMATION_LINE = re.compile(r"^ok: automation key: ", re.M)
RECORD = f"RECORD: {PROPERTIES['6']}: as expected"
# A settings line that puts the clone or a wrapping somewhere else.
NAMES_A_PATH = re.compile(r"""(?:^|[{.,\s])["']?(checkout|unlock|unlock_fallback)["']?\s*=""")
KEY_HEADER = b"\x00GITCRYPTKEY"
# They would point git away from the clone the checks are about.
GIT_REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                 "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE")


def own_touch(line: str, identity: Path, wrapped: Path) -> bool:
    """The `unlock` line store_closing.py writes: its two files are the ones removed anyway."""
    found = re.fullmatch(r"\s*unlock\s*=\s*(\[.*\])\s*", line)
    try:
        argv = json.loads(found.group(1)) if found else None
    except ValueError:
        return False
    return (isinstance(argv, list) and len(argv) == 5 and str(argv[0]).split("/")[-1] == "age"
            and argv[1:] == ["-d", "-i", str(identity), str(wrapped)])


class End:
    def __init__(self, hand: Hand, a):
        self.hand, self.a = hand, a
        self.base = a.home / ".config" / "fundament" / "secrets"
        self.theirs = ""  # the controller's checkout
        self.remote = ""
        self.key = ""
        self.found: list[tuple[Path, str]] = []  # what goes: the path and what it is

    def as_c(self, *argv: str) -> list[str]:
        return ["sudo", "-u", self.a.controller, "-H", "env", f"PATH={self.a.path}", *argv]

    def answer(self, argv: list[str], what: str, *, show: bool = True) -> str:
        """The output of a command a condition rests on; one that fails decides nothing."""
        done = self.hand.run(argv, show=show)
        if done.returncode != 0:  # one line: the log ends in the result
            raise Stop(f"{what}: `{shlex.join(argv)}` exited {done.returncode}: "
                       + " / ".join(done.stderr.split("\n")).strip(" /"))
        return done.stdout.strip()

    def preconditions(self) -> None:
        hand, a = self.hand, self.a
        hand.begin("preconditions")
        hand.expect(os.geteuid() != 0, "not run as root")
        hand.found(["git", "git-crypt", "sudo"])
        hand.expect(shutil.which("git") is not None and shutil.which("sudo") is not None,
                    "git and sudo are on the PATH")
        theirs = account_home(hand, a.controller)
        hand.expect(pwd.getpwuid(os.geteuid()).pw_name != a.controller
                    and a.home.resolve() != theirs.resolve(),
                    "this is your own account, not the controller's", "",
                    "the controller's clone stays; run it in the account that has the old one")
        a.path = own_path(theirs, a.system_path)
        a.fundament = a.fundament or str(theirs / ".local" / "bin" / "fundament")
        hand.say("sudo asks for your password here, on the terminal, if it asks at all")
        hand.expect(a.site.is_absolute() and hand.terminal(self.as_c("test", "-d", str(a.site)))
                    == 0, "--site is a directory, as the controller account sees it", str(a.site))

    def controller_clone(self) -> None:
        hand, a = self.hand, self.a
        hand.begin("condition 1", "the controller's clone is usable and level with the remote")
        hand.say("the check opens the store: expect the touch dialog, or age's passphrase prompt "
                 "on this terminal")
        done = hand.asks(self.as_c(*BOTH_ON_STDERR, a.fundament, "controller", "check", "--site",
                                   str(a.site)))
        hand.expect(done.returncode in (0, 1), "`fundament controller check` ran",
                    f"exit {done.returncode}")
        clone, name = CLONE_LINE.search(done.stderr), STORE_NAME.search(done.stderr)
        hand.expect(clone is not None, "`ok: store clone:` with fresh, unlocked, mode 0700", "",
                    "the check's `store clone` line above names what differs and its fix; do it "
                    "in the controller account, then run this again")
        hand.expect(AUTOMATION_LINE.search(done.stderr) is not None, "`ok: automation key:`", "",
                    "the check's own line names the fix")
        hand.expect(name is not None, "the check names the store (its converge settings line)")
        self.theirs, self.remote = clone.group("checkout"), clone.group("remote")
        self.key = name.group("key")
        hand.say(f"the store: {self.key}; the controller's clone {self.theirs}; remote "
                 f"{self.remote}")

    def add(self, path: Path, what: str) -> None:
        if not os.path.lexists(path) or any(path == known for known, _ in self.found):
            return
        self.hand.expect(not path.is_symlink(), f"{path} is no symbolic link",
                         "removing it would leave what it points to",
                         "remove the link and what it points to by hand, or put the file itself "
                         "there, then run this again")
        self.found.append((path, what))

    def lies_here(self) -> None:
        hand, base, key = self.hand, self.base, self.key
        hand.begin("what lies here", f"of the store {key} under {base}")
        clone, settings = base / key, base / f"{key}.toml"
        identity, wrapped = base / f"{key}.se-identity", base / f"{key}.key.se.age"
        text = settings.read_text(errors="replace") if settings.is_file() else ""
        # The names only: a command line of the operator's own stays out of the log.
        elsewhere = [found.group(1) for line in text.splitlines()
                     if not line.lstrip().startswith("#")
                     and (found := NAMES_A_PATH.search(line))
                     and not own_touch(line, identity, wrapped)]
        hand.expect(not elsewhere, "the settings name no checkout or unlock command of their own",
                    ", ".join(elsewhere),
                    f"this script removes at the default paths only: move the clone to {clone} "
                    f"and the wrapping's files to {wrapped} and {identity}, take those lines out "
                    f"of {settings}, then run this again")
        self.add(clone, "the clone of the store: its key and, while unlocked, every value")
        hand.expect(clone.resolve() != Path(self.theirs).resolve(),
                    "the clone here is not the controller's", str(clone))
        self.add(settings, "the store's settings of this account")
        self.add(base / f"{key}.key", "an exported key")
        self.add(wrapped, "the key wrapped for a touch")
        self.add(identity, "the handle of that touch")
        held = clone / ".git" / "git-crypt" / "keys" / "default"
        own = held.read_bytes() if held.is_file() else None
        for file in sorted(base.iterdir()) if base.is_dir() else []:
            if file.is_symlink() or not file.is_file():
                continue
            with open(file, "rb") as handle:
                if handle.read(len(KEY_HEADER)) != KEY_HEADER:
                    continue
            # Compared, never printed.
            if own is not None and file.read_bytes() == own:
                self.add(file, "an exported key (the same key as the clone's)")
            elif not any(file == known for known, _ in self.found):
                hand.say(f"stays: {file}, a git-crypt key this script cannot tie to this store")
        name = key.split(".")[0]  # a release before kept a store under the bare site name
        for old in (base / name, base / f"{name}.toml", base / f"{name}.key"):
            if os.path.lexists(old):
                hand.say(f"stays: {old}, under the bare site name; if it is this store's, give it "
                         f"the name {key} and run this again")
        hand.say(f"found {len(self.found)} path(s)")

    def passphrase_proven(self) -> None:
        hand, a = self.hand, self.a
        hand.begin("condition 2", "the passphrase is proven, since its file last changed")
        again = shlex.join(["python3", "tools/probe/controller_check.py", "--controller",
                            a.controller, "--site", str(a.site), "--checkout", self.theirs,
                            "--properties", "6"])
        newest = None
        # The names carry the run's local time, so the last in order is the newest.
        for log in sorted(a.log_dir.glob("controller-check-*.log")):
            stamp = re.fullmatch(r"controller-check-(\d{8}-\d{6})-\d+\.log", log.name)
            lines = log.read_text(errors="replace").splitlines()
            if stamp and RECORD in lines and f"checkout: {self.theirs}" in lines:
                newest = log, time.mktime(time.strptime(stamp.group(1), "%Y%m%d-%H%M%S"))
        hand.expect(newest is not None,
                    f"a log in {a.log_dir} records property 6 for {self.theirs}", "",
                    f"make the record, in the product's checkout: {again}")
        log, recorded = newest
        hand.say(f"the record: {log}")
        git = self.as_c("git", "-C", self.theirs)
        hand.expect(hand.run([*git, "cat-file", "-e", "HEAD:key.passphrase.age"]).returncode == 0,
                    "the store holds key.passphrase.age", "",
                    "close the store first (store_closing.py in the controller account), then "
                    f"{again}")
        changed = self.answer([*git, "log", "-1", "--format=%ct", "HEAD", "--",
                               "key.passphrase.age"], "when key.passphrase.age last changed")
        hand.expect(changed.isdigit() and int(changed) <= recorded,
                    "the record is younger than the last change of key.passphrase.age",
                    "the file changed after it", f"make the record again: {again}")

    def nothing_lacking(self) -> None:
        hand = self.hand
        hand.begin("condition 3", "the old clone holds nothing the remote lacks")
        clone = self.base / self.key
        if not os.path.lexists(clone):
            hand.say(f"no clone at {clone}: nothing to compare")
            return
        dotgit = clone / ".git"
        hand.expect(dotgit.is_dir() and not dotgit.is_symlink(),
                    "a clone with its git directory inside it", str(clone),
                    "a worktree or a linked git directory keeps the key elsewhere")
        hand.expect((clone / ".fundament-store").is_file(), "it is a fundament store", str(clone))
        git = ["git", "--no-optional-locks", "-C", str(clone)]
        top = self.answer([*git, "rev-parse", "--show-toplevel"], "the clone's top")
        common = self.answer([*git, "rev-parse", "--git-common-dir"], "the clone's git directory")
        hand.expect(Path(top).resolve() == clone.resolve()
                    and (clone / common).resolve() == dotgit.resolve(),
                    "git reads this clone and no other", f"{top}, {common}")
        trees = self.answer([*git, "worktree", "list", "--porcelain"], "its worktrees")
        count = sum(line.startswith("worktree ") for line in trees.splitlines())
        hand.expect(count == 1, "no second worktree", f"{count} worktrees")
        hand.expect(not self.answer([*git, "stash", "list"], "its stashes"), "no stash")
        hand.expect(not self.answer([*git, "status", "--porcelain", "--untracked-files=all",
                                     "--ignored"], "its files"),
                    "no changed, untracked or ignored file", "the lines above",
                    "put what is of use into the store from the controller, delete the rest")
        mine = self.answer([*git, "rev-list", "--all", "--reflog", "HEAD"], "its commits",
                           show=False).split()
        # The controller's HEAD is the remote's tip (condition 1), so its history is on the
        # remote. No URL is compared: two accounts may name one remote in two forms, and a clone
        # of any other store fails here too.
        there = set(self.answer(self.as_c("git", "-C", self.theirs, "rev-list", "HEAD"),
                                "the commits of the controller's clone", show=False).split())
        lacking = [commit for commit in mine if commit not in there]
        for commit in lacking[:20]:
            hand.run([*git, "log", "-n", "1", "--format=%h %cs %s", commit])
        hand.expect(bool(mine) and not lacking,
                    f"each of its {len(mine)} commits is on the remote (one that only a reflog "
                    "names counts too)", f"{len(lacking)} not in the controller's clone",
                    "a write the store could not push is pushed by its next write (`fundament "
                    "secret`), which checks it for plaintext first; then pull in the controller "
                    "account")

    def remove(self) -> None:
        hand = self.hand
        hand.begin("what will be removed")
        for path, what in self.found:
            hand.say(f"  {path}\n      {what}")
        for left in (self.base / "converge" / f"{self.key}.toml",
                     self.a.home / ".local" / "state" / "fundament" / self.key):
            if left.exists():
                hand.say(f"stays (no secret): {left}")
        hand.say("Removing cannot be undone. Afterwards the ways into the store are the "
                 f"controller's clone {self.theirs}, any new clone of {self.remote} with the "
                 "passphrase, and an exported key kept elsewhere. Where no touch is set up in the "
                 "controller account, the passphrase opens its clone too: lose it, with no "
                 "exported key kept, and nobody opens the store again. An exported key listed "
                 "above that is to be kept goes to its custody before you answer.")
        if hand.dry_run:
            for path, _what in self.found:
                hand.would(f"remove {path}")
            hand.note = "dry run: nothing was removed"
            return
        hand.begin("remove")
        if hand.ask("Type remove to remove the paths above; anything else stops.") != "remove":
            raise Stop("not confirmed: nothing was removed")
        # Not stopped in the middle: half a clone would pass none of the checks of a second run.
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(signum, signal.SIG_IGN)
        # The clone last: while anything else is left, its key still says which files are copies.
        for path, _what in reversed(self.found):
            hand.say(f"removing {path}")
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
            except OSError as exc:
                hand.say(f"  {exc}")
                break
        left = [str(path) for path, _what in self.found if os.path.lexists(path)]
        hand.expect(not left, "the listed paths are gone", "still there: " + ", ".join(left))
        hand.say("In this account, `make init` in the site directory now has `finding: store "
                 "clone:` and `finding: automation key:`: expected, follow neither fix.")

    def body(self) -> None:
        self.preconditions()
        self.controller_clone()
        self.lies_here()
        if not self.found:
            self.hand.say(f"nothing of the store {self.key} lies under {self.base}")
            return
        self.passphrase_proven()
        self.nothing_lacking()
        self.remove()


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site", required=True, type=Path,
                        help="the site directory in the controller account's clone")
    parser.add_argument("--controller", default="controller",
                        help="the controller account (default %(default)s)")
    parser.add_argument("--dry-run", action="store_true",
                        help="check and list, remove nothing")
    parser.add_argument("--fundament", help="the controller account's fundament (default "
                        "<its home>/.local/bin/fundament)")
    parser.add_argument("--log-dir", type=Path, help="this run's log, and where the hand check's "
                        "records are read (default ~/Library/Logs/fundament)")
    system_path_option(parser)
    parser.add_argument("--home", type=Path, help=argparse.SUPPRESS)
    a = parser.parse_args()
    refuse_agent()
    a.home = a.home or passwd_home()
    a.log_dir = a.log_dir.resolve() if a.log_dir else a.home / LOG_DIR
    for name in GIT_REDIRECTS:
        os.environ.pop(name, None)
    hand = Hand("store-end", a.log_dir, a.dry_run)
    hand.header({"controller": a.controller, "site": a.site, "home": a.home})
    os.chdir("/")  # what runs as the controller starts in a directory that account can enter
    return hand.main(End(hand, a).body)


if __name__ == "__main__":
    sys.exit(main())

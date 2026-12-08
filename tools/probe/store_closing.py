#!/usr/bin/env python3
"""Close the store between runs (doc/operate/new-controller.md, "Close the store between runs").

Run in the controller account, in a Terminal of your own, with the store unlocked:

    python3 store_closing.py [--key <site>.<base domain>] [--site <site dir>] [--dry-run]

Two wrappings of the store's key, made in this order:
  1. the passphrase copy: `key.passphrase.age` at the root of the store's repository, committed
     and pushed. age makes the ten words itself and prints them on the terminal ONCE; they are in
     no log.
  2. the Secure Enclave wrapping: an identity file and the wrapped key beside the store's settings
     file, and the `unlock` setting in it (a touch per run).
It refuses where `key.passphrase.age` or an `unlock` setting is already there. --dry-run checks
every precondition and says what it would do. One log under ~/Library/Logs/fundament/.
Programs are looked up on a PATH of the account's own bin and the system's, not the caller's.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from handlib import (
    BOTH_ON_STDERR,
    Hand,
    own_path,
    passwd_home,
    refuse_agent,
    system_path_option,
)

WRAPPED = "key.passphrase.age"
ATTRIBUTES_LINE = f"{WRAPPED} !filter !diff"
COMMIT_MESSAGE = "store: key under a passphrase"
CRYPT_HEADER = b"\x00GITCRYPT\x00"
UNLOCK_SETTING = re.compile(r"^\s*unlock(_fallback)?\s*=", re.M)


def with_unlock(text: str, argv: list[str]) -> str:
    """The settings file's text with `unlock = [...]` inside its `[git-crypt]` table."""
    entry = "unlock = [" + ", ".join(json.dumps(item) for item in argv) + "]\n"
    if text and not text.endswith("\n"):
        text += "\n"
    header = re.search(r"^\[git-crypt\][ \t]*(#.*)?\n", text, re.M)
    if header:
        return text[: header.end()] + entry + text[header.end():]
    return text + ("\n" if text else "") + "[git-crypt]\n" + entry


def git(hand: Hand, checkout: Path, *args: str, show: bool = True):
    return hand.run(["git", "-C", str(checkout), *args], show=show)


def pipe(hand: Hand, checkout: Path, first: list[str], second: list[str]) -> None:
    """`first | second` with the key between them: it passes from process to process and is
    never in this script's memory, an argument or the log."""
    hand.say("$ " + " ".join(first) + " | " + " ".join(second))
    left = subprocess.Popen(first, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=checkout)
    right = subprocess.Popen(second, stdin=left.stdout, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, cwd=checkout)
    assert left.stdout is not None
    left.stdout.close()
    _, right_err = right.communicate()
    left_err = left.stderr.read() if left.stderr else b""
    left.wait()
    for line in (left_err + right_err).decode("utf-8", "replace").splitlines():
        hand.say("  " + line)
    hand.say(f"  [exit {left.returncode} | {right.returncode}]")
    hand.expect(left.returncode == 0 and right.returncode == 0, " ".join(second[:2]) + " ended 0")


def preconditions(hand: Hand, a, paths: dict[str, Path]) -> None:
    hand.begin("preconditions")
    hand.expect(os.geteuid() != 0, "not run as root")
    hand.found(["git", "git-crypt", "age", "age-plugin-se"])
    missing = [p for p in ("git", "git-crypt", "age", "age-plugin-se") if shutil.which(p) is None]
    hand.expect(not missing, "git, git-crypt, age and age-plugin-se are on the PATH",
                ", ".join(missing), "brew install " + " ".join(missing))
    checkout = paths["checkout"]
    hand.expect((checkout / ".git").exists(), f"{checkout} is a git checkout", "",
                "--checkout names the store's clone")
    hand.expect(checkout.stat().st_uid == os.geteuid(), "the checkout is this account's")
    for name in ("checkout", "settings", "identity", "wrapped"):
        hand.expect("secrets" in paths[name].parts, f"{name} lies below a directory named secrets",
                    str(paths[name]), "the store refuses a path off that rule")
    sentinel = checkout / ".fundament-store"
    head = sentinel.read_bytes()[:10] if sentinel.is_file() else b""
    hand.expect(bool(head) and head != CRYPT_HEADER, "the store exists and is unlocked",
                "no sentinel" if not head else "it is locked",
                f"unlock it first, in {checkout}: age -d key.passphrase.age | git-crypt "
                "unlock -, or git-crypt unlock with the exported key file")
    hand.expect(not git(hand, checkout, "status", "--porcelain").stdout.strip(),
                "the store's tree is clean")
    upstream = git(hand, checkout, "rev-parse", "--abbrev-ref", "@{u}")
    hand.expect(upstream.returncode == 0, "the branch tracks a remote", upstream.stderr.strip())
    hand.expect(git(hand, checkout, "fetch", "origin").returncode == 0, "git fetch")
    counts = git(hand, checkout, "rev-list", "--left-right", "--count",
                 "@{u}...HEAD").stdout.split()
    hand.expect(counts == ["0", "0"], "the store is level with its remote",
                " behind/ahead: " + "/".join(counts),
                f"git -C {checkout} pull --ff-only, or git -C {checkout} push, first")
    # The refusals: what this script made is never made twice.
    attrs = checkout / ".gitattributes"
    hand.expect(not (checkout / WRAPPED).exists()
                and not git(hand, checkout, "ls-files", WRAPPED, show=False).stdout.strip(),
                f"{WRAPPED} is not there yet", "",
                "the passphrase copy exists; nothing is made twice")
    hand.expect(not (attrs.is_file() and ATTRIBUTES_LINE in attrs.read_text().splitlines()),
                ".gitattributes does not name the passphrase copy yet")
    settings = paths["settings"]
    hand.expect(not (settings.is_file() and UNLOCK_SETTING.search(settings.read_text())),
                "the settings file has no unlock setting yet", str(settings))
    hand.expect(not paths["identity"].exists() and not paths["wrapped"].exists(),
                "no identity file or wrapped key is there yet", "",
                "a wrapping exists; remove both files only if you know it is not in use")
    if not hand.dry_run:
        hand.expect(sys.stdin.isatty() and sys.stderr.isatty(),
                    "a terminal is here: the words age makes appear on it", "",
                    "run it in a Terminal, not from a script")


def passphrase_copy(hand: Hand, a, checkout: Path) -> None:
    hand.begin("passphrase copy", f"{WRAPPED} at the root of the store, pushed")
    if not hand.would(f"append '{ATTRIBUTES_LINE}' to .gitattributes; git-crypt export-key - | "
                      f"age -p -o {WRAPPED}; commit; push"):
        return
    attrs = checkout / ".gitattributes"
    before = attrs.read_text() if attrs.is_file() else None
    state = {"committed": False}

    def undo() -> None:
        if state["committed"]:
            return
        (checkout / WRAPPED).unlink(missing_ok=True)
        if before is None:
            attrs.unlink(missing_ok=True)
        else:
            attrs.write_text(before)

    hand.on_exit(undo, "the passphrase copy's files taken back unless committed")
    attrs.write_text((before or "") + ("" if not before or before.endswith("\n") else "\n")
                     + ATTRIBUTES_LINE + "\n")
    hand.say("Leave the passphrase prompt EMPTY: age then makes ten words and shows them once, "
             "on this terminal, not in the log, as")
    hand.say('    age: using autogenerated passphrase "word-word-...-word"')
    hand.say("The passphrase is what stands between the quotes, the hyphens included.")
    exporter = subprocess.Popen(["git-crypt", "export-key", "-"], stdout=subprocess.PIPE,
                                cwd=checkout)
    code = hand.terminal(["age", "-p", "-o", WRAPPED], stdin=exporter.stdout, cwd=checkout)
    assert exporter.stdout is not None
    exporter.stdout.close()
    hand.expect(exporter.wait() == 0 and code == 0, "git-crypt export-key | age -p ended 0")
    head = (checkout / WRAPPED).read_bytes()[:200]
    hand.expect(head.startswith(b"age-encryption.org/v1") and b"-> scrypt" in head,
                f"{WRAPPED} is an age file under a passphrase")
    hand.pause("write the passphrase down NOW, exactly as age printed it (the ten words joined "
               "by hyphens, without the quotes), where the administrators keep the store's key (a "
               "shared password group, paper in a safe), nowhere on this Mac; it is typed exactly "
               "so, is not shown again and is not in the log")
    hand.expect(git(hand, checkout, "add", ".gitattributes", WRAPPED).returncode == 0, "git add")
    staged = set(git(hand, checkout, "diff", "--cached", "--name-only").stdout.split())
    hand.expect(staged == {".gitattributes", WRAPPED}, "exactly the two files are staged",
                " ".join(sorted(staged)))
    hand.expect(git(hand, checkout, "commit", "-q", "-m", COMMIT_MESSAGE).returncode == 0,
                "git commit")
    state["committed"] = True
    pushed = git(hand, checkout, "push")
    hand.expect(pushed.returncode == 0, "git push", "",
                f"the commit is made here; push it by hand (`git -C {checkout} push`), "
                "this script refuses a second run")
    attr = git(hand, checkout, "check-attr", "filter", "--", WRAPPED).stdout.strip()
    hand.expect(attr.endswith("unspecified"), f"git-crypt does not cover {WRAPPED}", attr)


def touch(hand: Hand, a, paths: dict[str, Path]) -> None:
    hand.begin("touch", "the Secure Enclave wrapping and the unlock setting")
    checkout, settings = paths["checkout"], paths["settings"]
    identity, wrapped = paths["identity"], paths["wrapped"]
    age = shutil.which("age") or "age"
    argv = [age, "-d", "-i", str(identity), str(wrapped)]
    if not hand.would(f"age-plugin-se keygen -> {identity}; the key wrapped for it -> {wrapped}; "
                      f"unlock = {json.dumps(argv)} in {settings}"):
        return
    state = {"done": False}

    def undo() -> None:
        if not state["done"]:
            identity.unlink(missing_ok=True)
            wrapped.unlink(missing_ok=True)

    hand.on_exit(undo, "identity file and wrapped key taken back unless the setting is written")
    done = hand.run(["age-plugin-se", "keygen", "--access-control=any-biometry", "-o",
                     str(identity)])
    hand.expect(done.returncode == 0 and identity.is_file(), "age-plugin-se made the identity")
    os.chmod(identity, 0o600)
    found = re.search(r"age1se1[0-9a-z]+", done.stdout + done.stderr)
    hand.expect(found is not None, "keygen printed the age1se1... recipient")
    pipe(hand, checkout, ["git-crypt", "export-key", "-"],
         ["age", "-r", found.group(0), "-o", str(wrapped)])
    hand.expect(wrapped.is_file(), "the wrapped key is written")
    os.chmod(wrapped, 0o600)

    hand.pause("a touch dialog follows: the wrapping is tried once, and you touch the sensor")
    opened = hand.run(argv, binary=True)
    exported = hand.run(["git-crypt", "export-key", "-"], binary=True, cwd=str(checkout))
    hand.expect(opened.returncode == 0 and bool(opened.stdout)
                and opened.stdout == exported.stdout,
                "the wrapping opens to the store's key", f"exit {opened.returncode}",
                "a refused touch or no age-plugin-se on the PATH: nothing is kept, run again")
    del opened, exported
    text = settings.read_text() if settings.is_file() else None
    new = with_unlock(text or "", argv)
    if text is None:
        settings.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(settings, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(new)
    else:
        part = settings.with_name(settings.name + ".part")
        part.write_text(new)
        os.chmod(part, settings.stat().st_mode & 0o7777)
        os.replace(part, settings)
    state["done"] = True
    hand.expect(UNLOCK_SETTING.search(settings.read_text()) is not None,
                f"{settings} holds the unlock setting")


def next_steps(a, checkout: Path, fundament: str) -> list[str]:
    """The hand check's and a run's command, with this account's values."""
    controller = getpass.getuser()
    check = shlex.join(["python3", "tools/probe/controller_check.py", "--controller", controller,
                        *(["--site", a.site] if a.site else []), "--checkout", str(checkout)])
    run = shlex.join(["sudo", "-u", controller, "-H", "env", f"PATH={os.environ['PATH']}",
                      fundament, "converge",
                      *(["--site", a.site] if a.site else []), "--check"])
    add = "" if a.site else (", adding --site and the site directory of this account's clone "
                             "(`pwd` there prints it)")
    return [f"Next, the hand check, in your own account, in the product's checkout: "
            f"`{check}`{add}.",
            f"A run, from your own account: `{run}`{add}.",
            "A second administrator opens the store with a clone and the passphrase, then makes "
            "the wrapping for their own Secure Enclave with this script."]


def prove(hand: Hand, a, paths: dict[str, Path]) -> None:
    hand.begin("the store now", "closed between runs")
    # The account's own, whatever else a PATH would find.
    fundament = str(a.home / ".local" / "bin" / "fundament")
    if a.site and Path(fundament).is_file() and not hand.dry_run:
        hand.say("a touch dialog follows; touch the sensor")
        done = hand.asks([*BOTH_ON_STDERR, fundament, "secret", "status", "--site", a.site])
        hand.expect("closed between runs" in done.stderr, "status says closed between runs",
                    done.stderr.strip(), "the hand check names what to look at")
    else:
        status = shlex.join([fundament, "secret", "status",
                             *(["--site", a.site] if a.site else [])])
        where = "" if a.site else " in the site directory"
        hand.say(f"to see it{where}: `{status}` (a touch; expect `git-crypt: usable "
                 f"{paths['checkout']}; closed between runs`)")
    for line in next_steps(a, paths["checkout"], fundament):
        hand.say(line)


def body(hand: Hand, a, paths: dict[str, Path]) -> None:
    preconditions(hand, a, paths)
    passphrase_copy(hand, a, paths["checkout"])
    touch(hand, a, paths)
    prove(hand, a, paths)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--key", help="<site>.<base domain>: names the default paths "
                        "(default: the one settings file this account has)")
    parser.add_argument("--checkout", type=Path, help="the store's clone (default under the key)")
    parser.add_argument("--settings", type=Path, help="the store's settings file (default "
                        "~/.config/fundament/secrets/<key>.toml)")
    parser.add_argument("--site", help="the site directory: the end proves the store with it")
    parser.add_argument("--dry-run", action="store_true", help="check, and say what would change")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    system_path_option(parser)
    parser.add_argument("--home", type=Path, help=argparse.SUPPRESS)
    a = parser.parse_args()
    refuse_agent()
    a.home = a.home or passwd_home()
    os.environ["PATH"] = own_path(a.home, a.system_path)
    base = a.home / ".config" / "fundament" / "secrets"
    if not a.key and not (a.checkout and a.settings):
        found = sorted(path.stem for path in base.glob("*.toml"))
        if a.checkout or a.settings or len(found) != 1:
            parser.error("--key, or --checkout and --settings: the key is the name of the "
                         f"store's settings file under {base} without .toml; found there: "
                         f"{', '.join(found) or 'none'}")
        a.key = found[0]
    if a.site:
        a.site = str(Path(a.site).resolve())  # the commands printed run from anywhere
    key = a.key or a.settings.stem
    settings = a.settings or base / f"{key}.toml"
    paths = {"checkout": a.checkout or base / key, "settings": settings,
             "identity": settings.parent / f"{key}.se-identity",
             "wrapped": settings.parent / f"{key}.key.se.age"}
    hand = Hand("store-closing", a.log_dir, a.dry_run)
    hand.header({"checkout": paths["checkout"], "settings": settings, "site": a.site,
                 "PATH": os.environ["PATH"]})
    return hand.main(lambda: body(hand, a, paths))


if __name__ == "__main__":
    sys.exit(main())

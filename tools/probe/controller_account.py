#!/usr/bin/env python3
"""Set up the controller account on the operator's Mac (doc/operate/new-controller.md).

Run in the operator's own account, by an administrator, in the product's checkout:

    python3 tools/probe/controller_account.py --controller <account> --commit <the pinned commit> \\
        --product-repo <url or path of the product's repository>

It checks (or, behind --create-account, creates) the standard account without an Apple ID, its home
mode 0700, `sudo -u <account> -H true`, and shows the Touch ID line for sudo (written only with
--enable-touch-id-sudo). Then, as the controller account: the release installed at the commit the
site pins, `git-crypt` and `age` present, the settings directory. It ends by printing what is
left by hand. One log; no secret is asked for here except what sudo and macOS ask on the terminal.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path

from handlib import Hand, Stop, install_scripts, refuse_agent

PAM_LINE = "auth       sufficient     pam_tid.so"
TOOLS = ["git", "make", "uv", "git-crypt", "age", "ssh", "ssh-agent", "ssh-add"]
BREW = {"git-crypt": "git-crypt", "age": "age", "uv": "uv", "make": "make"}
HAND_DIR = Path(".local/share/fundament/hand")
PRODUCT_DIR = Path(".local/share/fundament/product")
GUI_STEPS = (
    "System Settings, Users & Groups, Add User...: account type Standard (not Administrator), "
    "Full Name and Account name <controller>, a password you keep; leave Apple Account empty; "
    "then run this script again"
)


def dscl(hand: Hand, record: str, key: str) -> str | None:
    """One attribute of a directory record, None where the record or the attribute is missing."""
    done = hand.run(["dscl", ".", "-read", record, key])
    text = done.stdout.strip()
    if done.returncode != 0 or text.startswith("No such key"):
        return None
    return text.split(":", 1)[1].strip() if ":" in text else text.split(None, 1)[-1].strip()


# -- the operator's half -------------------------------------------------------------------


def preconditions(hand: Hand, a) -> None:
    hand.begin("preconditions")
    hand.expect(hand.out(["uname", "-s"]) == "Darwin", "this is a Mac", hint="run it on the Mac")
    hand.out(["sw_vers", "-productVersion"])
    me = getpass.getuser()
    hand.expect(os.geteuid() != 0, "run in the operator's own account, not as root", me)
    hand.expect(re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", a.controller) is not None,
                "the controller's name is a short account name", a.controller)
    hand.expect(a.controller != me, "the controller is not the operator's own account", me)
    groups = hand.out(["id", "-Gn"]).split()
    hand.expect("admin" in groups, "the operator's account is an administrator", " ".join(groups),
                "run it in an administrator's account")
    missing = [p for p in ("dscl", "sudo", "python3") if shutil.which(p) is None]
    hand.expect(not missing, "dscl, sudo and python3 are there", ", ".join(missing))
    hand.expect(re.fullmatch(r"[0-9a-f]{7,64}", a.commit) is not None,
                "--commit is a commit hash", a.commit)


def account(hand: Hand, a) -> Path:
    hand.begin("the account", f"a standard account {a.controller}, no Apple ID")
    record = f"/Users/{a.controller}"
    uid = dscl(hand, record, "UniqueID")
    if uid is None:
        if not a.create_account:
            raise Stop(f"the account {a.controller} does not exist",
                       GUI_STEPS.replace("<controller>", a.controller)
                       + ", or run this with --create-account")
        if hand.would(f"sudo sysadminctl -addUser {a.controller}: a standard account; the new "
                      "account's password is asked on the terminal"):
            hand.expect(hand.terminal(["sudo", "sysadminctl", "-addUser", a.controller,
                                       "-fullName", "Fundament controller", "-password", "-"]) == 0,
                        "sysadminctl made the account")
            uid = dscl(hand, record, "UniqueID")
            hand.expect(uid is not None, f"the account {a.controller} exists now")
    elif a.create_account:
        hand.say(f"the account exists already (UniqueID {uid}); --create-account does nothing")
    if uid is None:  # a dry run that would have created it
        raise Stop("dry run ends here: the account would be created", "")
    hand.expect(uid.isdigit() and int(uid) >= 501, "it is a user account, not a system one", uid)
    members = dscl(hand, "/Groups/admin", "GroupMembership") or ""
    hand.expect(a.controller not in members.split(), "it is not an administrator", members,
                "System Settings, Users & Groups: turn off 'Allow this user to administer this "
                "computer'")
    hand.expect(dscl(hand, record, "LinkedIdentity") is None, "no Apple ID is linked to it",
                hint="remove the Apple Account from the account, or make the account again")
    home = dscl(hand, record, "NFSHomeDirectory")
    hand.expect(bool(home) and Path(home).is_dir(), "its home exists", home or "",
                f"sudo createhomedir -c -u {a.controller}")
    return Path(home)


def home_mode(hand: Hand, home: Path, a) -> None:
    hand.begin("home mode", "0700, so the operator's account reads nothing of the controller's")
    mode = stat.S_IMODE(home.stat().st_mode)
    hand.say(f"{home}: mode {mode:04o}")
    if mode != 0o700 and hand.would(f"sudo chmod 700 {home}"):
        hand.expect(hand.run(["sudo", "chmod", "700", str(home)]).returncode == 0, "chmod 700")
        mode = stat.S_IMODE(home.stat().st_mode)
    if not hand.dry_run:
        hand.expect(mode == 0o700, "the home is mode 0700", f"{mode:04o}")


def sudo_as(hand: Hand, a) -> None:
    hand.begin("sudo", f"`sudo -u {a.controller} -H true` works")
    hand.say("sudo asks for your password here, on the terminal; the script never sees it")
    hand.expect(hand.terminal(["sudo", "-u", a.controller, "-H", "true"]) == 0,
                f"sudo -u {a.controller} -H true", hint="the account must be usable by sudo")


def touch_id(hand: Hand, a) -> None:
    hand.begin("touch id for sudo", "optional: the presence check of a run")
    pam = Path(a.pam_file)
    lines = pam.read_text().splitlines() if pam.is_file() else []
    if any(re.match(r"\s*auth\s+sufficient\s+pam_tid\.so", line) for line in lines):
        hand.say(f"as expected: {pam} has the pam_tid line already")
        return
    hand.say(f"{pam} has no pam_tid line; sudo asks for the password. The line would be:")
    hand.say(f"  {PAM_LINE}")
    if not a.enable_touch_id_sudo:
        hand.say(f"not written (macOS 14 and later; add --enable-touch-id-sudo, or by hand: "
                 f"echo '{PAM_LINE}' | sudo tee -a {pam})")
        return
    if hand.would(f"append the line to {pam} with sudo tee -a"):
        done = hand.run(["sudo", "tee", "-a", str(pam)], input_text=PAM_LINE + "\n")
        hand.expect(done.returncode == 0, f"the line is in {pam}")


def controller_half(hand: Hand, a, home: Path) -> str | None:
    """The controller account's half, run by sudo from a copy of these scripts it can read."""
    hand.begin("the controller's half", "the release, git-crypt and age, the settings directory")
    scratch = Path(tempfile.mkdtemp(prefix="fundament-hand-"))
    hand.on_exit(lambda: shutil.rmtree(scratch), f"removed {scratch}")
    install_scripts(Path(__file__).resolve().parent, scratch)
    os.chmod(scratch, 0o755)  # the controller must read it; no secret is in it
    for item in scratch.iterdir():
        os.chmod(item, 0o755)
    argv = ["sudo", "-u", a.controller, "-H", "env", f"PATH={os.environ.get('PATH', '')}",
            sys.executable, str(scratch / "controller_account.py"), "--as-controller",
            "--controller", a.controller, "--commit", a.commit, "--home", str(home)]
    if a.product_repo:
        argv += ["--product-repo", a.product_repo]
    if a.dry_run:
        argv.append("--dry-run")
    hand.say("sudo asks for your password here, on the terminal, if it asks at all")
    code = hand.stream(argv)
    hand.expect(code == 0, "the controller account's half ended with RESULT: PASS",
                f"exit {code}; its steps are above")
    return next((line for line in hand.streamed if line.startswith("FUNDAMENT_BIN=")), None)


def what_is_left(hand: Hand, a, bin_path: str) -> None:
    hand.begin("what is left by hand")
    hand_dir = f"/Users/{a.controller}/{HAND_DIR}"
    for line in (
        f"1. The clones and the store, in a shell as the controller account (`sudo -u "
        f"{a.controller} -H -i`): clone the site repository (`git clone` with the URL its git "
        f"host shows) and go into the site directory. A first controller then runs "
        f"`{bin_path} secret init-store`, adding --remote and the URL of the empty repository "
        f"made for the store; a second one clones and unlocks the store as 'A second "
        f"controller' in doc/operate/new-controller.md says.",
        f"2. Close the store between runs, in that shell, in the site directory (the scripts "
        f"were copied there): `python3 {hand_dir}/store_closing.py --site . --dry-run`, then "
        f"again without --dry-run. Its end prints the commands of 3 and 4 with their values.",
        "3. The hand check, in your own account, in the product's checkout: the "
        "controller_check.py command that step 2 printed.",
        "4. A run, from your own account: the converge command that step 2 printed.",
    ):
        hand.say(line)


def operator_half(hand: Hand, a) -> None:
    preconditions(hand, a)
    try:
        home = account(hand, a)
    except Stop as stop:
        if a.dry_run and "dry run ends here" in stop.reason:
            hand.say("(the rest is checked once the account exists)")
            return
        raise
    home_mode(hand, home, a)
    sudo_as(hand, a)
    touch_id(hand, a)
    found = controller_half(hand, a, home)
    bin_path = found.split("=", 1)[1] if found else f"/Users/{a.controller}/.local/bin/fundament"
    what_is_left(hand, a, bin_path)


# -- the controller account's half ---------------------------------------------------------


def installed_commit(hand: Hand, fundament: str) -> str | None:
    version = hand.out([fundament, "--version"])
    match = re.search(r"built from ([0-9a-f]{7,64})", version)
    return match.group(1) if match else None


def controller_account_half(hand: Hand, a) -> None:
    home = Path(a.home)
    hand.begin("identity", "this is the controller account, at its own home")
    hand.expect(getpass.getuser() == a.controller, f"the account is {a.controller}",
                getpass.getuser())
    hand.expect(Path(os.environ.get("HOME", "")).resolve() == home.resolve(),
                "$HOME is the account's home (sudo -H)", os.environ.get("HOME", ""))

    hand.begin("tools", "what the release's build and a run need on the PATH")
    missing = [t for t in TOOLS if shutil.which(t) is None]
    hand.expect(not missing, "git, make, uv, git-crypt, age, ssh, ssh-agent and ssh-add are on "
                "the PATH", ", ".join(missing),
                "install them in the operator's account: brew install "
                + " ".join(BREW.get(t, t) for t in missing if t in BREW))

    hand.begin("release", f"fundament at commit {a.commit} (install-release.md)")
    bin_dir = hand.out(["uv", "tool", "dir", "--bin"])
    fundament = str(Path(bin_dir) / "fundament")
    have = installed_commit(hand, fundament) if Path(fundament).exists() else None
    if have and (a.commit.startswith(have) or have.startswith(a.commit)):
        hand.say(f"as expected: fundament is installed at {have} already")
    else:
        if not a.product_repo:
            raise Stop("the release is not installed at the pinned commit and --product-repo "
                       "is not given", "run the same command again, adding --product-repo and "
                       "the URL or path of a product repository this account can read (`git "
                       "remote get-url origin` in your product checkout prints its URL)")
        checkout = home / PRODUCT_DIR
        if hand.would(f"clone or fetch {a.product_repo} into {checkout}, check out {a.commit}, "
                      "make install"):
            if (checkout / ".git").is_dir():
                hand.expect(hand.run(["git", "-C", str(checkout), "fetch", "origin"]).returncode
                            == 0, "git fetch")
            else:
                checkout.parent.mkdir(parents=True, exist_ok=True)
                hand.expect(hand.run(["git", "clone", a.product_repo, str(checkout)]).returncode
                            == 0, "git clone of the product", hint="the account needs read "
                            "access to the repository: a path or a URL it can read")
            hand.expect(hand.run(["git", "-C", str(checkout), "checkout", "--detach",
                                  a.commit]).returncode == 0, f"checkout of {a.commit}")
            hand.expect(not hand.out(["git", "-C", str(checkout), "status", "--porcelain"]),
                        "the product checkout is clean")
            hand.expect(hand.stream(["make", "install"], cwd=str(checkout)) == 0, "make install")
            have = installed_commit(hand, fundament)
            hand.expect(bool(have) and (a.commit.startswith(have) or have.startswith(a.commit)),
                        f"fundament --version names commit {a.commit}", have or "no commit named")
    hand.say(f"FUNDAMENT_BIN={fundament}")

    hand.begin("settings directory", "where the store's settings and checkout live")
    place = home / ".config" / "fundament" / "secrets"
    if not place.is_dir() and hand.would(f"mkdir {place}, mode 0700"):
        place.mkdir(parents=True, exist_ok=True)
    if place.is_dir():
        os.chmod(place, 0o700)
        hand.say(f"as expected: {place} is mode 0700")

    hand.begin("hand scripts", "the closing of the store runs in this account")
    target = home / HAND_DIR
    if hand.would(f"copy the hand scripts to {target}"):
        for path in install_scripts(Path(__file__).resolve().parent, target):
            hand.say(f"  {path}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--controller", required=True, help="the controller account's name")
    parser.add_argument("--commit", required=True, help="the product commit the site pins")
    parser.add_argument("--product-repo", help="a URL or path the controller account can clone")
    parser.add_argument("--create-account", action="store_true",
                        help="make the account with sysadminctl where it does not exist")
    parser.add_argument("--enable-touch-id-sudo", action="store_true",
                        help="write the pam_tid line for sudo (macOS 14 and later)")
    parser.add_argument("--pam-file", default="/etc/pam.d/sudo_local", help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true",
                        help="say what would change, change nothing")
    parser.add_argument("--log-dir", type=Path, help="default ~/Library/Logs/fundament")
    parser.add_argument("--as-controller", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--home", help=argparse.SUPPRESS)
    a = parser.parse_args()
    refuse_agent()
    if a.as_controller:
        hand = Hand("controller-account", dry_run=a.dry_run, to_file=False)
        return hand.main(lambda: controller_account_half(hand, a))
    hand = Hand("controller-account", a.log_dir, a.dry_run)
    hand.header({"controller": a.controller, "commit": a.commit, "product repo": a.product_repo,
                 "create account": a.create_account, "touch id for sudo": a.enable_touch_id_sudo})
    return hand.main(lambda: operator_half(hand, a))


if __name__ == "__main__":
    sys.exit(main())

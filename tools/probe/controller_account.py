#!/usr/bin/env python3
"""Set up the controller account on the operator's Mac (doc/operate/new-controller.md).

Run in the operator's own account, by an administrator, from the product's tools/probe (any
checkout of the release the site pins):

    python3 tools/probe/controller_account.py --controller <account> --release <version> \\
        --checksum <the site's release_sha256> --source <the site's release_source>

or, for a trial run of a state that is no release,

    python3 tools/probe/controller_account.py --controller <account> --trial <commit> \\
        --product-repo <url or path of the product's repository>

It checks (or, behind --create-account, creates) the standard account without an Apple ID, its home
mode 0700, `sudo -u <account> -H true`, and shows the Touch ID line for sudo (written only with
--enable-touch-id-sudo). Then, as the controller account: the release installed from its published
wheels (install_release.py: the checksum the site pins, nothing built) or, with --trial, the
commit built from a clone of it, `git-crypt` and `age` present, the settings directory. It ends by
printing what is left by hand. One log; no secret is asked for here except what sudo and macOS
ask on the terminal. What runs as the controller gets the system's interpreter and a PATH of
that account's own bin and the system's, nothing of the caller's.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import shlex
import shutil
import stat
import sys
import tempfile
from pathlib import Path

from handlib import (
    Hand,
    Stop,
    dscl,
    install_scripts,
    own_path,
    refuse_agent,
    system_path_option,
    unread,
)
from install_release import CHECKSUM, VERSION, install

PAM_LINE = "auth       sufficient     pam_tid.so"
TOOLS = ["git", "make", "uv", "git-crypt", "age", "ssh", "ssh-agent", "ssh-add"]
BREW = {"git-crypt": "git-crypt", "age": "age", "uv": "uv", "make": "make"}
HAND_DIR = Path(".local/share/fundament/hand")
PRODUCT_DIR = Path(".local/share/fundament/product")
BUNDLE = "product.bundle"
BUNDLE_BRANCH = "trial"
GUI_STEPS = (
    "System Settings, Users & Groups, Add User...: account type Standard (not Administrator), "
    "Full Name and Account name <controller>, a password you keep; leave Apple Account empty; "
    "then run this script again"
)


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
    if a.trial:
        hand.expect(re.fullmatch(r"[0-9a-f]{7,64}", a.trial) is not None,
                    "--trial is a commit hash", a.trial)
        hand.say("a TRIAL: the tool is built from that commit and is no release")
    else:
        hand.expect(VERSION.fullmatch(a.release) is not None, "--release is three numbers",
                    a.release)
        hand.expect(a.checksum is not None and CHECKSUM.fullmatch(a.checksum) is not None,
                    "--checksum is the site's release_sha256, 64 lower-case hex digits",
                    a.checksum or "")
        hand.expect(bool(a.source), "--source is the site's release_source")


def account(hand: Hand, a) -> Path | None:
    """The account's home; None in a dry run where there is no account yet."""
    hand.begin("the account", f"a standard account {a.controller}, no Apple ID")
    record = f"/Users/{a.controller}"
    uid = dscl(hand, record, "UniqueID")
    if uid is None:
        by_hand = GUI_STEPS.replace("<controller>", a.controller)
        if not a.create_account and not a.dry_run:
            raise Stop(f"the account {a.controller} does not exist",
                       by_hand + ", or run this with --create-account")
        make = ["sudo", "sysadminctl", "-addUser", a.controller, "-fullName",
                "Fundament controller", "-password", "-"]
        if not hand.would(f"{shlex.join(make)}: a standard account; the new account's password "
                          "is asked on the terminal"):
            if not a.create_account:
                hand.say("a run without --dry-run does that only with --create-account; by hand "
                         f"instead: {by_hand}")
            return None
        hand.expect(hand.terminal(make) == 0, "sysadminctl made the account")
        uid = dscl(hand, record, "UniqueID")
        hand.expect(uid is not None, f"the account {a.controller} exists now")
    else:
        hand.say(f"the account {a.controller} exists (UniqueID {uid})"
                 + ("; --create-account does nothing" if a.create_account else ""))
    hand.expect(uid.isdigit() and int(uid) >= 501, "it is a user account, not a system one", uid)
    members = dscl(hand, "/Groups/admin", "GroupMembership")
    if members is None:
        raise Stop("`dscl . -read /Groups/admin GroupMembership` named no members, so whether "
                   f"{a.controller} is an administrator cannot be told; what it printed is above")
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
    # For the record only: an ACL is neither read nor changed; the hand check tries the access.
    hand.run(["ls", "-lde", str(home)])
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


def hand_over_product(hand: Hand, a, scratch: Path) -> str | None:
    """What the controller account clones for a trial. A directory is the operator's own checkout,
    often under a home the controller must not enter: the commit goes in a bundle in the scratch
    directory instead. The product is public, so the bundle holds no secret; it goes with the
    scratch directory."""
    repo = a.product_repo
    if not (a.trial and repo and Path(repo).is_dir()):
        return repo  # a URL, as before
    bundle = scratch / BUNDLE
    if not hand.would(f"hand over commit {a.trial} of {Path(repo).resolve()} as the git bundle "
                      f"{bundle}, which the controller account clones; it reads nothing under "
                      "your home"):
        return str(bundle)
    hand.expect(hand.run(["git", "-C", repo, "cat-file", "-e", f"{a.trial}^{{commit}}"]).returncode
                == 0, f"{a.trial} is a commit of {repo}")
    stage = scratch / "stage.git"
    # A bare commit hash is no ref a bundle can hold: it is pushed to a branch of a private
    # repository first, with no hook of the checkout run.
    for argv in (["git", "init", "-q", "--bare", str(stage)],
                 ["git", "-C", repo, "push", "-q", "--no-verify", str(stage),
                  f"{a.trial}:refs/heads/{BUNDLE_BRANCH}"],
                 ["git", "-C", str(stage), "bundle", "create", str(bundle), BUNDLE_BRANCH]):
        hand.expect(hand.run(argv).returncode == 0, "the bundle of the product commit")
    shutil.rmtree(stage)
    os.chmod(bundle, 0o644)
    return str(bundle)


def controller_half(hand: Hand, a, home: Path) -> str | None:
    """The controller account's half, run by sudo from a copy of these scripts it can read."""
    hand.begin("the controller's half", "the release, git-crypt and age, the settings directory")
    # /tmp, not $TMPDIR: macOS gives each account a $TMPDIR that no other account can enter.
    scratch = Path(tempfile.mkdtemp(prefix="fundament-hand-", dir="/tmp"))
    hand.on_exit(lambda: shutil.rmtree(scratch), f"removed {scratch}")
    install_scripts(Path(__file__).resolve().parent, scratch)
    os.chmod(scratch, 0o755)  # the controller must read it; no secret is in it
    for item in scratch.iterdir():
        os.chmod(item, 0o755)
    # Neither the caller's PATH nor the interpreter this half runs under goes along.
    python = shutil.which("python3", path=a.system_path) or "/usr/bin/python3"
    argv = ["sudo", "-u", a.controller, "-H", "env", f"PATH={own_path(home, a.system_path)}",
            python, str(scratch / "controller_account.py"), "--as-controller",
            "--controller", a.controller, "--home", str(home), "--system-path", a.system_path]
    argv += (["--trial", a.trial] if a.trial else
             ["--release", a.release, "--checksum", a.checksum, "--source", a.source])
    source = hand_over_product(hand, a, scratch)
    if source:
        argv += ["--product-repo", source]
    if a.dry_run:
        argv.append("--dry-run")
    hand.say("sudo asks for your password here, on the terminal, if it asks at all")
    code = hand.stream(argv, cwd=str(scratch))  # the caller's directory may be closed to it
    hand.expect(code == 0, "the controller account's half ended with RESULT: PASS",
                f"exit {code}; its steps are above")
    return next((line for line in hand.streamed if line.startswith("FUNDAMENT_BIN=")), None)


def what_is_left(hand: Hand, a, home: Path, bin_path: str) -> None:
    hand.begin("what is left by hand")
    hand_dir = f"/Users/{a.controller}/{HAND_DIR}"
    path = own_path(home, a.system_path)
    for line in (
        f"1. The clones and the store, in a shell as the controller account (`sudo -u "
        f"{a.controller} -H -i`, then `export PATH={shlex.quote(path)}`, which drops what "
        f"your account handed over): clone the site repository (`git clone` with the URL its git "
        f"host shows) and go into the site directory. A first controller then runs "
        f"`{bin_path} secret init-store`, adding --remote and the URL of the empty repository "
        f"made for the store; a second one clones and unlocks the store as 'A second "
        f"controller' in doc/operate/new-controller.md says.",
        f"2. Close the store between runs, in that shell, in the site directory (the scripts "
        f"were copied there): `/usr/bin/python3 {hand_dir}/store_closing.py --site . "
        f"--dry-run`, then "
        f"again without --dry-run. Its end prints the commands of 3 and 4 with their values.",
        "3. The hand check, in your own account, in the product's checkout: the "
        "controller_check.py command that step 2 printed.",
        f"4. A run, from your own account: the converge command that step 2 printed. Any "
        f"command from your own account takes the account's PATH and its own fundament: "
        f"`sudo -u {a.controller} -H env PATH={shlex.quote(path)} {bin_path} ...`.",
    ):
        hand.say(line)


def without_account(hand: Hand, a) -> None:
    """A dry run before the account exists: the later steps, as far as they can be said."""
    home = Path("/Users") / a.controller
    hand.begin("home mode", "0700; not read, there is no account yet")
    hand.would(f"sudo chmod 700 {home}, unless it is mode 0700 already")
    hand.begin("sudo", "not tried, there is no account yet")
    hand.would(f"sudo -u {a.controller} -H true")
    touch_id(hand, a)
    hand.begin("the controller's half", "not run, there is no account yet")
    hand.would(f"as {a.controller}: check that {', '.join(TOOLS)} are on the PATH")
    if a.trial:
        source = a.product_repo or "the repository --product-repo names (a run needs that option)"
        if a.product_repo and Path(a.product_repo).is_dir():
            source = (f"the git bundle of commit {a.trial} made from "
                      f"{Path(a.product_repo).resolve()}")
        hand.would(f"as {a.controller}: clone {source} into {home / PRODUCT_DIR}, check out "
                   f"{a.trial}, make install")
    else:
        hand.would(f"as {a.controller}: install release {a.release} from {a.source}, checked "
                   f"against the sha256 of its SHA256SUMS ({a.checksum})")
    hand.would(f"as {a.controller}: mkdir {home / '.config/fundament/secrets'}, mode 0700")
    hand.would(f"as {a.controller}: copy the hand scripts to {home / HAND_DIR}")
    what_is_left(hand, a, home, str(home / ".local/bin/fundament"))
    hand.note = f"dry run: the account {a.controller} would be created; nothing was changed"


def operator_half(hand: Hand, a) -> None:
    preconditions(hand, a)
    home = account(hand, a)
    if home is None:
        without_account(hand, a)
        return
    home_mode(hand, home, a)
    sudo_as(hand, a)
    touch_id(hand, a)
    found = controller_half(hand, a, home)
    bin_path = found.split("=", 1)[1] if found else f"/Users/{a.controller}/.local/bin/fundament"
    what_is_left(hand, a, home, bin_path)


# -- the controller account's half ---------------------------------------------------------


def installed_commit(hand: Hand, fundament: str) -> str | None:
    version = hand.out([fundament, "--version"])
    match = re.search(r"built from ([0-9a-f]{7,64})", version)
    return match.group(1) if match else None


def release_install(hand: Hand, a, fundament: str) -> None:
    """The published release, unless the tool already says it is that one."""
    line = hand.out([fundament, "--version"]) if Path(fundament).exists() else ""
    if f"release v{a.release}, published wheels sha256:{a.checksum}," in line:
        hand.say(f"as expected: fundament is installed from release {a.release}'s published "
                 "wheels already")
    elif hand.would(f"install release {a.release} from {a.source}"):
        install(hand, a.release, a.checksum, a.source)
        line = hand.out([fundament, "--version"])
        hand.expect(f"release v{a.release}, published wheels sha256:{a.checksum}," in line,
                    "fundament --version names the release and its checksum", line)


def trial_install(hand: Hand, a, home: Path, fundament: str) -> None:
    """A commit that is no release, built from a clone of the product."""
    have = installed_commit(hand, fundament) if Path(fundament).exists() else None
    if have and (a.trial.startswith(have) or have.startswith(a.trial)):
        hand.say(f"as expected: fundament is installed at {have} already")
        return
    if not a.product_repo:
        raise Stop("the trial commit is not installed and --product-repo is not given",
                   "run the same command again, adding --product-repo and the URL or path of a "
                   "product repository: a URL this account can read (`git remote get-url "
                   "origin` in your product checkout prints it) or the path of your own "
                   "checkout, which is handed over as a bundle")
    checkout = home / PRODUCT_DIR
    if hand.would(f"clone or fetch {a.product_repo} into {checkout}, check out {a.trial}, "
                  "make install"):
        if (checkout / ".git").is_dir():
            # From the source this run names: the origin of an earlier run may be a bundle
            # that is gone with its scratch directory.
            hand.expect(hand.run(["git", "-C", str(checkout), "fetch", "--tags", a.product_repo,
                                  "+refs/heads/*:refs/remotes/origin/*"]).returncode == 0,
                        "git fetch")
        else:
            checkout.parent.mkdir(parents=True, exist_ok=True)
            clone = ["git", "clone", a.product_repo, str(checkout)]
            hand.expect(hand.run(clone).returncode == 0, "git clone of the product",
                        hint="the account needs read access to the repository: a URL it can "
                        "read")
        hand.expect(hand.run(["git", "-C", str(checkout), "checkout", "--detach",
                              a.trial]).returncode == 0, f"checkout of {a.trial}")
        hand.expect(not hand.out(["git", "-C", str(checkout), "status", "--porcelain"]),
                    "the product checkout is clean")
        installed = hand.stream(["make", "install"], cwd=str(checkout)) == 0
        hint = ""
        if not installed:
            python = (checkout / ".python-version").read_text().strip()
            hint = (f"the install runs on Python {python} (the product's .python-version), "
                    "taken from this account's PATH or uv's own directory and never "
                    f"downloaded: in the operator's account, brew install python@{python}, "
                    "then run this command again")
        hand.expect(installed, "make install", hint=hint)
        have = installed_commit(hand, fundament)
        hand.expect(bool(have) and (a.trial.startswith(have) or have.startswith(a.trial)),
                    f"fundament --version names commit {a.trial}", have or "no commit named")


def controller_account_half(hand: Hand, a) -> None:
    home = Path(a.home)
    hand.begin("identity", "this is the controller account, at its own home")
    hand.expect(getpass.getuser() == a.controller, f"the account is {a.controller}",
                getpass.getuser())
    hand.expect(Path(os.environ.get("HOME", "")).resolve() == home.resolve(),
                "$HOME is the account's home (sudo -H)", os.environ.get("HOME", ""))

    hand.begin("tools", "what the release's build and a run need on the PATH")
    hand.say(f"PATH: {os.environ['PATH']}")
    hand.found(TOOLS)
    missing = [t for t in TOOLS if shutil.which(t) is None]
    hand.expect(not missing, "git, make, uv, git-crypt, age, ssh, ssh-agent and ssh-add are on "
                "the PATH", ", ".join(missing),
                "install them in the operator's account: brew install "
                + " ".join(BREW.get(t, t) for t in missing if t in BREW))

    what = (f"fundament built from the trial commit {a.trial}" if a.trial
            else f"fundament {a.release} from its published wheels")
    hand.begin("release", f"{what} (install-release.md)")
    ask = ["uv", "tool", "dir", "--bin"]
    answer = hand.run(ask)
    bin_dir = answer.stdout.strip()
    if answer.returncode != 0 or not Path(bin_dir).is_absolute():
        raise unread(ask, answer)
    fundament = str(Path(bin_dir) / "fundament")
    if a.trial:
        trial_install(hand, a, home, fundament)
    else:
        release_install(hand, a, fundament)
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
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--release", help="the release the site pins, three numbers: its published "
                      "wheels are installed (with --checksum and --source)")
    what.add_argument("--trial", metavar="COMMIT", help="a product commit that is no release: "
                      "built from a clone of --product-repo")
    parser.add_argument("--checksum", help="the site's release_sha256, the sha256 of the "
                        "release's SHA256SUMS")
    parser.add_argument("--source", help="the site's release_source, the address a release tag's "
                        "files are under")
    parser.add_argument("--product-repo", help="for --trial: a URL the controller account "
                        "can clone, or the path of a local checkout, handed over to it as a git "
                        "bundle of the commit (it reads nothing under your home)")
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
    system_path_option(parser)
    a = parser.parse_args()
    if a.release and not (a.checksum and a.source):
        parser.error("--release takes --checksum and --source, the site's release_sha256 and "
                     "release_source")
    if a.trial and (a.checksum or a.source):
        parser.error("--trial builds from a commit and takes no --checksum or --source")
    refuse_agent()
    if a.as_controller:
        os.environ["PATH"] = own_path(Path(a.home), a.system_path)
        hand = Hand("controller-account", dry_run=a.dry_run, to_file=False)
        return hand.main(lambda: controller_account_half(hand, a))
    hand = Hand("controller-account", a.log_dir, a.dry_run)
    hand.header({"controller": a.controller, "release": a.release or f"TRIAL {a.trial}",
                 "source": a.source, "product repo": a.product_repo,
                 "create account": a.create_account,
                 "touch id for sudo": a.enable_touch_id_sudo})
    return hand.main(lambda: operator_half(hand, a))


if __name__ == "__main__":
    sys.exit(main())

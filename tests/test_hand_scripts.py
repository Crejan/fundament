"""The flow of the operator's hand scripts for the controller account and the closed store
(tools/probe/controller_account.py, store_closing.py, controller_check.py), of the argument path of
the throwaway host key's try (verda_first_contact.py), of the end of a store
clone in the operator's account (store_end.py), of the probe of the touch (touch_probe.py) and of
the reading of the PATH entries (path_reading.py), against the stand-in
Mac of hand_mac.py: their refusals, their order, their one log with its last line, their cleanup,
and that no secret reaches the log. This is those scripts' landing check; what only a Mac shows
(macOS's account creation and dialogs, sudo's PATH and timestamp, the Secure Enclave, the touch
from another account's process) is not covered and is what the scripts' first run on a Mac
reports.
"""

from __future__ import annotations

import ast
import os
import pwd
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest
from hand_mac import PASSPHRASE, WRONG, Mac
from stand_in import stand_in

PROBE = Path(__file__).resolve().parents[1] / "tools" / "probe"
ACCOUNT = PROBE / "controller_account.py"
CLOSING = PROBE / "store_closing.py"
CHECK = PROBE / "controller_check.py"
SCRIPTS = ["handlib.py", "controller_account.py", "install_release.py", "store_closing.py",
           "controller_check.py"]
TOUCH = PROBE / "touch_probe.py"
END = PROBE / "store_end.py"
READING = PROBE / "path_reading.py"


@pytest.fixture
def mac(tmp_path: Path) -> Mac:
    return Mac(tmp_path)


def last_line(log: str) -> str:
    return log.rstrip("\n").splitlines()[-1]


def product_repo(mac: Mac) -> tuple[Path, str]:
    repo = mac.base / "product"
    if not repo.exists():
        repo.mkdir()
        mac.git(repo, "init", "-q", "-b", "main")
        (repo / "Makefile").write_text("install:\n")
        mac.git(repo, "add", "Makefile")
        mac.git(repo, "commit", "-q", "-m", "release")
    return repo, mac.git(repo, "rev-parse", "HEAD")


def account_args(mac: Mac, *extra: str) -> list[str]:
    repo, commit = product_repo(mac)
    return ["--controller", "ctl", "--trial", commit, "--product-repo", str(repo),
            "--log-dir", str(mac.log_dir), "--pam-file", str(mac.pam),
            "--system-path", mac.system_path, *extra]


# -- all of them -----------------------------------------------------------------------------


@pytest.mark.parametrize("script", [*SCRIPTS, "touch_probe.py", "store_end.py", "path_reading.py",
                                    "release.py", "verda_first_contact.py"])
def test_the_scripts_run_on_the_python_macos_ships(script):
    """They run before fundament is installed, on the interpreter of the command line tools."""
    source = (PROBE / script).read_text()
    ast.parse(source, feature_version=(3, 9))


@pytest.mark.parametrize("script,args", [
    (ACCOUNT, ["--controller", "ctl", "--trial", "abcdef1"]),
    (CLOSING, ["--key", "site.example.org"]),
    (CHECK, ["--controller", "ctl", "--site", ".", "--checkout", "/x"]),
    (TOUCH, []),
    (END, ["--site", "/x"]),
    (READING, []),
])
def test_no_hand_script_runs_in_an_agent_session(mac, script, args):
    code, out, shown = mac.run(script, *args, "--log-dir", str(mac.log_dir),
                               env={"CLAUDECODE": "1"})
    assert code != 0
    assert "agent session" in out + shown
    assert not mac.log_dir.exists()


def test_the_log_cuts_what_looks_like_a_value(mac):
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location("handlib", PROBE / "handlib.py")
    lib = module_from_spec(spec)
    spec.loader.exec_module(lib)
    hand = lib.Hand("t", mac.log_dir)
    hand.say("password: hunter2 token=abc123")
    hand.say("AGE-PLUGIN-SE-1QQQQSECRET and " + "ab" * 32)
    hand.file.close()
    text = hand.path.read_text()
    assert "hunter2" not in text and "abc123" not in text and "SECRET" not in text
    assert "ab" * 32 not in text


# -- the controller account ------------------------------------------------------------------


def test_the_account_is_set_up_and_the_log_ends_in_a_result(mac):
    mac.home.chmod(0o755)
    code, out, _ = mac.run(ACCOUNT, *account_args(mac))
    log = mac.last_log()
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS"
    assert stat.S_IMODE(mac.home.stat().st_mode) == 0o700
    assert (mac.uv_bin / "fundament").is_file()
    hand = mac.home / ".local" / "share" / "fundament" / "hand"
    assert sorted(p.name for p in hand.iterdir()) == sorted(SCRIPTS)
    place = mac.home / ".config" / "fundament" / "secrets"
    assert stat.S_IMODE(place.stat().st_mode) == 0o700
    assert "what is left by hand" in log
    assert "store_closing.py" in log and "controller_check.py" in log
    assert str(mac.uv_bin / "fundament") in log  # the run command names the full path
    assert not mac.pam.exists()  # Touch ID for sudo is shown, not written
    removed = [line for line in log.splitlines() if line.startswith("cleanup: removed")]
    assert removed and not Path(removed[0].split()[-1]).exists()  # the readable copy is gone


def test_a_trial_installs_while_the_operators_home_is_closed_to_the_controller(mac):
    """The controller half is given a source outside the caller's checkout, which may sit in a
    home it cannot enter; the commit it installs is the trial's."""
    repo, commit = product_repo(mac)
    assert mac.run(ACCOUNT, *account_args(mac))[0] == 0, mac.last_log()
    ran = [c for c in (mac.state / "sudo-calls").read_text().splitlines() if "-u ctl" in c]
    given = next(c.split("--product-repo ")[1].split()[0] for c in ran if "--product-repo" in c)
    assert repo not in Path(given).parents and Path(given) != repo
    assert f"git clone {given} " in mac.last_log()
    assert commit in (mac.uv_bin / "fundament").read_text()


def test_a_second_run_finds_the_release_installed(mac):
    args = account_args(mac)
    assert mac.run(ACCOUNT, *args)[0] == 0
    assert mac.run(ACCOUNT, *args)[0] == 0
    assert "installed at" in mac.last_log()


def test_a_dry_run_changes_nothing(mac):
    mac.home.chmod(0o755)
    code, _, _ = mac.run(ACCOUNT, *account_args(mac, "--dry-run"))
    log = mac.last_log()
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS"
    assert "would:" in log and "would: hand over commit" in log
    assert stat.S_IMODE(mac.home.stat().st_mode) == 0o755
    assert not (mac.uv_bin / "fundament").exists()
    assert not (mac.home / ".local").exists()


@pytest.mark.parametrize("stream", ["stderr", "stdout"])
def test_an_absent_directory_key_reads_as_absent_not_as_a_crash(mac, stream):
    """The shape is the one a Mac printed (macOS 27.2.1, the run recorded 2026-12-07):
    `No such key: LinkedIdentity` with exit 0, on stderr and stdout empty; also on stdout."""
    if stream == "stdout":
        mac.put("no-such-key-on-stdout", "1")
    code, _, _ = mac.run(ACCOUNT, *account_args(mac))
    log = mac.last_log()
    assert code == 0, log
    assert "No such key: LinkedIdentity" in log
    assert "as expected: no Apple ID is linked to it" in log


@pytest.mark.parametrize("what,setup,reason", [
    ("no account", lambda m: m.drop("dscl-UniqueID"), "does not exist"),
    ("an administrator", lambda m: m.put("admins", "root ctl"), "not an administrator"),
    ("an Apple ID", lambda m: m.put("dscl-LinkedIdentity", "x"), "no Apple ID"),
    ("a missing tool", lambda m: m.drop("age"), "git-crypt"),
])
def test_the_account_refusals_stop_with_the_step_and_what_to_do(mac, what, setup, reason):
    if what == "a missing tool":
        (mac.bin / "age").unlink()
        reason = "age"
    else:
        setup(mac)
    code, _, _ = mac.run(ACCOUNT, *account_args(mac))
    log = mac.last_log()
    assert code == 1
    assert last_line(log).startswith('RESULT: STOPPED at "')
    assert reason in last_line(log) or reason in log
    if what == "no account":
        assert "System Settings" in log and "--create-account" in log


def test_the_account_is_made_only_behind_its_flag(mac):
    mac.drop("dscl-UniqueID")
    mac.drop("dscl-NFSHomeDirectory")
    assert mac.run(ACCOUNT, *account_args(mac))[0] == 1
    assert mac.run(ACCOUNT, *account_args(mac, "--create-account"))[0] == 0, mac.last_log()
    assert "sysadminctl -addUser ctl" in mac.last_log()


def test_touch_id_for_sudo_is_written_only_with_its_flag(mac):
    assert mac.run(ACCOUNT, *account_args(mac))[0] == 0
    assert not mac.pam.exists()
    assert "pam_tid.so" in mac.last_log()
    assert mac.run(ACCOUNT, *account_args(mac, "--enable-touch-id-sudo"))[0] == 0
    assert mac.pam.read_text().count("pam_tid.so") == 1
    assert mac.run(ACCOUNT, *account_args(mac, "--enable-touch-id-sudo"))[0] == 0
    assert mac.pam.read_text().count("pam_tid.so") == 1


# -- closing the store ----------------------------------------------------------------------


def closing_args(mac: Mac, *extra: str) -> list[str]:
    return ["--key", "site.example.org", "--checkout", str(mac.checkout),
            "--settings", str(mac.settings), "--log-dir", str(mac.log_dir),
            "--system-path", mac.system_path, "--home", str(mac.home), *extra]


def closing_run(mac: Mac, *extra: str):
    return mac.run(CLOSING, *closing_args(mac, *extra), answers=["", ""])


def test_closing_a_store_makes_both_wrappings_and_shows_the_words_on_the_terminal_only(mac):
    remote = mac.store()
    code, out, shown = closing_run(mac)
    log = mac.last_log()
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS"
    assert "WORD-WORD-WORD" in shown  # age's words: the terminal
    assert "WORD-WORD-WORD" not in log and "WORD-WORD-WORD" not in out
    assert "KEYBYTES" not in log + out  # the key passed from process to process
    assert mac.git(remote, "log", "-1", "--format=%s", "main") == "store: key under a passphrase"
    pushed = set(mac.git(remote, "show", "--name-only", "--format=", "main").split())
    assert pushed == {".gitattributes", "key.passphrase.age"}
    assert "key.passphrase.age !filter !diff" in (mac.checkout / ".gitattributes").read_text()
    settings = tomllib.loads(mac.settings.read_text())
    age = str(mac.bin / "age")
    identity = mac.settings.parent / "site.example.org.se-identity"
    wrapped = mac.settings.parent / "site.example.org.key.se.age"
    assert settings["git-crypt"]["unlock"] == [age, "-d", "-i", str(identity), str(wrapped)]
    for private in (mac.settings, identity, wrapped):
        assert stat.S_IMODE(private.stat().st_mode) == 0o600


def test_closing_keeps_the_tables_a_settings_file_has(mac):
    mac.store()
    mac.settings.write_text('[site]\nrepository = "' + "a" * 40 + '"\n\n[git-crypt]\n'
                            'checkout = "/x/secrets/y"\n')
    mac.settings.chmod(0o600)
    assert closing_run(mac)[0] == 0, mac.last_log()
    table = tomllib.loads(mac.settings.read_text())
    assert table["site"]["repository"] == "a" * 40
    assert table["git-crypt"]["checkout"] == "/x/secrets/y"
    assert table["git-crypt"]["unlock"][1] == "-d"


def test_a_dry_run_of_the_closing_checks_and_changes_nothing(mac):
    mac.store()
    before = mac.git(mac.checkout, "rev-parse", "HEAD")
    code, _, _ = mac.run(CLOSING, *closing_args(mac, "--dry-run"))
    log = mac.last_log()
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS" and log.count("would:") >= 2
    assert mac.git(mac.checkout, "rev-parse", "HEAD") == before
    assert not (mac.checkout / "key.passphrase.age").exists() and not mac.settings.exists()


def test_a_closing_is_refused_where_one_exists(mac):
    mac.store()
    assert closing_run(mac)[0] == 0
    code, _, _ = closing_run(mac)
    assert code == 1
    assert 'RESULT: STOPPED at "preconditions"' in last_line(mac.last_log())
    assert "key.passphrase.age" in mac.last_log()


def test_an_unlock_setting_is_never_replaced(mac):
    mac.store()
    mac.settings.write_text('[git-crypt]\nunlock = ["age"]\n')
    mac.settings.chmod(0o600)
    code, _, _ = closing_run(mac)
    assert code == 1
    assert "unlock setting" in mac.last_log()
    assert not (mac.checkout / "key.passphrase.age").exists()


def test_a_locked_store_is_not_closed(mac):
    mac.store()
    (mac.checkout / ".fundament-store").write_bytes(b"\x00GITCRYPT\x00" + b"\x00" * 6)
    code, _, _ = closing_run(mac)
    assert code == 1 and "unlocked" in mac.last_log()


def test_a_refused_touch_leaves_no_wrapping_behind(mac):
    mac.store()
    mac.put("touch-refused", "1")
    code, _, _ = closing_run(mac)
    log = mac.last_log()
    assert code == 1
    assert last_line(log).startswith('RESULT: STOPPED at "touch"')
    assert not mac.settings.exists()
    assert not list(mac.settings.parent.glob("*.se-identity"))
    assert not list(mac.settings.parent.glob("*.key.se.age"))


# -- whose programs they run -------------------------------------------------------------------


def callers_programs(mac: Mac) -> tuple[Path, dict[str, str]]:
    """A directory of the caller's first on the PATH, whose programs tell on themselves: what
    an `sudo -i` hands over."""
    theirs = mac.base / "callers-bin"
    for name in ("fundament", "git", "git-crypt", "age", "age-plugin-se", "python3", "make"):
        program = theirs / name
        program.parent.mkdir(exist_ok=True)
        program.write_text(f'#!/bin/sh\necho {name} >> "{theirs}/ran"\nexit 97\n')
        program.chmod(0o755)
    return theirs, {"PATH": f"{theirs}:{mac.env()['PATH']}"}


def test_the_closing_runs_none_of_the_callers_programs_and_names_the_accounts_fundament(mac):
    mac.store()
    theirs, env = callers_programs(mac)
    code, _, _ = mac.run(CLOSING, *closing_args(mac, "--site", str(mac.base)),
                         answers=["", ""], env=env)
    log = mac.last_log()
    assert code == 0, log
    assert not (theirs / "ran").exists() and str(theirs) not in log
    own = mac.home / ".local" / "bin"
    assert f"found: age: {mac.bin / 'age'}" in log
    assert f"env PATH={own}:{mac.system_path} {own / 'fundament'} converge" in log


def test_what_the_set_up_and_the_check_run_as_the_controller_gets_its_own_path(mac):
    own = f"{mac.home / '.local' / 'bin'}:{mac.system_path}"
    theirs = mac.base / "callers-bin"  # on the caller's PATH, holding nothing to run
    theirs.mkdir()
    env = {"PATH": f"{theirs}:{mac.env()['PATH']}"}
    assert mac.run(ACCOUNT, *account_args(mac), env=env)[0] == 0, mac.last_log()
    mac.store(passphrase_copy=True)
    assert mac.run(CHECK, *check_args(mac, "2"), answers=["y"], env=env)[0] == 0, mac.last_log()
    ran = [line for line in (mac.state / "sudo-calls").read_text().splitlines()
           if not line.endswith("-H true") and "-u " in line]
    assert ran and all(f"-H env PATH={own} " in line for line in ran), ran


# -- the hand check ------------------------------------------------------------------------


def check_args(mac: Mac, properties: str, *extra: str) -> list[str]:
    site = mac.base / "site"
    site.mkdir(exist_ok=True)
    return ["--controller", "ctl", "--site", str(site), "--checkout", str(mac.checkout),
            "--fundament", str(mac.bin / "fundament"), "--properties", properties,
            "--tolerance", "3", "--open-wait", "10", "--log-dir", str(mac.log_dir),
            "--system-path", mac.system_path, *extra]


def check_run(mac: Mac, properties: str, answers: list[str], *extra: str,
              typed: list[str] | None = None):
    return mac.run(CHECK, *check_args(mac, properties, *extra), answers=answers, typed=typed)


def kill_started(mac: Mac) -> None:
    """The runs a test leaves going on purpose (a reboot would end them)."""
    procs = mac.state / "procs"
    for line in procs.read_text().splitlines() if procs.exists() else []:
        try:
            os.kill(int(line.split()[0]), signal.SIGKILL)
        except OSError:
            pass


@pytest.fixture
def locked(mac):
    mac.store(passphrase_copy=True)
    yield mac
    kill_started(mac)


def test_the_account_is_closed_to_the_operator_and_sudo_asks(locked):
    mac = locked
    mac.home.chmod(0)
    try:
        code, _, _ = check_run(mac, "1", ["y"])
    finally:
        mac.home.chmod(0o700)
    log = mac.last_log()
    assert code == 0, log
    assert "RECORD: the_controller_account_is_closed_to_the_operators_account" in log
    assert last_line(log) == "RESULT: PASS"
    assert "answer: 'y'" in log


def test_a_readable_home_differs(locked):
    code, _, _ = check_run(locked, "1", ["y"])
    log = locked.last_log()
    assert code == 1
    assert 'RESULT: STOPPED at "property 1"' in last_line(log)


def test_the_store_opens_by_touch_and_is_locked_after_the_run(locked):
    code, _, _ = check_run(locked, "2", ["y"])
    log = locked.last_log()
    assert code == 0, log
    assert f"git-crypt: usable {locked.checkout}; closed between runs" in log
    assert "after the run" in log and "(locked)" in log
    for header in ("environment:", "15.1", "v1.2.0", "age-plugin-se 0.1",
                   "fundament 0.7.0 (built from abc1234def)"):
        assert header in log  # the record's environment
    assert not locked.sentinel_open()


def test_no_touch_dialog_stops_the_check_and_records_the_words_of_the_operator(locked):
    code, _, _ = check_run(locked, "2", ["nothing appeared, a password prompt in the terminal"])
    log = locked.last_log()
    assert code == 1
    assert "nothing appeared, a password prompt in the terminal" in log
    assert 'RESULT: STOPPED at "property 2"' in last_line(log)
    assert "the passphrase is the daily way" in log


def test_a_refused_touch_falls_to_the_passphrase_and_a_script_gets_a_refusal(locked):
    locked.put("touch", "cancel")
    code, _, shown = check_run(locked, "3", [], typed=[PASSPHRASE, WRONG])
    log = locked.last_log()
    assert code == 0, log
    assert "the unlock command failed; the passphrase opens the store instead" in log
    assert "age asked for the wrong passphrase and refused it" in log
    assert "RECORD: a_refused_touch_falls_to_the_passphrase: as expected" in log
    assert "without a terminal: the product's refusal" in log
    assert shown.count("Enter passphrase: ") == 2
    assert not locked.sentinel_open()


def test_an_interrupted_run_leaves_the_store_closed_or_says_it_was_open(locked):
    code, _, _ = check_run(locked, "4", [""])
    log = locked.last_log()
    assert code == 0, log
    for line in ("after Ctrl-C the store is ciphertext",
                 "after kill -9 of fundament the watcher locks the store",
                 "the store stays open",
                 "status says the store was open and no run held it",
                 "status closes it at its end"):
        assert line in log
    assert not locked.sentinel_open()


def test_a_reboot_in_a_run_is_checked_in_two_parts(locked):
    assert check_run(locked, "4r", [])[0] == 0, locked.last_log()
    assert locked.sentinel_open()  # the run holds it; the script left it running
    assert "REBOOT THE MAC NOW" in locked.last_log()
    kill_started(locked)  # the reboot: the run and its watcher are gone
    assert locked.sentinel_open()
    code, _, _ = check_run(locked, "4v", [])
    assert code == 0, locked.last_log()
    assert not locked.sentinel_open()


def test_two_runs_do_not_lock_the_store_under_each_other(locked):
    code, _, _ = check_run(locked, "5", ["1"])
    log = locked.last_log()
    assert code == 0, log
    assert "status ended first and left the store open for the run" in log
    assert not locked.sentinel_open()


def test_two_touches_for_two_runs_differ(locked):
    code, _, _ = check_run(locked, "5", ["2"])
    log = locked.last_log()
    assert code == 1
    assert "answer: '2'" in log and 'STOPPED at "property 5"' in last_line(log)


def trial_run(mac: Mac, *typed: str):
    code, out, shown = check_run(mac, "6", [], typed=list(typed or (WRONG, PASSPHRASE)))
    return code, mac.last_log(), out + shown


def test_the_passphrase_alone_opens_a_new_machine_and_the_trial_is_removed(locked):
    before = locked.git(locked.checkout, "status", "--porcelain")
    code, log, seen = trial_run(locked)
    assert code == 0, log
    assert "a wrong passphrase is refused" in log and "nothing was opened" in log
    assert not list(locked.home.glob("fb-trial-*"))
    # The store itself is not opened: the trial works on a clone of the remote.
    assert not locked.sentinel_open()
    assert locked.git(locked.checkout, "status", "--porcelain") == before
    # The typed passphrases and the key reach no log, no output and no argument.
    calls = (locked.state / "sudo-calls").read_text()
    for value in (PASSPHRASE, WRONG, "KEYBYTES"):
        assert value not in log + seen + calls


@pytest.mark.parametrize("sudo", ["as it stands", "no-open", "one-at-a-time"])
def test_the_controllers_run_can_ask_the_passphrase_on_the_operators_terminal(locked, sudo):
    locked.put("sudo-terminal", sudo)
    code, log, seen = trial_run(locked)
    assert code == 0, log
    assert seen.count("Enter passphrase: ") == 2
    # What settles on a Mac why a prompt came or did not, written without asking anything.
    assert "Sudo version" in log and "this script's terminal: /dev/" in log
    assert "the controller's standard input: /dev/" in log
    opens = "refused:" if sudo == "no-open" else "opens"
    assert re.search(rf"/dev/tty in the controller's run \(uid \d+\): {opens}", log), log


@pytest.mark.parametrize("sudo", ["as it stands", "no-open"])
def test_a_refused_touch_asks_on_the_operators_terminal_whatever_sudo_hands_on(locked, sudo):
    locked.put("sudo-terminal", sudo)
    locked.put("touch", "cancel")
    code, _, shown = check_run(locked, "3", [], typed=[PASSPHRASE, WRONG])
    assert code == 0, locked.last_log()
    assert shown.count("Enter passphrase: ") == 2


SILENT = ["could not read passphrase: standard input is not a terminal, and /dev/tty is not "
          "available: open /dev/tty: permission denied",
          'failed to open input file "key.passphrase.age": no such file or directory']


@pytest.mark.parametrize("said", SILENT)
@pytest.mark.parametrize("properties", ["6", "3"])
def test_a_passphrase_step_without_a_prompt_never_passes(locked, properties, said):
    """age ends 1 before it asks, as it does after a wrong passphrase."""
    locked.put("age-before-asking", said)
    locked.put("touch", "cancel")
    code, _, shown = check_run(locked, properties, [])
    log = locked.last_log()
    assert code == 1, log
    assert "Enter passphrase: " not in shown
    assert f'STOPPED at "property {properties}"' in last_line(log)
    assert "as expected: a wrong passphrase" not in log
    assert "as expected: age asked for the wrong passphrase" not in log
    assert said in log  # age's own words, uncut
    assert not list(locked.home.glob("fb-trial-*"))


def test_the_wrong_passphrase_of_a_refused_touch_passes_only_where_age_asked(locked):
    locked.put("touch", "cancel")
    locked.put("age-before-asking", SILENT[0])
    locked.put("asks-first", "1")  # (a) asks; (b) ends non-zero without having asked
    code, _, shown = check_run(locked, "3", [], typed=[PASSPHRASE])
    log = locked.last_log()
    assert code == 1, log
    assert shown.count("Enter passphrase: ") == 1
    assert "as expected: with the right passphrase" in log
    assert "DIFFERS: age asked for the wrong passphrase and refused it" in log


def test_a_refusal_that_is_not_about_the_passphrase_is_not_a_wrong_passphrase(locked):
    code, log, _ = trial_run(locked, PASSPHRASE, PASSPHRASE)  # the first step takes it
    assert code == 1
    assert "age ended 0" in log and "as expected: a wrong passphrase" not in log


def test_a_wrong_second_passphrase_says_how_it_is_typed(locked):
    code, log, _ = trial_run(locked, WRONG, "right made up words")
    assert code == 1
    assert 'STOPPED at "property 6": the right passphrase opens the clone' in log
    assert "joined by hyphens" in log and "incorrect passphrase" in log


def test_a_file_left_unencrypted_in_the_clone_differs(locked):
    locked.put("crypt-status", "    encrypted: a\nnot encrypted: secrets.yml")
    code, log, _ = trial_run(locked)
    assert code == 1
    assert "secrets.yml" in log
    assert not list(locked.home.glob("fb-trial-*"))  # cleaned on a stop, too


# -- the probe of the touch ------------------------------------------------------------------


def touch_args(mac: Mac, controller: str, log_dir: Path) -> list[str]:
    return ["--controller", controller, "--log-dir", str(log_dir), "--shared",
            str(mac.base / "shared"), "--system-path", mac.system_path, "--wait", "20"]


def touch_run(mac: Mac, *answers: str):
    """The operator's run; every question not answered here gets Enter."""
    code, _, _ = mac.run(TOUCH, *touch_args(mac, "ctl", mac.log_dir),
                         answers=[*answers, *[""] * 8])
    return code, mac.last_log()


def logged_in_with_a_finger(mac: Mac, works: str) -> None:
    mac.put("logged-in", "1")
    mac.put("fingers", "1")
    mac.put("se-works", works)


def test_the_probe_runs_what_a_logged_out_account_shows_and_names_the_next_step(mac):
    mac.put("keygen-fails", "sudo")
    code, log = touch_run(mac)
    assert code == 0, log
    assert "result 1-sudo-not-logged-in none: works" in log
    assert "result 1-sudo-not-logged-in any-biometry: keygen failed" in log
    assert "the enclave is reached, the finger was the obstacle" in log
    assert "Add Fingerprint" in log and "2-sudo-logged-in" not in log
    assert last_line(log).startswith("RESULT: PASS (this stage is done")
    keys = [line.split()[-1] for line in log.splitlines() if "throwaway keys in" in line]
    assert keys and not any(Path(k).exists() for k in keys)
    assert not (mac.base / "shared").exists()
    assert "AGE-PLUGIN-SE" not in log


@pytest.mark.parametrize("works,answer,asuser", [("sudo", "as-is", False),
                                                 ("asuser", "asuser", True)])
def test_the_probe_stops_at_the_first_run_that_decides(mac, works, answer, asuser):
    logged_in_with_a_finger(mac, works)
    code, log = touch_run(mac)
    assert code == 0, log
    assert last_line(log) == f"RESULT: PASS (the answer is known: {answer})"
    assert ("result 3-asuser-logged-in" in log) == asuser
    assert "4-own-session" not in log
    own = f"{mac.home / '.local' / 'bin'}:{mac.system_path}"  # never the caller's PATH
    ran = [c for c in (mac.state / "sudo-calls").read_text().splitlines() if "-u ctl" in c]
    assert ran and all(f"-H env PATH={own} " in c for c in ran), ran


@pytest.mark.parametrize("works,answer", [("own", "own"), ("", "none")])
def test_the_own_session_decides_after_both_sudo_runs_failed(mac, works, answer):
    logged_in_with_a_finger(mac, works)
    code, log = touch_run(mac)
    assert code == 0, log
    assert "open Terminal and type" in log
    copy = mac.base / "shared" / "touch_probe.py"
    assert copy.is_file() and stat.S_IMODE(copy.parent.stat().st_mode) == 0o755
    me = pwd.getpwuid(os.getuid()).pw_name  # the controller's session: this account is it
    theirs = mac.home / "Library" / "Logs" / "fundament"
    code, _, _ = mac.run(copy, *touch_args(mac, me, theirs), answers=[""] * 4)
    assert code == 0, (theirs / "touch-probe.log").read_text()
    code, log = touch_run(mac)
    assert code == 0, log
    assert last_line(log) == f"RESULT: PASS (the answer is known: {answer})"
    assert not copy.parent.exists()


def test_a_controller_shell_in_another_session_is_not_its_own_session(mac):
    mac.put("console", "somebody-else")
    me = pwd.getpwuid(os.getuid()).pw_name
    code, _, _ = mac.run(TOUCH, *touch_args(mac, me, mac.log_dir))
    log = mac.last_log()
    assert code == 1 and "result 4-own-session" not in log
    assert "own session" in last_line(log)


def test_where_bioutil_does_not_name_the_account_the_person_is_asked(mac):
    logged_in_with_a_finger(mac, "sudo")
    mac.put("bioutil-silent", "1")
    code, log = touch_run(mac, "n")
    assert code == 0, log
    assert "Did you add a fingerprint" in log and "Add Fingerprint" in log
    assert "result 2-sudo-logged-in" not in log


def test_a_missed_dialog_is_run_again(mac):
    logged_in_with_a_finger(mac, "")
    code, log = touch_run(mac, "a dialog", "y")
    assert code == 0, log
    assert log.count("result 2-sudo-logged-in any-biometry: decrypt failed") >= 2
    assert log.count("## run 2") == 1


def test_a_copy_directory_others_can_write_is_refused(mac):
    shared = mac.base / "shared"
    shared.mkdir()
    shared.chmod(0o777)
    code, log = touch_run(mac)
    assert code == 1
    assert "only this account writes" in last_line(log)
    assert not list(shared.iterdir())


# -- the end of a store clone in the operator's account ---------------------------------------


KEY = "site.example.org"
GITCRYPT_KEY = b"\x00GITCRYPTKEY\x00\x00\x00\x02made-up"


class Ended:
    """The controller's store as the hand check left it, and the operator's old clone of it with
    what lies beside it; `paths` are what the end removes, `others` what it must not touch."""

    def __init__(self, mac: Mac, record: tuple[Path, str] | None = None):
        self.mac = mac
        self.record = record
        self.remote = mac.store(passphrase_copy=True)
        self.home = mac.base / "operator-home"
        self.base = self.home / ".config" / "fundament" / "secrets"
        self.base.mkdir(parents=True)
        self.clone = self.base / KEY
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.clone)], check=True,
                       capture_output=True)
        keys = self.clone / ".git" / "git-crypt" / "keys"
        keys.mkdir(parents=True)
        (keys / "default").write_bytes(GITCRYPT_KEY)
        self.settings = self.base / f"{KEY}.toml"
        self.settings.write_text('[site]\nrepository = "' + "a" * 40 + '"\n')
        self.paths = [self.clone, self.settings]
        for name in (f"{KEY}.key", f"{KEY}.key.se.age", f"{KEY}.se-identity", "handover.key"):
            (self.base / name).write_bytes(GITCRYPT_KEY)
            self.paths.append(self.base / name)
        (self.base / "converge").mkdir()
        (self.base / "other.example.org").mkdir()
        (self.base / "other.example.org.key").write_bytes(GITCRYPT_KEY + b"of another store")
        (self.base / "converge" / f"{KEY}.toml").write_text("")
        self.others = [self.base / "other.example.org", self.base / "other.example.org.key",
                       self.base / "converge" / f"{KEY}.toml"]
        self.site = mac.base / "site"
        self.site.mkdir()

    def check(self) -> None:
        """The record, made by the hand check itself."""
        mac = self.mac
        code = mac.run(CHECK, *check_args(mac, "6"), typed=[WRONG, PASSPHRASE])[0]
        assert code == 0, mac.last_log()

    def prove(self) -> None:
        """The record the check left on its pass, as the module's one run of it made it: the
        cases below change what lies around the record and the end reads it, none changes how
        it is made, so a run of the check per case would only repeat the first."""
        base, text = self.record
        self.mac.log_dir.mkdir(exist_ok=True)
        # The end reads the time of a record from its name, and the store here is made now.
        name = time.strftime("controller-check-%Y%m%d-%H%M%S-") + f"{os.getpid()}.log"
        (self.mac.log_dir / name).write_text(text.replace(str(base), str(self.mac.base)))

    def commit(self, where: Path, name: str, text: str = "x\n") -> None:
        (where / name).write_text(text)
        self.mac.git(where, "add", "-f", name)
        self.mac.git(where, "commit", "-q", "-m", name)

    def run(self, *extra: str, answers: list[str] | None = None):
        mac = self.mac
        code, out, shown = mac.run(
            END, "--site", str(self.site), "--controller", "ctl", "--home", str(self.home),
            "--fundament", str(mac.bin / "fundament"), "--log-dir", str(mac.log_dir),
            "--system-path", mac.system_path, *extra, answers=answers or [])
        log = max(mac.log_dir.glob("store-end-*.log"), key=lambda p: p.stat().st_mtime_ns)
        return code, log.read_text(), out + shown


@pytest.fixture(scope="module")
def check_record(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    """Where the one run of the hand check was made, and the text of its log."""
    first = Ended(Mac(tmp_path_factory.mktemp("check")))
    first.check()
    (log,) = first.mac.log_dir.glob("controller-check-*.log")
    return first.mac.base, log.read_text()


@pytest.fixture
def ended(mac, check_record):
    return Ended(mac, check_record)


def test_the_end_removes_the_listed_paths_and_nothing_else(ended):
    ended.prove()
    code, log, _ = ended.run(answers=["remove"])
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS"
    assert not [p for p in ended.paths if p.exists()]
    assert all(p.exists() for p in ended.others)
    assert ended.mac.checkout.is_dir()  # the controller's clone stays
    assert "made-up" not in log
    code, log, _ = ended.run()
    assert code == 0 and "nothing of the store site.example.org lies under" in log


def test_a_dry_run_of_the_end_lists_and_removes_nothing(ended):
    ended.prove()
    code, log, shown = ended.run("--dry-run")
    assert code == 0, log
    assert last_line(log) == "RESULT: PASS (dry run: nothing was removed)"
    assert all(f"would: remove {p}" in log for p in ended.paths)
    assert all(p.exists() for p in ended.paths)
    assert "Type remove" not in shown


def test_without_the_word_nothing_is_removed(ended):
    ended.prove()
    code, log, _ = ended.run(answers=["yes"])
    assert code == 1 and "not confirmed: nothing was removed" in last_line(log)
    assert all(p.exists() for p in ended.paths)


def not_proven(e: Ended) -> None:
    for log in e.mac.log_dir.glob("controller-check-*.log"):
        log.unlink()


def proof_of_another_checkout(e: Ended) -> None:
    for log in e.mac.log_dir.glob("controller-check-*.log"):
        log.write_text(log.read_text().replace(str(e.mac.checkout), "/elsewhere/store"))


def passphrase_file_changed_since(e: Ended) -> None:
    (e.mac.checkout / "key.passphrase.age").write_text("age-encryption.org/v1\nnew\n")
    later = f"@{int(time.time()) + 3600} +0000"
    subprocess.run(["git", "-C", str(e.mac.checkout), "commit", "-q", "-a", "-m", "new words"],
                   check=True, env=e.mac.env(GIT_COMMITTER_DATE=later))


def no_passphrase_file(e: Ended) -> None:
    e.mac.git(e.mac.checkout, "rm", "-q", "key.passphrase.age")
    e.mac.git(e.mac.checkout, "commit", "-q", "-m", "gone")


def unpushed_commit(e: Ended) -> None:
    e.commit(e.clone, "value")


def commit_only_a_reflog_names(e: Ended) -> None:
    e.commit(e.clone, "value")
    e.mac.git(e.clone, "reset", "-q", "--hard", "HEAD~1")


def stash(e: Ended) -> None:
    (e.clone / ".gitattributes").write_text("changed\n")
    e.mac.git(e.clone, "stash", "push", "-q")


def ignored_file(e: Ended) -> None:
    (e.clone / ".git" / "info").mkdir(exist_ok=True)
    (e.clone / ".git" / "info" / "exclude").write_text("value\n")
    (e.clone / "value").write_text("x")


def second_worktree(e: Ended) -> None:
    e.mac.git(e.clone, "worktree", "add", "-q", str(e.mac.base / "tree"), "--detach")


def linked_git_directory(e: Ended) -> None:
    shutil.move(str(e.clone / ".git"), str(e.mac.base / "gitdir"))
    (e.clone / ".git").write_text(f"gitdir: {e.mac.base / 'gitdir'}\n")


def clone_of_another_store(e: Ended) -> None:
    e.mac.git(e.clone, "checkout", "-q", "--orphan", "other")
    e.mac.git(e.clone, "commit", "-q", "-m", "another history")
    e.mac.git(e.clone, "branch", "-q", "-D", "main")


@pytest.mark.parametrize("step,unmet", [
    ("condition 1", lambda e: e.mac.put("clone-where", "behind 1")),
    ("condition 1", lambda e: e.mac.put("clone-mode", "0755")),
    ("condition 1", lambda e: e.mac.put("automation-key", "is not in the store")),
    ("condition 1", lambda e: e.mac.put("check-exit", "2")),
    ("condition 2", not_proven),
    ("condition 2", proof_of_another_checkout),
    ("condition 2", passphrase_file_changed_since),
    ("condition 2", no_passphrase_file),
    ("condition 3", unpushed_commit),
    ("condition 3", commit_only_a_reflog_names),
    ("condition 3", stash),
    ("condition 3", lambda e: (e.clone / "value").write_text("x")),
    ("condition 3", lambda e: (e.clone / ".gitattributes").write_text("changed\n")),
    ("condition 3", ignored_file),
    ("condition 3", second_worktree),
    ("condition 3", linked_git_directory),
    ("condition 3", clone_of_another_store),
    ("condition 3", lambda e: (e.clone / ".git" / "HEAD").write_text("broken\n")),
    ("what lies here", lambda e: e.settings.write_text('[git-crypt]\ncheckout = "/x"\n')),
    ("what lies here", lambda e: e.settings.write_text('[git-crypt]\nunlock = ["pass", "k"]\n')),
    ("what lies here", lambda e: (e.base / f"{KEY}.key").unlink()
     or (e.base / f"{KEY}.key").symlink_to(e.base / "other.example.org.key")),
])
def test_a_store_clone_is_removed_only_when_nothing_is_lost_with_it(ended, step, unmet):
    ended.prove()
    unmet(ended)
    code, log, _ = ended.run(answers=["remove"])
    assert code == 1, log
    assert last_line(log).startswith(f'RESULT: STOPPED at "{step}"'), log
    assert all(os.path.lexists(p) for p in ended.paths)


def test_the_touch_the_closing_set_up_here_does_not_stop_the_end(ended):
    ended.prove()
    identity, wrapped = ended.base / f"{KEY}.se-identity", ended.base / f"{KEY}.key.se.age"
    ended.settings.write_text(
        f'[git-crypt]\nunlock = ["/opt/homebrew/bin/age", "-d", "-i", "{identity}", '
        f'"{wrapped}"]\n')
    code, log, _ = ended.run("--dry-run")
    assert code == 0, log



# -- the reading of macOS's PATH entries (path_reading.py) -------------------------------------
# The guest is Linux: the script runs on a fixture tree and a stand-in for path_helper. What
# only the Mac shows (its mount table's options, diskutil, hdiutil, cryptexd, the group daemon) is
# modelled by the shape of macOS's `mount` lines below, not observed, and is what the first run
# on the Mac reports.

MAC_MOUNTS = """\
/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)
devfs on /dev (devfs, local, nobrowse)
/dev/disk3s6 on /System/Volumes/VM (apfs, local, noexec, journaled, nobrowse)
/dev/disk4s1 on /System/Volumes/Preboot/Cryptexes/App (apfs, local, read-only, nobrowse)
/dev/disk5s1 on /private/var/run/com.apple.security.cryptexd/mnt/a b (apfs, local, read-only)
"""


def reading_module():
    from importlib.util import module_from_spec, spec_from_file_location

    saved = list(sys.path)
    sys.path.insert(0, str(PROBE))  # handlib lies beside the script
    try:
        spec = spec_from_file_location("path_reading", READING)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


def test_the_mount_table_is_read_with_its_options_and_a_point_with_a_space():
    reading = reading_module()
    table = reading.mounts(MAC_MOUNTS)
    assert table["/"] == ("/dev/disk3s1s1", "apfs, sealed, local, read-only, journaled")
    assert table["/private/var/run/com.apple.security.cryptexd/mnt/a b"][1] == \
        "apfs, local, read-only"
    assert len(table) == 5


@pytest.mark.parametrize("path,point", [
    ("/System/Cryptexes/App/usr/bin", "/"),
    ("/System/Volumes/Preboot/Cryptexes/App/usr/bin", "/System/Volumes/Preboot/Cryptexes/App"),
    ("/System/Volumes/Preboot/Cryptexes", "/"),
    ("/System/Volumes/VMx/y", "/"),
])
def test_a_path_lies_on_the_longest_mount_above_it(path, point):
    reading = reading_module()
    assert reading.enclosing(reading.mounts(MAC_MOUNTS), path) == point


@pytest.fixture
def tree(tmp_path: Path):
    """What the Mac's entries look like in the bits the check reads, in a tree of our own: a
    link on the way (as /var is), a directory every account can write, one only a group can
    write, one nobody else can, and an entry that does not exist."""
    base = tmp_path / "tree"
    (base / "real" / "ex").mkdir(parents=True)
    (base / "link").symlink_to("real")
    (base / "real" / "open").mkdir(mode=0o777)
    (base / "real" / "open").chmod(0o777)
    (base / "real" / "closed").mkdir()
    (base / "real" / "closed").chmod(0o755)
    (base / "real" / "ex" / "bin").mkdir()
    helper = tmp_path / "path_helper"
    entries = f"{base}/link/ex/bin:{base}/real/closed:/usr/bin"
    helper.write_text(f'#!/bin/sh\necho \'PATH="{entries}"; export PATH;\'\n')
    helper.chmod(0o755)
    return base, helper


def reading_run(tmp_path: Path, tree, *finding: str, env=None):
    base, helper = tree
    done = subprocess.run(
        [sys.executable, str(READING), "--log-dir", str(tmp_path / "logs"),
         "--path-helper", str(helper), "--parents", str(base / "real" / "open"),
         "--finding", *finding],
        capture_output=True, text=True, check=False, cwd=str(tmp_path),
        env={k: v for k, v in {**os.environ, **(env or {})}.items() if k != "CLAUDECODE"})
    logs = list((tmp_path / "logs").glob("path-reading-*.log"))
    return done, logs[0].read_text() if logs else ""


def test_the_reading_names_every_directory_on_the_way_and_what_the_check_would_look_at(
        tmp_path, tree):
    base, _ = tree
    done, log = reading_run(tmp_path, tree, str(base / "link" / "ex" / "bin"),
                            str(base / "real" / "absent" / "bin"))
    assert done.returncode == 0, done.stderr + log
    assert last_line(log) == "RESULT: PASS"
    # the path-helper entries are read too, once; the link's target is walked as the lookup does
    assert f"{base}/link: link" in log and "link to: real" in log
    assert f"{base}/real/ex/bin: dir" in log
    assert f"not read (not named by the finding, no cryptex in its name): {base}/real/closed" in log
    assert "not read (not named by the finding, no cryptex in its name): /usr/bin" in log
    assert "exists: False" in log and "a program can only be put there" in log
    assert "mount point:" in log
    assert f"{base}/real/open: dir drwxrwxrwx" in log
    assert "other-write" in log
    # printed last: the log's path
    assert done.stdout.rstrip("\n").splitlines()[-1] == f"the log: {tmp_path / 'logs'}/" + \
        next((tmp_path / "logs").glob("path-reading-*.log")).name


def test_the_reading_changes_nothing_it_reads(tmp_path, tree):
    base, _ = tree

    def snapshot():
        return sorted((str(p), p.lstat().st_mode, p.lstat().st_mtime_ns)
                      for p in base.rglob("*"))

    before = snapshot()
    done, log = reading_run(tmp_path, tree, str(base / "link" / "ex" / "bin"))
    assert done.returncode == 0, done.stderr + log
    assert snapshot() == before


def test_the_reading_says_where_it_is_not_on_a_mac(tmp_path, tree):
    base, _ = tree
    done, log = reading_run(tmp_path, tree, str(base / "real" / "ex" / "bin"))
    if os.uname().sysname != "Darwin":
        assert "NOT A MAC" in log


# -- the try of the throwaway host key: which tool it runs, and what it names before it asks -----

TRY = PROBE / "verda_first_contact.py"
TRIAL_COMMIT = "0123456789abcdef0123456789abcdef01234567"
# The product tool as the try meets it: its version line, its refusal of a build that is not the
# site's pin unless the command is asked `--other-release` (the product's own words, from its own
# function), the check run's words. Each call is written to `calls` beside it.
TRY_TOOL = r'''#!/usr/bin/env python3
import sys
from pathlib import Path

here = Path(sys.argv[0]).parent
args = sys.argv[1:]
(here / "calls").open("a").write(" ".join(args) + "\n")
asked = args[:1] == ["--other-release"]
words = args[1:] if asked else args
if words == ["--version"]:
    print((here / "version").read_text().strip())
elif words[:1] == ["play"] and not asked:
    print((here / "refusal").read_text().strip(), file=sys.stderr)
    sys.exit(2)
elif words[:1] == ["play"]:
    print((here / "check-run").read_text().strip())
'''


def try_run(tmp_path: Path, *args: str, built_from: str = TRIAL_COMMIT):
    from fundament_cli.converge import release

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True)
    tool = stand_in(bin_dir / "fundament", TRY_TOOL)
    for name in ("ssh", "ssh-keygen", "ssh-keyscan"):
        stand_in(bin_dir / name, "#!/bin/sh\nexit 0\n")
    (bin_dir / "version").write_text(
        f"fundament 0.8.0 (not a release: a source tree; built from {built_from})\n")
    (bin_dir / "refusal").write_text("fundament: refused: " + release.pin_refusal("0.7.1") + "\n")
    (bin_dir / "check-run").write_text(
        "Check mode: node-builder has no instance and nothing is ordered. The real run orders "
        "CPU.4V.16G (spot) in FIN-03.\nImage Base image, SSH key automation.\n"
        "OS volume os-node-builder, 100 GB.\n"
        "node-builder is born with a host key the controller makes for it.\n")
    site = tmp_path / "site"
    (site / "hosts").mkdir(parents=True)
    (site / "site.yml").write_text('name: example\nrelease: "0.7.1"\n')
    (site / "hosts" / "node-builder.yml").write_text(
        "kind: cloud_vm\npresence: ephemeral\nplacement:\n  provider: cloudy\n"
        "  account: admin\n  instance_type: CPU.4V.16G\n")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    done = subprocess.run(
        [sys.executable, str(TRY), "--host", "node-builder", "--dry-run", "--fundament", tool,
         "--log-dir", str(tmp_path / "logs"), "--system-path", f"{bin_dir}:/usr/bin:/bin", *args],
        cwd=site / "hosts", env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    calls = (bin_dir / "calls").read_text().splitlines() if (bin_dir / "calls").exists() else []
    return done, calls


def test_a_trial_run_asks_for_another_build_and_one_without_it_meets_the_products_refusal(tmp_path):
    trial, calls = try_run(tmp_path / "trial", "--trial", TRIAL_COMMIT)
    assert trial.returncode == 0, trial.stdout + trial.stderr
    assert calls[0] == "--version" and len(calls) > 2
    assert all(call.startswith("--other-release ") for call in calls[1:]), calls
    out = trial.stdout
    assert "site: example at" in out and "pins release 0.7.1" in out
    assert "billed to: site example" in out and "provider cloudy, account admin" in out
    assert "orders CPU.4V.16G (spot) in FIN-03" in out
    assert (f"RESULT: PASS (dry run: nothing was ordered; TRIAL on product commit "
            f"{TRIAL_COMMIT}") in out

    pinned, calls = try_run(tmp_path / "pinned")
    assert pinned.returncode == 1
    assert not any("--other-release" in call for call in calls)
    result = next(ln for ln in pinned.stdout.splitlines() if ln.startswith("RESULT: "))
    assert result.startswith('RESULT: STOPPED at "the check run"')
    assert "a run takes the release it pins" in result

    wrong, calls = try_run(tmp_path / "wrong", "--trial", TRIAL_COMMIT, built_from="f" * 40)
    assert wrong.returncode == 1 and calls == ["--version"]
    assert "is built from the trial commit" in wrong.stdout


def load_try_module():
    from importlib.util import module_from_spec, spec_from_file_location

    saved = list(sys.path)
    sys.path.insert(0, str(PROBE))  # handlib lies beside the script
    try:
        spec = spec_from_file_location("verda_first_contact", TRY)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved
    return module


def test_an_exit_3_that_is_no_host_key_refusal_ends_the_try_at_once(monkeypatch):
    module = load_try_module()

    class Said:
        def begin(self, *words):
            pass

        def say(self, text="", **_):
            pass

    refusal = ("probe: node-builder presented SHA256:abc, which is neither its public half "
               "(none) nor the line carried for it (SHA256:def)\n"
               "refused: host key(s) refused before the play (exit 3): node-builder\n")
    arrived = ("probe: node-builder: presents the line carried for it\n"
               "failed: secret_gate: missing; import them with `fundament secret put`: "
               "host/node-builder/ldap-client\n")
    answers = [(3, refusal), (3, refusal), (0, "probe: node-builder: presents the line "
                                               "carried for it\n")]
    pauses = []
    monkeypatch.setattr(module.time, "sleep", pauses.append)

    def contact(answers):
        asked = []
        run = object.__new__(module.Try)
        run.hand = Said()
        run.converge = lambda *flags: (asked.append(flags), answers[len(asked) - 1])[1]
        return run, asked

    run, asked = contact(answers)
    run.first_contact()  # a refused host key is polled again until the carried key shows
    assert len(asked) == 3 and len(pauses) == 2

    pauses.clear()
    run, asked = contact([(3, arrived)] * module.POLLS)
    with pytest.raises(module.Stop) as stopped:
        run.first_contact()
    assert len(asked) == 1 and not pauses
    assert "secret_gate: missing" in stopped.value.reason

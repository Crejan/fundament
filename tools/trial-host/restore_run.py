#!/usr/bin/env python3
"""The restore run: the check of the invariant
`a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded`.

    TRIAL_HOST_HOME=<state> TRIAL_HOST_SSH_PORT=<port> python3 tools/trial-host/restore_run.py

One command: PASS with one record line, or the first deviation (FAIL, exit status 1). Both
variables are required, so that no call reaches another state's machine. The state holds the
snapshots `fresh`, `zulip-installed` (the chat server installed with the product of the tree,
organisation and bots made, a stand-in for the off-site repository inside it) and
`installed-bare` (installed, nothing of its own made, the stand-in up). The run works on
restores of them and takes no snapshot of its own.

What it does, in order: preconditions (snapshots, room, the vendor's push name in no list, the
site copy stating the push value false); the product of this tree under the state; on the
installed machine a marker only the dump brings back, the backup unit, the repository carried
out; on the bare machine the repository carried in, the backup unit refusing and naming the guard
file, ONE converge, then the marker, the organisation and the bots of the dump, nothing made by
the role, the guard file, no seed; the first backup, which holds the marker. The machine is
stopped and the scratch removed on every way out, a Ctrl-C included. One log under the state,
`restore-run/`: it holds the site copy's names and stays there.

Stdlib only, like everything in tools/. The page is README.md next to this file.
"""

from __future__ import annotations

import datetime
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import trial_host as th

PROPERTY = "a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded"
INSTALLED, BARE = "zulip-installed", "installed-bare"
SNAPSHOTS = ("fresh", INSTALLED, BARE)
ENTRY = "chat"
GUARD = f"/var/lib/fundament/restore/{ENTRY}.initialized"
REPOSITORY = "/srv/standin/chat"
PUSH_NAME = "push.zulipchat.com"
FREE_DISK = 40 * 1024**3
FREE_MEMORY = 12 * 1024**3
# The role's task that makes an organisation where the server has none, and the missing bots.
MAKING_TASK = "Make the organisation where there is none, and the missing bots"
PROBE = Path(__file__).resolve().parent / "restore_probe.py"
ZULIP_SHELL = "su zulip -c 'env FUNDAMENT_RESTORE_MARKER={marker} FUNDAMENT_RESTORE_MAKE={make} " \
              "/home/zulip/deployments/current/manage.py shell'"


class Deviation(Exception):
    """The first thing that is not as the property says; the run stops there."""


def stage(text: str) -> None:
    th.say(text)
    if LOG:
        LOG.write(f"{datetime.datetime.now(datetime.UTC):%FT%TZ} {text}\n")
        LOG.flush()


def expect(ok: bool, text: str) -> None:
    if not ok:
        raise Deviation(text)
    stage(f"ok: {text}")


LOG = None


# --- preconditions --------------------------------------------------------------------------


def refuse_push_name() -> None:
    """The vendor's push service registers a machine and accepts terms in a site's name: no list
    this state's proxy reads may let it through, and the run refuses before it starts one."""
    lists = [name for name, _ in th.ALLOW]
    for source in (th.HOME / "allow-extra.txt", th.path("allow.txt")):
        if source.exists():
            lines = source.read_text().splitlines()
            lists += [line.split("#")[0].strip().lower() for line in lines]
    if th.allowed(PUSH_NAME, 443, [name for name in lists if name]):
        raise Deviation(f"the state's proxy lets {PUSH_NAME} through: remove it from the list that "
                        "allows it (allow-extra.txt, or the program's own list); no trial runs "
                        "with it")


def snapshot_names() -> dict[str, list[str]]:
    names = {}
    for disk in ("root.qcow2", "data.qcow2"):
        out = th.run([th.tool("qemu-img"), "snapshot", "-l", str(th.path(disk))],
                     env=th.prog_env(), capture_output=True, text=True).stdout
        rows = [line.split() for line in out.splitlines()]
        names[disk] = [row[1] for row in rows if len(row) > 1 and row[0].isdigit()]
    return names


def memory_available() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise Deviation("/proc/meminfo has no MemAvailable")


def push_value_false(host: str) -> bool:
    """The trial copy of the site states the push value false for the host; never set here."""
    text = (th.site_dir() / "hosts" / f"{host}.yml").read_text()
    wanted = r"^\s*fundament\.edge\.zulip\.zulip_enable_push_and_agree_to_terms:\s*false\s*$"
    return re.search(wanted, text, re.M) is not None


def preconditions(host: str) -> None:
    for var in ("TRIAL_HOST_HOME", "TRIAL_HOST_SSH_PORT"):
        if var not in os.environ:
            raise Deviation(f"{var} is not set: without both, a call reaches another machine")
    pid = th.pid_alive()
    if pid:
        raise Deviation(f"a machine of this state runs (pid {pid}): wait for it or ask the mayor; "
                        "this run never touches a running machine")
    refuse_push_name()
    stage(f"ok: {PUSH_NAME} is in no list of the state")
    have = snapshot_names()
    missing = {disk: [s for s in SNAPSHOTS if s not in names] for disk, names in have.items()}
    if any(missing.values()):
        raise Deviation(f"snapshots missing, by disk: {missing}")
    stage(f"ok: the snapshots {', '.join(SNAPSHOTS)} exist on both disks")
    free = shutil.disk_usage(th.HOME).free
    expect(free >= FREE_DISK, f"{free // 1024**3} GiB free under the state (floor 40)")
    memory = memory_available()
    expect(memory >= FREE_MEMORY, f"{memory // 1024**3} GiB of memory available (floor 12)")
    expect(push_value_false(host), "the trial copy of the site states the push value false")


# --- the machine ----------------------------------------------------------------------------


def ssh(command: str, *, data: bytes | None = None, timeout: int = 900, out=None):
    return subprocess.run([*th.ssh_base(), command], input=data, stdout=out or subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout)


def on_machine(command: str, *, timeout: int = 900) -> str:
    done = ssh(command, timeout=timeout)
    if done.returncode:
        raise Deviation(f"`{command[:60]}` on the machine: status {done.returncode}")
    return done.stdout.decode(errors="replace")


def machine_status(command: str) -> tuple[int, str]:
    done = ssh(command)
    return done.returncode, (done.stdout + done.stderr).decode(errors="replace")


def from_snapshot(name: str) -> None:
    th.stop()
    th.snapshot_disks("restore", name)
    th.boot()
    stage(f"the machine is the snapshot `{name}`")


def probe(marker: str, make: bool = False) -> dict[str, str]:
    out = ssh(ZULIP_SHELL.format(marker=shlex.quote(marker), make="1" if make else "0"),
              data=PROBE.read_bytes(), timeout=900)
    text = out.stdout.decode(errors="replace")
    found = dict(line[len("probe: "):].split(" ", 1) for line in text.splitlines()
                 if line.startswith("probe: "))
    if out.returncode or len(found) != 4:
        raise Deviation("the probe in the server's shell gave no answer (status "
                        f"{out.returncode}); its stderr is in the log")
    if LOG:
        LOG.write(out.stderr.decode(errors="replace")[-2000:])
    return found


def repository_snapshots() -> set[str]:
    """The ids of the snapshots the repository holds, read from its own files in the stand-in:
    before the converge the machine's known_hosts line for the stand-in is not the one its own
    stand-in presents, so no restic call reaches it yet."""
    return set(on_machine(f"ls {REPOSITORY}/{ENTRY}/snapshots").split())


def holds_marker(snapshot: str, marker: str) -> bool:
    scratch = f"/var/tmp/restore-run-{secrets.token_hex(4)}"
    try:
        on_machine(f"fundament-backup restore {ENTRY} {snapshot} --into {scratch} >/dev/null")
        code, _ = machine_status(f"grep -rqaF -- {shlex.quote(marker)} {scratch}")
        return code == 0
    finally:
        machine_status(f"rm -rf -- {scratch}")


# --- the run --------------------------------------------------------------------------------


def converge(host: str, log: Path) -> Path:
    """ONE converge on the trial site; its output is `log`. Returns the run's own ansible.log,
    which the converge's output names."""
    th.commit_site("trial: left in the site before the run")
    cmd = ["fundament", "--other-release", "converge", "--site", str(th.site_dir()),
           "--limit", host, "--no-hubs", "--at", f"{host}={th.TRIAL_ADDRESS}"]
    with log.open("ab") as out:
        done = subprocess.run(cmd, env=th.product_env(), stdout=out, stderr=subprocess.STDOUT)
    th.commit_site("trial: public halves written by `fundament converge`")
    text = log.read_text(errors="replace")
    recap = re.search(rf"^recap {re.escape(host)}: .*\bfailures=(\d+)", text, re.M)
    expect(done.returncode == 0 and recap is not None and recap.group(1) == "0",
           f"the converge ended with status {done.returncode}, failed={recap and recap.group(1)}")
    where = re.search(r"^log: (.+)$", text, re.M)
    if where is None or not Path(where.group(1)).is_file():
        raise Deviation("the converge's output names no readable run log: what the role made "
                        "cannot be read")
    return Path(where.group(1))


def made_by_the_role(ansible_log: Path) -> int:
    """What the role's task that makes the organisation and the bots reports: the task is
    `changed` exactly where its program printed `fundament: made` (its own changed_when), and a
    log without the task cannot show that nothing was made."""
    lines = ansible_log.read_text(errors="replace").splitlines()
    starts = [n for n, line in enumerate(lines) if f": {MAKING_TASK}]" in line]
    if len(starts) != 1:
        raise Deviation(f"the run log has {len(starts)} tasks `{MAKING_TASK}`, not one: the role's "
                        "wording changed, and this check with it")
    count = 0
    for line in lines[starts[0] + 1:]:
        if " TASK [" in line:
            break
        count += "INFO| changed:" in line
    return count


def product_commit() -> str:
    root = th.HERE.parent.parent
    sha = th.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                 text=True).stdout.strip()
    dirty = th.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no"],
                   capture_output=True, text=True).stdout.strip()
    return sha + (" (the tree has uncommitted changes)" if dirty else "")


def the_run(host: str, work: Path, log: Path) -> None:
    """`log` is the converge's output alone: its count of what the role made is the run's."""
    marker = f"fundament-restore-marker-{secrets.token_hex(4)}"
    stage(f"the marker is the stream {marker}")
    th.cmd_install_product(None)  # type: ignore[arg-type]

    # b. the installed machine: a marker only the dump brings back, the unit, the repository out
    from_snapshot(INSTALLED)
    before = probe(marker, make=True)
    expect(before["marker"] == "1" and before["realms"] == "1" and int(before["bots"]) > 0,
           "the installed machine has its organisation, its bots and the marker")
    held = repository_snapshots()
    code, _ = machine_status("systemctl start backup-chat.service")
    expect(code == 0, "the backup unit ran on the installed machine")
    made = repository_snapshots() - held
    expect(len(made) == 1, "the backup unit made one snapshot")
    newest = made.pop()
    expect(holds_marker(newest[:8], marker), "the newest snapshot holds the marker")
    carried = work / "repository.tar"
    with carried.open("wb") as out:
        done = ssh(f"tar -C {REPOSITORY} -cf - {ENTRY}", out=out)
    expect(done.returncode == 0 and carried.stat().st_size > 0, "the repository is carried out")

    # the stand-in of a machine that is installed and has no state of the service
    from_snapshot(BARE)
    expect(probe(marker)["realms"] == "0", "the bare machine has no organisation")
    expect(machine_status(f"test -e {GUARD}")[0] != 0, "the bare machine has no guard file")
    on_machine(f"rm -rf {REPOSITORY}/{ENTRY}")
    done = ssh(f"tar -C {REPOSITORY} -xf -", data=carried.read_bytes())
    expect(done.returncode == 0, "the repository is carried in")
    carried_ids = repository_snapshots()
    expect(newest in carried_ids, "the stand-in holds the newest snapshot of the installed machine")

    # c. before the restore, the backup of a never-restored service refuses and names the guard
    code, said = machine_status("systemctl start backup-chat.service; "
                                "journalctl -u backup-chat.service -n 20 --no-pager -o cat")
    expect(f"{GUARD} is absent" in said, "the backup unit of the bare machine fails and names the "
           "guard file")

    # d. ONE converge
    ansible_log = converge(host, log)
    after = probe(marker)
    expect(after["marker"] == "1", "the marker is there")
    expect(after["realms"] == "1" and after["realm_stamps"] == before["realm_stamps"],
           "the organisation is the dump's (its id and creation time are the installed machine's)")
    expect(after["bots"] == before["bots"], "the bots are the dump's (their number is the same)")
    made = made_by_the_role(ansible_log)
    expect(made == 0, f"the role made no organisation and no bot (made count {made})")
    expect(machine_status(f"test -e {GUARD}")[0] == 0, "the guard file exists")
    expect(repository_snapshots() == carried_ids, "no seed was made (the repository holds the "
           "same snapshots as carried in)")

    # e. the first backup after it
    code, _ = machine_status("systemctl start backup-chat.service")
    expect(code == 0, "the first backup after the restore ran")
    fresh = repository_snapshots() - carried_ids
    expect(len(fresh) == 1, "the first backup made one new snapshot")
    expect(holds_marker(fresh.pop()[:8], marker), "the new snapshot holds the marker")


def interrupt(*_: object) -> None:
    raise KeyboardInterrupt


def main() -> int:
    global LOG
    started = time.monotonic()
    signal.signal(signal.SIGTERM, interrupt)
    host = th.state().get("hostname", "")
    work = th.HOME / "restore-run"
    work.mkdir(exist_ok=True)
    stamp = f"{datetime.datetime.now(datetime.UTC):%Y%m%dT%H%M%SZ}"
    LOG = (work / f"{stamp}.log").open("a")
    converge_log = work / f"{stamp}-converge.log"
    scratch = work / f"carry-{stamp}"
    scratch.mkdir()
    result = "PASS"
    try:
        preconditions(host)
        th.ensure_programs()
        before = snapshot_names()
        the_run(host, scratch, converge_log)
        th.stop()
        expect(snapshot_names() == before, "the state's snapshots are as they were")
    except Deviation as why:
        result = f"FAIL: {why}"
    except KeyboardInterrupt:
        result = "FAIL: interrupted"
    finally:
        th.stop()
        shutil.rmtree(scratch, ignore_errors=True)
    seconds = round(time.monotonic() - started)
    state = th.state()
    machine = (f"{th.HOME.name}, {state.get('os', 'unknown')} cloud image, "
               f"snapshots {INSTALLED} and {BARE}")
    print(f"record: {PROPERTY} | {datetime.date.today()} | commit {product_commit()} | "
          f"{machine} | {result} | {seconds // 60} min | log {LOG.name}")
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

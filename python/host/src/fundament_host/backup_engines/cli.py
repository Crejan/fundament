"""Every backup this host is declared to make, and what an admin does with one.

    fundament-backup run <name>                       the timer's verb
    fundament-backup prune <name> [--dry-run]         thin the target by the declared policy
    fundament-backup check <name>                     read the target back; the result is a metric
    fundament-backup verify <name> [--dry-run]        the restore test, against the target
    fundament-backup snapshots <name> [--pool <pool>] what the target holds
    fundament-backup restore <name> <snapshot> [<path>] --into <dir>
    fundament-backup restore <name> <snapshot> --as-dataset <new>   a whole dataset back (zfs_send)
    fundament-backup mount <name> [--at <dir>] [--hours N]    browse a restic target as a tree
    fundament-backup unmount <name> [--at <dir>]
    fundament-backup unlock <name>                    remove restic's stale locks from the target
    fundament-backup cold-restore <name>              prove a repository from the store alone

`<name>` is an entry of the site's backups.yml for this host; the role
fundament.storage.backup renders them into the settings file read here, and
schedules run, prune and check as monitored jobs. This file is
the part every engine shares: the verbs, the settings, the exit codes. What a
verb does is the engine's, one module beside this file per engine.

Exit 75 is a lock that was not had after its wait; nothing here skips.
A repository has one writer. On an instance that is not it - a rehearsal, the
old VM beside the new - `run` and `prune` are refused, typed by hand too: its
dump would become the newest snapshot of the live service's repository.
A restore never writes into a live dataset: `--into` is a new or an empty
directory, and moving what arrives there is the admin's own act.
`cold-restore` runs on a host that owns no entry of the repository: the role
fundament.storage.restore_host renders its own settings file (`cold_restores`), and the verb
reads the repository and never writes it.
"""

import argparse
import importlib
import inspect
import signal
import sys

from fundament_host import EXIT_BUSY, CommandFailed, LockBusy, env, journal, load_settings

DEFAULT_SETTINGS = "/etc/fundament/backup.json"
COLD_SETTINGS = "/etc/fundament/cold-restore.json"
ENGINES = {
    "restic": "fundament_host.backup_engines.restic_engine",
    "zfs_send": "fundament_host.backup_engines.zfs_send",
}
WRITES = ("run", "prune", "unlock")  # unlock: a lock in the repository is the writer's to remove
# shorter than a run waits for the lock a mount holds (fundament_model.backup_plan holds the two
# together)
MOUNT_HOURS = 2.0
HOURS = {
    "restore": 24.0,
    "mount": MOUNT_HOURS,
}  # the deadline of a verb that holds a lock, when none is typed

log = journal("fundament-backup")


def hours(text: str) -> float:
    """A lifetime or a deadline: bounded, because the verb holds a lock for it."""
    value = float(text)
    if not 0 < value <= 72:
        raise argparse.ArgumentTypeError("between 0 and 72 hours")
    return value


def arguments(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="fundament-backup", description="Run, list, restore and check the declared backups."
    )
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="verb")

    def verb(name: str, text: str) -> argparse.ArgumentParser:
        added = verbs.add_parser(name, help=text)
        added.add_argument("name", help="an entry of `backups` for this host")
        return added

    verb("run", "back the source up to the target")
    verb("prune", "thin the target by the declared policy").add_argument(
        "--dry-run", action="store_true"
    )
    verb("check", "read the target back and publish the result")
    verb("verify", "restore one file per source and compare it").add_argument(
        "--dry-run", action="store_true"
    )
    verb("snapshots", "list what the target holds").add_argument(
        "--pool", default="", help="of a pool class, when more than one pool is attached"
    )
    restore = verb("restore", "take a snapshot, or one path of it, out of the target")
    restore.add_argument("snapshot", help="an id from `snapshots`")
    restore.add_argument(
        "path", nargs="?", default="", help="inside the snapshot; all of it when left out"
    )
    restore.add_argument("--into", default="", help="a new or an empty directory")
    restore.add_argument(
        "--as-dataset", default="", help="a new dataset the whole snapshot is sent back into"
    )
    restore.add_argument(
        "--hours",
        type=hours,
        help="the deadline: a restore holds the target's lock (a day unless given)",
    )
    mount = verb("mount", "browse the target as a tree until `unmount` or the lifetime ends")
    mount.add_argument("--at", default="")
    mount.add_argument(
        "--hours",
        type=hours,
        help=f"the lifetime: a mount holds the target's lock ({MOUNT_HOURS:g}h unless given)",
    )
    verb("unmount", "end a mount").add_argument("--at", default="")
    verb("unlock", "remove the locks a killed restic left in the target; a live holder's stays")
    verb("cold-restore", "restore one file per source from the repository alone and read it back")
    verb(
        "reprovision",
        "restore a fresh service from its repository, or prove there is nothing to restore",
    )
    return parser.parse_args(argv)


def _terminated(number, _frame):
    log.error(
        "%s: undoing what is mounted or imported and giving the locks up",
        signal.Signals(number).name,
    )
    raise SystemExit(
        1
    )  # raised, so the child is killed and every `finally` and `with` on the way out runs


def main(argv: list | None = None) -> int:
    args = arguments(sys.argv[1:] if argv is None else argv)
    for number in (
        signal.SIGTERM,
        signal.SIGHUP,
        signal.SIGQUIT,
    ):  # HUP: a verb typed over an SSH session that dropped
        signal.signal(number, _terminated)
    cold = args.verb == "cold-restore"
    path = (
        env("FUNDAMENT_COLD_RESTORE_SETTINGS", COLD_SETTINGS)
        if cold
        else env("FUNDAMENT_BACKUP_SETTINGS", DEFAULT_SETTINGS)
    )
    table = "cold_restores" if cold else "backups"
    declared = load_settings(path, {table: (dict, {})})[table]
    if args.name not in declared:
        log.error(
            "%s declares no backup %r for this host; it has: %s",
            path,
            args.name,
            ", ".join(sorted(declared)) or "none",
        )
        return 1
    entry = declared[args.name]
    engine = importlib.import_module(
        "fundament_host.backup_engines.cold_restore" if cold else ENGINES[entry["engine"]]
    )
    cfg = {**engine.DEFAULTS, **entry, "name": args.name}
    missing = [key for key in engine.REQUIRED if key not in cfg]
    if missing:
        log.error(
            "%s lacks %s for %s: nothing is run on a guess", path, ", ".join(missing), args.name
        )
        return 1
    if args.verb in WRITES and not cfg["writer"]:
        log.error(
            "this instance is not the writer of %s (backup_writer is off): %s is refused",
            cfg["target"],
            args.verb,
        )
        return 1
    options = {key: value for key, value in vars(args).items() if key not in ("verb", "name")}
    if args.verb == "reprovision":  # run by the role before the service first starts
        engine = importlib.import_module("fundament_host.backup_engines.reprovision")
    call = getattr(engine, args.verb.replace("-", "_"))
    taken = inspect.signature(call).parameters
    refused = [
        key for key, value in options.items() if key not in taken and value
    ]  # typed, and not this engine's
    if refused:
        log.error(
            "--%s is not something %s does for a %s target",
            refused[0].replace("_", "-"),
            args.verb,
            entry.get("engine", "restic"),
        )
        return 1
    if "hours" in taken and options.get("hours") is None:
        options["hours"] = HOURS[args.verb]
    try:
        return call(cfg, **{key: value for key, value in options.items() if key in taken})
    except LockBusy as busy:
        log.error("%s", busy)
        return EXIT_BUSY
    except (
        CommandFailed,
        OSError,
    ) as broken:  # OSError: a ledger or a lock file that cannot be written
        log.error("%s", broken)
        return 1
    except Exception as crashed:  # noqa: BLE001 - the traceback still propagates
        log.error("crashed: %s: %s", type(crashed).__name__, crashed)
        raise


if __name__ == "__main__":
    sys.exit(main())

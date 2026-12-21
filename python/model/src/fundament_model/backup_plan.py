"""A host's backup entries turned into what the role and the program read: one renderer.

The kit's settings file, preserve's file per entry, the monitored jobs and the sanoid
sections come from here, so the host and the monitor cannot expand an entry differently, and
a wrong entry is refused by name before anything is rendered.
"""

from __future__ import annotations

import hashlib
import re
import shlex
from dataclasses import dataclass
from typing import Any

from .datasets import (
    backups_on,
    cold_restores_on,
    datasets_on,
    pools_on,
    runs_sanoid,
    snapshot_policy,
    zfs_dataset,
)
from .entities import BackupEntry, Repository, Site, SnapshotPolicy
from .errors import ModelError
from .homes import homes_on_pools
from .homes import zfs_name as home_name
from .people import converged

PROGRAM = "/usr/local/sbin/fundament-backup"
PRESERVE = "/usr/local/bin/preserve"
SETTINGS_FILE = "/etc/fundament/backup.json"
SECRET_DIR = "/etc/fundament/backup"
LOCK_DIR = "/run"
STATE_DIR = "/var/lib/fundament"
KNOWN_HOSTS = f"{SECRET_DIR}/known_hosts"
VERIFY_LOG = f"{STATE_DIR}/restore-tests.log"
# What a host that proves repositories it does not own holds: its own copies of their secrets and
# of the pinned host keys, beside none of the backup role's (a host may be both).
COLD_SETTINGS_FILE = "/etc/fundament/cold-restore.json"
COLD_SECRET_DIR = "/etc/fundament/cold-restore"
COLD_LOG = f"{STATE_DIR}/cold-restore.log"
# on the root filesystem: a restored copy never enters a live dataset
SCRATCH_DIR = f"{STATE_DIR}/scratch"
RESTORE_DIR = f"{STATE_DIR}/restore"
DUMP_DIR = f"{STATE_DIR}/dumps"
MARKER_DIR = f"{STATE_DIR}/preserve"  # preserve's start markers, one directory per entry
METRIC_PREFIX = "fundament_"  # preserve's families then read as the kit's
VERIFY_EXPORTER = "/usr/local/bin/fundament-restore-test-exporter"
STATUS_EXPORTER = "/usr/local/bin/fundament-zfs-status-exporter"
# Source kinds and the target kind each engine serves: the engine follows the target, and
# `preserve` is stated where an entry's repository is preserve's to write.
ENGINES = {"restic": (frozenset({"zfs", "service", "tree"}), "restic"),
           "zfs_send": (frozenset({"zfs"}), "zpool_class"),
           "preserve": (frozenset({"zfs", "service", "tree"}), "restic")}
ENGINE_OF_TARGET = {"restic": "restic", "zpool_class": "zfs_send"}
# Reserved for documentation and tests (RFC 2606, RFC 6761): no provider answers under them.
EXAMPLE_DOMAINS = ("example", "invalid", "test", "example.com", "example.net", "example.org")
MARGIN_SEC = 600  # a unit outlives the waits and deadlines inside it
STOP_TIMEOUT = "5min"  # exports and unmounts after SIGTERM need more than systemd's 90 s
MOUNT_HOURS = 2  # the default lifetime of a mount, which holds the repository lock as a run does
# What must read the same on the host and on the monitor; backups.yml overrides.
DEFAULTS = {"lock_wait": "23400s", "read_lock_wait": "600s", "dataset_timeout": "14400s",
            "sync_timeout": "21600s", "prune_lock_wait": "14400s", "check_lock_wait": "14400s",
            "verify_lock_wait": "3600s", "upload_limit_hours": "8-22"}
_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_HOURS = re.compile(r"([0-9]{1,2})-([0-9]{1,2})")
VERBS = ("prune", "check", "verify")
# preserve's names, as it reads them (a ledger label and a metric label).
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_KEEP = ("last", "hourly", "daily", "weekly", "monthly", "yearly")
# restic's duration form, each unit at most once and in this order, as preserve reads it.
_WITHIN = re.compile(r"([0-9]+y)?([0-9]+m)?([0-9]+d)?([0-9]+h)?")
_REPACK = re.compile(r"([0-9]+)[kmgtKMGT]?")


def seconds(value: Any, where: str) -> int:
    """`12h` in seconds; a bare number is seconds already."""
    text = str(value)
    try:
        return int(text[:-1]) * _UNITS[text[-1]] if text[-1:] in _UNITS else int(text)
    except ValueError:
        raise ModelError([f"{where}: {value!r} is no duration (<n>[smhd])"]) from None


def _required(block: dict[str, Any], key: str, where: str) -> Any:
    if key not in block:
        raise ModelError([f"{where}: states no {key}"])
    return block[key]


def defaults_of(site: Site) -> dict[str, Any]:
    return {**DEFAULTS, **site.backups.defaults}


def engine_of(entry: BackupEntry) -> str:
    """The declared engine, which must serve the entry's source and target."""
    where = f"backup {entry.name}"
    engine = entry.settings.get("engine", ENGINE_OF_TARGET[entry.target[0]])
    if engine not in ENGINES:
        raise ModelError([f"{where}: no engine {engine} ({', '.join(sorted(ENGINES))})"])
    sources, target = ENGINES[engine]
    if entry.source[0] not in sources or entry.target[0] != target:
        raise ModelError([f"{where}: engine {engine} takes a source of {sorted(sources)} and a "
                          f"{target} target"])
    return engine


def _block(entry: BackupEntry, verb: str) -> dict[str, Any] | None:
    return getattr(entry, verb)


def _held(entry: BackupEntry, verb: str) -> int:
    """The longest `verb` holds its target's lock: its deadline, per source for verify."""
    block = _block(entry, verb)
    where = f"backup {entry.name} {verb}"
    longest = seconds(_required(block, "timeout", where), where)
    return longest * int(block.get("datasets", 1)) if verb == "verify" else longest


def check_entry(site: Site, entry: BackupEntry) -> None:
    """A run's unit outlives its wait for the lock, or the exit 75 naming the holder never
    comes; a run outwaits whatever may hold its target, or it fails behind it every time."""
    where = f"backup {entry.name}"
    engine = engine_of(entry)
    defaults = defaults_of(site)
    wait = seconds(defaults["lock_wait"], "backups.yml lock_wait")
    timeout = seconds(_required(entry.settings, "timeout", where), f"{where} timeout")
    _required(entry.settings, "stale_after", where)
    if timeout <= wait + MARGIN_SEC:
        raise ModelError([f"{where}: timeout {entry.settings['timeout']} is not longer than "
                          f"lock_wait {defaults['lock_wait']} plus {MARGIN_SEC}s: a run killed "
                          "while it waits never names what held its target"])
    holds = {verb: _held(entry, verb) for verb in VERBS if _block(entry, verb)}
    if engine == "restic":
        holds["a default mount"] = MOUNT_HOURS * 3600
    for verb, longest in holds.items():
        if longest >= wait:
            raise ModelError([f"{where}: {verb} may hold the target for {longest}s, and a run "
                              f"waits {defaults['lock_wait']} for it (lock_wait): shorten the "
                              "one or lengthen the other"])


def is_preserve(entry: BackupEntry) -> bool:
    return entry.settings.get("engine") == "preserve"


def writer_problems(site: Site) -> list[str]:
    """A repository has one program that writes and prunes it: the kit's restic, or preserve
    on every entry of it, on every host. `restic prune` beside a preserve backup deletes at
    once and relies on a lock preserve does not take, so a mix is refused at load, never
    rendered."""
    by_repository: dict[str, dict[bool, list[str]]] = {}
    for entry in site.backups.entries.values():
        if entry.target[0] == "restic":
            by_repository.setdefault(entry.target[1], {}).setdefault(
                is_preserve(entry), []).append(entry.name)
    return [f"repository {repo}: backup {', '.join(sorted(kinds[True]))} writes it with engine "
            f"preserve and backup {', '.join(sorted(kinds[False]))} without it: one program "
            "writes and prunes a repository, so every entry of it states engine preserve or "
            "none does"
            for repo, kinds in sorted(by_repository.items()) if len(kinds) == 2]


def needs_restic(site: Site, host: str) -> bool:
    """An entry of the host is the kit's restic engine, or the host proves another host's
    repository: zfs_send and preserve run without it.
    No check: it is asked of a site that has problems too."""
    return bool(cold_restores_on(site, host)) or any(
        e.settings.get("engine", ENGINE_OF_TARGET[e.target[0]]) == "restic"
        for e in backups_on(site, host))


def _target_label(entry: BackupEntry) -> str:
    return f"{entry.target[0]}:{entry.target[1]}"


def ledger_target(entry: BackupEntry) -> str:
    """The `target` label of the entry's freshness series: preserve names the repository."""
    return entry.target[1] if is_preserve(entry) else _target_label(entry)


def preserve_file(entry: str) -> str:
    return f"{SECRET_DIR}/{entry}.toml"


def ledger_file(metrics: str, entry: str) -> str:
    return f"{metrics}/fundament_backup_{entry}.prom"


def check_file(metrics: str, entry: str) -> str:
    return f"{metrics}/fundament_backup_check_{entry}.prom"


def snapshots_command(entry: BackupEntry) -> str:
    """What lists the entry's repository, by hand on its host."""
    if is_preserve(entry):
        return f"preserve snapshots {entry.target[1]} --config {preserve_file(entry.name)}"
    return f"fundament-backup snapshots {entry.name}"


def _after_units(site: Site, entry: BackupEntry) -> list[str]:
    kind, value = entry.source
    after = ["network-online.target"]
    if kind == "zfs":
        after.append("zfs.target")
    elif kind == "service":
        units = site.catalogue.service_types[site.services[value].type].units
        after += list(units[:1])
    return after


def check_references(site: Site, host: str) -> None:
    """What the load reports by name, refused here too: the check_table runs on a site that
    has problems, and a binding never raises anything but a ModelError."""
    for entry in backups_on(site, host):
        kind, value = entry.target
        table = site.backups.repositories if kind == "restic" else site.backups.pool_classes
        if value not in table:
            raise ModelError([f"backup {entry.name}: no {kind} target {value}"])
        if entry.source[0] == "service":
            svc = site.services.get(entry.source[1])
            stype = site.catalogue.service_types.get(svc.type) if svc else None
            if stype is None or stype.restore is None:
                raise ModelError([f"backup {entry.name}: service {entry.source[1]} declares no "
                                  "restore"])
        if entry.source[0] == "zfs":
            for root in entry.source[1]:
                if root not in site.storage.datasets and root not in site.storage.pools:
                    raise ModelError([f"backup {entry.name}: no dataset or pool {root}"])


def _command(entry: BackupEntry, verb: str, metrics: str, wait: int) -> str:
    """The unit's command. preserve takes no entry: its file holds this entry alone, and its
    `run` and `verify` take every pair of the file."""
    if not is_preserve(entry):
        return f"{PROGRAM} {verb} {entry.name}"
    words = [PRESERVE, verb]
    if verb in ("prune", "check"):
        words.append(entry.target[1])
    words += ["--config", preserve_file(entry.name)]
    if verb == "run":
        words += ["--ledger", ledger_file(metrics, entry.name)]
    if verb == "check":
        words += ["--metrics", check_file(metrics, entry.name), "--backup", entry.name]
    if verb == "verify":
        words += ["--register", VERIFY_LOG]
    return " ".join([*words, "--lock-wait", str(wait)])


def verb_jobs(entry: BackupEntry) -> list[tuple[str, str, str]]:
    """(verb, job name, stale_after) of the entry's scheduled prune, check and verify: what
    `jobs` installs and the monitor watches."""
    return [(verb, f"backup-{entry.name}-{verb}", str(_required(
        block, "stale_after", f"backup {entry.name} {verb}")))
            for verb in VERBS if (block := _block(entry, verb))]


def jobs(site: Site, host: str, metrics: str) -> dict[str, dict[str, Any]]:
    """The monitored job of every unit of the host's entries: the run, and the prune, check
    and verify where scheduled."""
    defaults = defaults_of(site)
    out: dict[str, dict[str, Any]] = {}
    for entry in backups_on(site, host):
        check_entry(site, entry)
        engine, label = engine_of(entry), _target_label(entry)
        base = {"runbook": entry.settings.get("runbook", ""), "idle": True,
                "after": _after_units(site, entry), "stop_timeout": STOP_TIMEOUT}
        # The dashboards find the off-site runs by this label, never by an entry's name.
        offsite = ({"offsite_provider": site.backups.repositories[entry.target[1]].provider}
                   if entry.target[0] == "restic" else {})
        out[f"backup-{entry.name}"] = {
            **base, **offsite, "name": f"backup-{entry.name}",
            "description": f"Backup {entry.name} ({engine} to {label})",
            "command": _command(entry, "run", metrics,
                                seconds(defaults["lock_wait"], "backups.yml lock_wait")),
            "schedules": [{"on_calendar": entry.schedule, "timeout": str(entry.settings["timeout"]),
                           "stale_after": str(entry.settings["stale_after"])}]}
        for verb, name, stale_after in verb_jobs(entry):
            block = _block(entry, verb)
            wait = seconds(defaults[f"{verb}_lock_wait"], f"backups.yml {verb}_lock_wait")
            inside = wait + _held(entry, verb) + MARGIN_SEC
            out[name] = {
                **base, "name": name,
                "description": f"Backup {entry.name}: {verb} of {label}",
                "command": _command(entry, verb, metrics, wait),
                "schedules": [{"on_calendar": block["schedule"], "timeout": f"{inside}s",
                               "stale_after": stale_after}]}
            if verb == "verify" and is_preserve(entry):
                # preserve appends the register's line and no more; the kit ran this itself.
                out[name]["stop_post"] = VERIFY_EXPORTER
    return out


def kit_unit_names(site: Site, host: str) -> list[str]:
    """Every unit name the kit may have given an entry that is preserve's now: the run and
    each verb, declared or not, since the entry's blocks may have changed with the switch."""
    return sorted(f"backup-{entry.name}{suffix}" for entry in backups_on(site, host)
                  if is_preserve(entry) for suffix in ("", *(f"-{verb}" for verb in VERBS)))


def units(site: Site, host: str) -> list[str]:
    """The services of the host's entries, for the failed-unit alert. No check: it reads what
    the load has not refused yet, and a non-writer's absent units simply never fail."""
    return [*(f"backup-{entry.name}{suffix}.service" for entry in backups_on(site, host)
              for suffix in ("", *(f"-{verb}" for verb in VERBS if _block(entry, verb)))),
            *(f"{cold_job(entry)}.service" for entry in cold_restores_on(site, host))]


@dataclass(frozen=True)
class RepoFiles:
    """Where a repository's two secrets and its pinned host key lie on a host."""
    key: str
    password: str
    known_hosts: str


def repo_files(repo: str) -> RepoFiles:
    return RepoFiles(f"{SECRET_DIR}/{repo}.key", f"{SECRET_DIR}/{repo}.password",
                     KNOWN_HOSTS)


def cold_repo_files(repo: str) -> RepoFiles:
    return RepoFiles(f"{COLD_SECRET_DIR}/{repo}.key", f"{COLD_SECRET_DIR}/{repo}.password",
                     f"{COLD_SECRET_DIR}/known_hosts")


def repo_lock(repo: str) -> str:
    return f"{LOCK_DIR}/backup-repo-{repo}.lock"


def _ssh_target(site: Site, repo: Repository) -> tuple[str, str, int | None]:
    """(login, host, port) of a repository: its own account, else its provider's."""
    spec = site.info.providers[repo.provider]
    login = repo.account or spec.get("account")
    if not login:
        raise ModelError([f"repository {repo.name}: names no account, and provider "
                          f"{repo.provider} states none"])
    return login, spec["host"], spec.get("port")


def _ssh_options(files: RepoFiles) -> list[str]:
    return ["-i", files.key, "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes",
            "-o", f"UserKnownHostsFile={files.known_hosts}", "-o", "StrictHostKeyChecking=yes"]


def _restic_target(site: Site, repo: Repository, files: RepoFiles) -> dict[str, Any]:
    """How restic reaches the repository over sftp with the secrets at `files`; `remote`,
    `options` and `port` are what the sftp listing of a service's repository reuses."""
    login, ssh_host, port = _ssh_target(site, repo)
    remote = f"{login}@{ssh_host}"
    options = _ssh_options(files)
    return {
        "repository": f"sftp:{remote}:{repo.path}", "password_file": files.password,
        "sftp_command": " ".join(["ssh", *(["-p", str(port)] if port else []), *options, remote,
                                  "-s", "sftp"]),
        "remote": remote, "options": options, "port": port}


def _restic_settings(site: Site, entry: BackupEntry, flat: dict[str, Any]) -> None:
    repo = site.backups.repositories[entry.target[1]]
    target = _restic_target(site, repo, repo_files(repo.name))
    remote, options, port = target.pop("remote"), target.pop("options"), target.pop("port")
    flat.update(target, repo_lock=repo_lock(repo.name))
    if entry.source[0] == "service":
        flat["sftp_list"] = ["sftp", *options, *(["-P", str(port)] if port else []), "-b", "-",
                             remote]
        flat["sftp_path"] = repo.path


def _zfs_send_settings(site: Site, entry: BackupEntry, flat: dict[str, Any], metrics: str,
                       defaults: dict[str, Any]) -> None:
    prefix = site.backups.pool_classes[entry.target[1]].prefix
    flat.update(pool_prefix=prefix, pool_lock=f"{LOCK_DIR}/backup-pool-{entry.target[1]}.lock",
                status_exporter_command=STATUS_EXPORTER,
                scrub_file=f"{metrics}/fundament_backup_scrub_{entry.name}.prom",
                # It shares its lock group with a restic run, and outwaits one dataset of it.
                lock_wait_sec=seconds(defaults["dataset_timeout"], "dataset_timeout") + MARGIN_SEC,
                sync_timeout_sec=seconds(defaults["sync_timeout"], "sync_timeout"))
    for key in ("dataset_timeout_sec", "upload_limit_kib", "limit_start_hour", "limit_end_hour"):
        del flat[key]


def _source(site: Site, entry: BackupEntry) -> dict[str, Any]:
    kind, value = entry.source
    if kind == "zfs":
        return {"zfs": [zfs_dataset(site, root).name for root in value]}
    if kind == "tree":
        return {"tree": list(value)}
    restore = site.catalogue.service_types[site.services[value].type].restore
    return {"dump": {"command": restore["dump"], "directory": restore.get("directory", False),
                     "path": f"{DUMP_DIR}/{entry.name}.dump",
                     "guard": f"{RESTORE_DIR}/{entry.name}.initialized"}}


def _hours(defaults: dict[str, Any]) -> tuple[int, int]:
    found = _HOURS.fullmatch(str(defaults["upload_limit_hours"]))
    if not found or not int(found[1]) < int(found[2]) <= 24:
        raise ModelError([f"backups.yml upload_limit_hours: {defaults['upload_limit_hours']!r} "
                          "is not <start>-<end> hours of a day"])
    return int(found[1]), int(found[2])


def _name(value: str, what: str, where: str) -> str:
    if not _NAME.fullmatch(value):
        raise ModelError([f"{where}: {what} {value!r} is no name preserve takes "
                          "([a-z0-9][a-z0-9._-]{0,63})"])
    return value


def _word(path: str) -> str:
    """A source's name: a path or a dataset as a plain word, cut with a digest where too long."""
    word = re.sub(r"[^a-z0-9._-]+", "-", path.lower()).strip("-._") or "root"
    if len(word) <= 64:
        return word
    return f"{word[:55]}-{hashlib.sha256(path.encode()).hexdigest()[:8]}"


def _words(where: str, what: str, things: list[str]) -> dict[str, str]:
    """Word -> thing; two things of one word would be one source."""
    words: dict[str, str] = {}
    for thing in things:
        word = _word(thing)
        if word in words:
            raise ModelError([f"{where}: {what}s {words[word]} and {thing} are one source name "
                              f"({word}); back one up in another entry"])
        words[word] = thing
    return words


def _datasets_of(site: Site, entry: BackupEntry) -> list[str]:
    """What the kit's `zfs list -r` found under each root, as the model knows it: the root
    and every modelled dataset beneath, by their names on the host, each once. A dataset made
    outside the model is no source: preserve's run names it and fails until the next converge."""
    modelled = datasets_on(site, entry.host)
    found: dict[str, None] = {}
    for root in entry.source[1]:
        found[zfs_dataset(site, root).name] = None
        for ds in modelled:
            if ds.name.startswith(root + "/"):
                found[zfs_dataset(site, ds.name).name] = None
    return list(found)


def _preserve_sources(site: Site, entry: BackupEntry) -> list[dict[str, Any]]:
    kind, value = entry.source
    where = f"backup {entry.name}"
    if kind == "tree":
        return [{"name": word, "path": path}
                for word, path in _words(where, "tree", list(value)).items()]
    if kind == "zfs":
        group = entry.settings.get("lock_group")
        deadline = seconds(defaults_of(site)["dataset_timeout"], "backups.yml dataset_timeout")
        if group and f"{LOCK_DIR}/backup-{group}.lock" == repo_lock(entry.target[1]):
            raise ModelError([f"{where}: lock_group {group} is the lock file of repository "
                              f"{entry.target[1]}; one program holds a lock file once"])
        # Left out, mount_root is the kit's /mnt/restic-snap, so the path restic recorded, and
        # with it the parent of the first run, stays.
        return [{"name": word, "zfs": {
            "dataset": dataset, **({"group_lock": f"{LOCK_DIR}/backup-{group}.lock"} if group
                                   else {}), "deadline": deadline}}
                for word, dataset in _words(where, "dataset", _datasets_of(site, entry)).items()]
    restore = site.catalogue.service_types[site.services[value].type].restore
    dump: dict[str, Any] = {
        "command": shlex.split(restore["dump"]), "directory": restore.get("directory", False),
        "path": f"{DUMP_DIR}/{entry.name}.dump",
        "guard": f"{RESTORE_DIR}/{entry.name}.initialized"}
    for key, word in (("stop", "guard"), ("load", "load")):
        if restore.get(word):
            dump[key] = shlex.split(restore[word])
    dump["staging"] = f"{RESTORE_DIR}/{entry.name}.staging"
    if entry.verify:
        listing = _required(entry.verify, "list_command", f"{where} verify")
        dump["verify"] = shlex.split(listing)
        dump["scratch"] = f"{SCRATCH_DIR}/verify-{entry.name}"
    return [{"name": entry.name, "dump": dump}]


def _retention(entry: BackupEntry) -> dict[str, Any]:
    """`prune.keep` in preserve's keys. A rule it cannot say is refused, never left out: the
    prune would delete what the rule keeps."""
    where = f"backup {entry.name} prune keep"
    keep = _required(entry.prune or {}, "keep", f"backup {entry.name} prune")
    out: dict[str, Any] = {}
    for rule, value in keep.items():
        text = str(value)
        if rule == "within" and _WITHIN.fullmatch(text) and any(
                int(n) for n in re.findall(r"[0-9]+", text)):
            out["keep_within"] = text
        elif rule in _KEEP and (value == "unlimited" or type(value) is int and value > 0):
            out[f"keep_{rule}"] = value
        else:
            raise ModelError([f"{where}: preserve takes no {rule}: {value} (a count above 0 or "
                              f"unlimited for {', '.join(_KEEP)}; within as restic writes a "
                              "duration, such as 7d or 1y6m, above 0)"])
    if not out:
        raise ModelError([f"{where}: states no rule"])
    return out


def _repack(entry: BackupEntry) -> str:
    """`prune.max_repack`, restic's `--max-repack-size`: digits and an optional k, m, g or t."""
    value = str((entry.prune or {})["max_repack"])
    found = _REPACK.fullmatch(value)
    if not found or not int(found[1]):
        raise ModelError([f"backup {entry.name} prune max_repack: {value!r} is no size preserve "
                          "takes (digits above 0 and k, m, g or t, such as 50G)"])
    return value


def preserve_config(site: Site, entry: BackupEntry, metrics: str,
                    writer: bool) -> dict[str, Any]:
    """preserve's file of one entry, in its own keys (the role writes it as TOML): paths and
    policy, no secret."""
    check_entry(site, entry)
    where = f"backup {entry.name}"
    repo = site.backups.repositories[entry.target[1]]
    name = _name(repo.name, "repository", where)
    _name(entry.name, "entry", where)
    files = repo_files(repo.name)
    login, ssh_host, port = _ssh_target(site, repo)
    target: dict[str, Any] = {
        "name": name, "password_file": files.password, "lock_file": repo_lock(repo.name),
        "sftp": {"host": ssh_host, "port": port or 22, "user": login, "path": repo.path,
                 "known_hosts": files.known_hosts, "identity": files.key}}
    if limit := int(entry.settings.get("upload_limit", 0)):
        start, end = _hours(defaults_of(site))
        target.update(upload_limit_kib=limit, upload_limit_hours=f"{start}-{end}")
    if not writer:
        target["writer"] = False
    if entry.prune:
        target["retention"] = _retention(entry)
        if "max_repack" in entry.prune:
            target["prune"] = {"max_repack": _repack(entry)}
    if entry.check and entry.check.get("read_groups"):
        target["check"] = {"read_groups": int(entry.check["read_groups"])}
    sources = _preserve_sources(site, entry)
    # `ledger`: prune and check close the books of an interrupted run too, and without the key
    # would do that in preserve's own default file.
    out: dict[str, Any] = {
        "metric_prefix": METRIC_PREFIX, "ledger": ledger_file(metrics, entry.name),
        "marker_dir": f"{MARKER_DIR}/{entry.name}", "source": sources, "target": [target],
        "pair": [{"source": s["name"], "target": name} for s in sources]}
    if entry.source[0] == "zfs" and entry.verify:
        # Datasets tested per run, rotating by quarter, as the kit's `datasets`.
        out["verify_datasets"] = int(entry.verify.get("datasets", 1))
        if out["verify_datasets"] < 1:
            raise ModelError([f"{where} verify: datasets is at least 1"])
    return out


def preserve_configs(site: Site, host: str, metrics: str,
                     writer: bool) -> dict[str, dict[str, Any]]:
    return {e.name: preserve_config(site, e, metrics, writer)
            for e in backups_on(site, host) if is_preserve(e)}


def example_name(name: str) -> bool:
    """Whether a host name lies under a domain reserved for documentation, where no provider
    answers."""
    name = name.lower().rstrip(".")
    return any(name == d or name.endswith(f".{d}") for d in EXAMPLE_DOMAINS)


def offsite_findings(site: Site) -> list[str]:
    """Per host a run reaches and restic repository it writes: what reaching the repository
    over sftp needs and the load lets a site leave open, a pinned host key line and a
    provider host that is no placeholder. The account, the path and the provider's other
    fields are load problems."""
    out = []
    for host in sorted(site.hosts):
        if not (site.hosts[host].reached and converged(site, host)):
            continue
        written: dict[str, list[str]] = {}
        for entry in [*backups_on(site, host), *cold_restores_on(site, host)]:
            if entry.target[0] == "restic":
                written.setdefault(entry.target[1], []).append(entry.name)
        for name, entries in sorted(written.items()):
            repo = site.backups.repositories[name]
            where = f"host {host}: repository {name} (backup {', '.join(sorted(entries))})"
            address = str(site.info.providers[repo.provider]["host"])
            if example_name(address):
                out.append(f"{where}: provider {repo.provider} states host {address}, a "
                           "documentation or example name; state the provider's host in "
                           f"site.yml providers.{repo.provider}.host")
            if not repo.known_hosts:
                out.append(f"{where}: states no known_hosts line; the converge pins only the "
                           "lines repositories state, and ssh refuses a host without one; "
                           "record the provider's host key line in backups.yml "
                           f"repositories.{name}.known_hosts")
    return out


def settings(site: Site, host: str, metrics: str, writer: bool) -> dict[str, Any]:
    """The kit's settings file: each entry of the host the kit runs, flat, its repository
    resolved, every wait in seconds; paths and policy, no secret. `writer`: a repository has
    one writer, and a second instance of a service reads only."""
    defaults = defaults_of(site)
    start, end = _hours(defaults)
    out = {}
    for entry in backups_on(site, host):
        check_entry(site, entry)
        if is_preserve(entry):
            continue
        name, group = entry.name, entry.settings.get("lock_group")
        flat: dict[str, Any] = {
            "engine": engine_of(entry), "source": _source(site, entry),
            "target": _target_label(entry), "writer": writer,
            "group_lock": f"{LOCK_DIR}/backup-{group}.lock" if group else None,
            "lock_wait_sec": seconds(defaults["lock_wait"], "lock_wait"),
            "read_lock_wait_sec": seconds(defaults["read_lock_wait"], "read_lock_wait"),
            "dataset_timeout_sec": seconds(defaults["dataset_timeout"], "dataset_timeout"),
            "upload_limit_kib": int(entry.settings.get("upload_limit", 0)),
            "limit_start_hour": start, "limit_end_hour": end,
            "ledger_file": ledger_file(metrics, name),
            "check_file": check_file(metrics, name),
            "scratch_dir": SCRATCH_DIR,
        }
        for verb in VERBS:
            block = dict(_block(entry, verb) or {})
            if block:
                block["timeout_sec"] = seconds(block.pop("timeout"), f"backup {name} {verb}")
                block["lock_wait_sec"] = seconds(defaults[f"{verb}_lock_wait"], verb)
                block.setdefault("datasets", 1)
            flat[verb] = block or None
        if flat["verify"]:
            flat["verify"].update(log_file=VERIFY_LOG, scratch_dir=SCRATCH_DIR,
                                  exporter_command=VERIFY_EXPORTER)
        if flat["engine"] == "restic":
            _restic_settings(site, entry, flat)
        else:
            _zfs_send_settings(site, entry, flat, metrics, defaults)
        if entry.source[0] == "service":
            restore = site.catalogue.service_types[site.services[entry.source[1]].type].restore
            flat["reprovision"] = {"stop": restore.get("guard"), "load": restore.get("load"),
                                   "staging_dir": f"{RESTORE_DIR}/{name}.staging"}
        out[name] = flat
    return {"backups": out}


def keep_files(site: Site, host: str, job_names: list[str]) -> list[str]:
    """The base names of `backup-*` units, metric files and preserve files the role keeps on
    the host; anything else of those names goes with the stale sweep."""
    keep = {f"{unit}{suffix}" for unit in job_names for suffix in (".service", ".timer")}
    keep |= {f"fundament_job_{unit}.prom" for unit in job_names}
    for entry in backups_on(site, host):
        # a scrub's file is the rotation pools' (zfs_send), never preserve's
        kinds = ("", "check_") if is_preserve(entry) else ("", "check_", "scrub_")
        keep |= {f"fundament_backup_{kind}{entry.name}.prom" for kind in kinds}
        if is_preserve(entry):
            keep.add(f"{entry.name}.toml")
    return sorted(keep)


def _zfs_roots(site: Site, host: str) -> dict[str, Any]:
    """Sources (datasets marked `backup`), the ignored rest, and the watched roots: the
    topmost parents of the declared datasets, under which anything undeclared is
    unprotected."""
    declared = [d for d in datasets_on(site, host) if not d.received]
    names = {d.name: zfs_dataset(site, d.name).name for d in declared}
    parents = sorted({n.rpartition("/")[0] for n in names.values() if "/" in n})
    roots = [p for p in parents
             if not any(p != other and p.startswith(other + "/") for other in parents)]
    return {"sources": sorted(names[d.name] for d in declared if d.backup),
            "ignore": sorted(names[d.name] for d in declared if not d.backup), "roots": roots}


def sanoid(site: Site, host: str) -> dict[str, Any]:
    """What sanoid and the status collector read: the snapshot policies in use, the
    sections of the source roots and of the trees snapshotted whole, the received datasets
    beneath those left alone, the destinations of every rotation pool."""
    entries = [e for e in backups_on(site, host) if e.source[0] == "zfs"]
    sources: dict[str, str] = {}
    policies: dict[str, dict[str, int]] = {}
    offset = None

    def take(root: str, policy: SnapshotPolicy) -> None:
        nonlocal offset
        sources[zfs_dataset(site, root).name] = policy.name
        policies[policy.name] = {"hourly": policy.hourly, "daily": policy.daily,
                                 "monthly": policy.monthly, "yearly": policy.yearly}
        offset = offset if offset is not None else policy.offset

    for entry in entries:
        for root in entry.source[1]:
            if root in site.storage.datasets:
                try:
                    policy = snapshot_policy(site, root)
                except KeyError as unknown:
                    raise ModelError([f"backup {entry.name}: root {root}: no snapshot policy "
                                      f"{unknown}"]) from None
            else:
                pool = site.storage.pools[root]
                policy = site.storage.snapshots.get(pool.snapshots or "")
            if policy is None:
                raise ModelError([f"backup {entry.name}: root {root} has no snapshot policy; "
                                  "the backup reads the newest snapshot"])
            take(root, policy)
    # A tree snapshotted whole, backed up or not (the loader refused one without a policy):
    # its root, every dataset beneath with a policy of its own, and a received one without.
    # The load's table check binds before storage is checked: a root without a policy is
    # left out here and refused there.
    roots = [p.name for p in pools_on(site, host) if p.snapshot_root]
    for pool in roots:
        if policy := site.storage.snapshots.get(site.storage.pools[pool].snapshots or ""):
            take(pool, policy)
    excluded: list[str] = []
    # A source section is recursive, so it reaches a received dataset beneath it as a whole
    # tree does: the received one is left out, or takes the policy it states itself.
    backed = [r for e in entries for r in e.source[1]]
    for ds in datasets_on(site, host):
        if ds.snapshot_root:
            roots.append(ds.name)
        under = (any(ds.name.startswith(r + "/") for r in roots)
                 or (ds.received and any(ds.name.startswith(r + "/") for r in backed)))
        if (ds.snapshot_root or (under and ds.snapshots)) and (
                policy := snapshot_policy(site, ds.name)):
            take(ds.name, policy)
        elif under and (ds.received or ds.scratch):
            # nfs-scratch: rebuildable state is never snapshotted, even in a tree taken whole.
            excluded.append(zfs_dataset(site, ds.name).name)
    # A home a part receives with no row of its own is left alone as a received row is.
    excluded += [home_name(site, h) for h in homes_on_pools(site, host)
                 if h.received and h.dataset not in site.storage.datasets
                 and any(h.dataset.startswith(r + "/") for r in (*roots, *backed))]
    destinations: dict[str, dict[str, int]] = {}
    prefixes: list[str] = []
    for entry in entries:
        if entry.target[0] != "zpool_class":
            continue
        cls = site.backups.pool_classes[entry.target[1]]
        prefixes.append(cls.prefix)
        for number in cls.numbers:
            for root in entry.source[1]:
                last = zfs_dataset(site, root).name.rsplit("/", 1)[-1]
                destinations[f"{cls.prefix}{number}/{last}"] = {
                    k: int(cls.retention.get(k, 0)) for k in ("daily", "monthly", "yearly")}
    return {"sources": sources, "policies": policies, "excluded": sorted(excluded),
            "destinations": destinations,
            "pool_prefixes": sorted(set(prefixes)),
            # Off the top of the hour: a sanoid prune must not start with the runs reading.
            "schedule": f"*:{10 if offset is None else offset:02d}:00"}


def sanoid_counts(site: Site, dataset: str) -> dict[str, int] | None:
    """The snapshot counts sanoid keeps of the dataset on its host: those of the nearest of
    `sanoid`'s sections at or above it, each passing its settings down (`recursive`). None
    where the host renders no sanoid (`bind_backup`), no section covers the dataset, or the
    nearest takes no snapshots."""
    zfs = zfs_dataset(site, dataset)
    if not runs_sanoid(site, zfs.host):
        return None
    plan = sanoid(site, zfs.host)
    covering = [s for s in (*plan["sources"], *plan["excluded"], *plan["destinations"])
                if zfs.name == s or zfs.name.startswith(f"{s}/")]
    policy = plan["sources"].get(max(covering, key=len)) if covering else None
    return plan["policies"][policy] if policy else None


def status_inputs(site: Site, host: str) -> dict[str, Any]:
    return _zfs_roots(site, host)


def key_pools(site: Site, host: str) -> list[str]:
    """The file-keyed pools the host's zfs entries read: their keys must be in place."""
    roots = {r.split("/")[0] for e in backups_on(site, host) if e.source[0] == "zfs"
             for r in e.source[1]}
    return sorted(p.name for p in pools_on(site, host) if p.name in roots and p.key == "file")


def cold_job(entry: BackupEntry) -> str:
    """The unit stem of the entry's cold restore, on the host that runs it: not `backup-`, which
    is the backup role's namespace and its stale sweep's."""
    return f"cold-restore-{entry.name}"


def _cold_wait(site: Site, entry: BackupEntry) -> int:
    """How long a cold restore waits for a prune or a check the writer's host holds the
    repository with: restic's own lock, the only one a host that does not own it can see."""
    block = entry.cold_restore or {}
    return seconds(block.get("lock_wait", defaults_of(site)["prune_lock_wait"]),
                   f"backup {entry.name} cold_restore lock_wait")


def cold_settings(site: Site, host: str) -> dict[str, Any]:
    """The settings file of a host that proves repositories it does not own: each entry flat,
    the repository reached with the host's own copies of the secrets; paths and policy, no
    secret. The program reads the repository and never writes it."""
    out = {}
    for entry in cold_restores_on(site, host):
        check_entry(site, entry)
        where = f"backup {entry.name} cold_restore"
        block = entry.cold_restore or {}
        repo = site.backups.repositories[entry.target[1]]
        target = _restic_target(site, repo, cold_repo_files(repo.name))
        for key in ("remote", "options", "port"):
            del target[key]
        source = _source(site, entry)
        if "dump" in source:
            source = {"dump": {"path": source["dump"]["path"],
                               "directory": source["dump"]["directory"]}}
        out[entry.name] = {
            **target, "target": _target_label(entry), "source": source,
            "stale_after_sec": seconds(entry.settings["stale_after"], f"backup {entry.name}"),
            "sources": int(block.get("sources", 1)),
            "timeout_sec": seconds(block["timeout"], f"{where} timeout"),
            "lock_wait_sec": _cold_wait(site, entry),
            "scratch_dir": SCRATCH_DIR, "log_file": COLD_LOG,
            "list_command": (entry.verify or {}).get("list_command", "") if "dump" in source
            else ""}
    return {"cold_restores": out}


def cold_jobs(site: Site, host: str) -> dict[str, dict[str, Any]]:
    """The monitored job of every entry the host proves: it runs the verb, and a failed run or
    one that never happens is the job's own alert."""
    out: dict[str, dict[str, Any]] = {}
    for entry in cold_restores_on(site, host):
        block = entry.cold_restore or {}
        timeout = seconds(block["timeout"], f"backup {entry.name} cold_restore timeout")
        inside = (_cold_wait(site, entry) + timeout * (int(block.get("sources", 1)) + 1)
                  + MARGIN_SEC)
        name = cold_job(entry)
        out[name] = {
            "name": name, "runbook": entry.settings.get("runbook", ""), "idle": True,
            "after": ["network-online.target"], "stop_timeout": STOP_TIMEOUT,
            "description": f"Backup {entry.name}: cold restore of {_target_label(entry)}",
            "command": f"{PROGRAM} cold-restore {entry.name}",
            "schedules": [{"on_calendar": block["schedule"], "timeout": f"{inside}s",
                           "stale_after": str(block["stale_after"])}]}
    return out

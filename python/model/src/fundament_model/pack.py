"""What the pack of a part sends, and between which two hosts: the site's newest full
directory archive, the homes and the shares the part's file names (`homes`, `shares`), from
the site to the part and never back. `plan` reads it from the two loads together, the site's
and the part's: the one place that holds a host of each.

An end is a host as its own load reaches it: at the address the controller of that load
connects to, proved by the host key that load commits. Its name is carried for a person to
read and connects nothing: a twin carries its original's name, so the dataset that gives the
site's directory its archives and the one that gives the part's copy its own are found by
one guest name in two loads, and lie on two hosts.

The stream runs between one host of the site and one of the part, as datasets: a home is
`<homes parent>/<login>` on each side, a share its `dataset`, the archive the dataset mounted
at the directory server's backup directory. What the part names and no dataset holds is not
sent: `Plan.left` says so, a line each, and the pack leaves it to a hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

from .approvals import host_key_missing
from .bindings import _seconds
from .datasets import ZfsDataset, zfs_dataset
from .entities import Site
from .errors import ModelError
from .guests import connection
from .homes import holds_homes
from .people import converged, directory_services
from .profile_table import params_for, runs_row
from .query import providers

ARCHIVE = "archive"
HOME = "home"
SHARE = "share"
# The directory server's role option that names where its archives land, and what
# `fundament-ipa-backup full` leaves there: `ipa-full-<time>/` and `<that name>.versions`
# beside it, without which the restore refuses.
BACKUP_DIR = "fundament.identity.freeipa_server.freeipa_server_backup_dir"
BACKUP_COMMAND = "fundament-ipa-backup"
FULL = "full"
ARCHIVE_PREFIX = "ipa-full-"
ARCHIVE_SIBLING = ".versions"
# The role whose converge creates every dataset of its node that is not `received`; a home
# among them is `storage.homes`'s to create, on the same node.
CREATES_DATASETS = "fundament.virt.container_state_datasets"


@dataclass(frozen=True)
class End:
    """One end of the stream. `host` and `load` are for a person to read."""
    host: str
    load: str  # `site <name>` or `part <name>`
    address: str
    user: str
    key: str  # the public half of its host key, as its load commits it

    @property
    def what(self) -> str:
        return f"host {self.host} of {self.load}"


@dataclass(frozen=True)
class Dataset:
    """A home or a share: `key` (`home/<login>`, `share/<name>`) is its name in the pack's
    record and the word that lets the pack overwrite it."""
    key: str
    source: str  # as the site's host names it
    target: str  # as the part's host names it


@dataclass(frozen=True)
class Archive:
    """The directory archive: from the dataset behind the site's directory server's backup
    directory onto the one behind the part's restored copy's."""
    copy: str  # the part's restored copy, which the restore names
    source: str
    source_dir: str  # a directory inside the dataset, `` for its root
    target: str
    target_dir: str
    # How long the site goes without writing a newer full archive, as its job states it
    # (`stale_after`), and that in seconds; None where the site states no such job.
    renewed_within: str | None
    renewed_seconds: int | None


@dataclass(frozen=True)
class Plan:
    source: End
    target: End
    archive: Archive | None
    datasets: tuple[Dataset, ...]
    left: tuple[str, ...]  # what the part names and no pack sends

    @property
    def keys(self) -> tuple[str, ...]:
        """What a pack records as sent, by name."""
        return (*((ARCHIVE,) if self.archive is not None else ()),
                *(d.key for d in self.datasets))


def restored_copies(site: Site) -> list[str]:
    """The part's hosts that hold a restored copy of the site's directory."""
    return sorted({host for service in directory_services(site)
                   if site.services[service].params.get("restored_copy")
                   for host in providers(site, service)
                   if converged(site, host) and not site.hosts[host].parked})


def _shares(site: Site) -> list[str]:
    """The part's shares whose content travels as a share's: a share of a homes parent holds
    homes, which travel by the part's `homes`, each its own dataset."""
    return [name for name in site.part.shares
            if not holds_homes(site, site.storage.shares[name])]


def wanted(site: Site) -> dict[str, str]:
    """What a pack is to send a part, from the part's load alone: the record's name of each
    thing -> how a line calls it. The archive counts where the part has a restored copy, a
    share where it names a dataset: no pack sends another."""
    part = site.part
    out = {ARCHIVE: "the directory archive"} if restored_copies(site) else {}
    out |= {f"{HOME}/{login}": f"home {login}" for login in part.homes}
    out |= {f"{SHARE}/{name}": f"share {name}" for name in _shares(site)
            if site.storage.shares[name].dataset is not None}
    return out


def created_targets(site: Site) -> list[str]:
    """The check findings of a part whose own converge creates what a pack is to create: the
    dataset of a listed home or share, stated without `received` on a node that creates its
    datasets. Empty there before the first pack, it shares no snapshot with the site's."""
    part = site.part
    if part is None:
        return []
    parents = [d.name for d in site.storage.datasets.values() if d.homes is not None]
    targets = [(f"home {login}", f"{parents[0]}/{login}", "take the login off homes")
               for login in part.homes if len(parents) == 1]
    targets += [(f"share {name}", site.storage.shares[name].dataset,
                 "take the share off shares and state it under storage shares")
                for name in _shares(site)]
    out = []
    for what, name, own in targets:
        ds = site.storage.datasets.get(name)
        if ds is None or ds.received:
            continue
        host = zfs_dataset(site, name).host
        if runs_row(site, host, CREATES_DATASETS):
            out.append(f"part {part.name}: {what}: the converge of {host} creates its dataset "
                       f"{name}, and a pack refuses a dataset that shares no snapshot with "
                       "the site's, sending nothing at all; state it under storage datasets "
                       f"as received: true, or, where the part keeps its own, {own}")
    return out


def _homes_parent(load: Site, what: str, problems: list[str]) -> ZfsDataset | None:
    parents = sorted(d.name for d in load.storage.datasets.values() if d.homes is not None)
    if len(parents) != 1:
        problems.append(f"homes: {what} has {len(parents) or 'no'} homes parent"
                        f"{' (' + ', '.join(parents) + ')' if parents else ''}; a home is sent "
                        "from the one homes parent of the site to the one of the part")
        return None
    return zfs_dataset(load, parents[0])


def _archive_dataset(load: Site, host: str) -> tuple[ZfsDataset, str] | None:
    """The dataset mounted at the directory server's backup directory, and the directory
    inside it; None where the archives lie in the guest's own disk."""
    option = params_for(load, host).get(BACKUP_DIR)
    for ds in load.storage.datasets.values():
        for mount in ds.mounts:
            if option is not None and (mount.host, mount.path) == (host, option.value):
                return zfs_dataset(load, ds.name), mount.subdir or ""
    return None


def _renewed_within(home: Site, server: str) -> tuple[str | None, int | None]:
    found = [s.stale_after for job in home.jobs.values()
             if job.host == server and PurePosixPath(job.command).name == BACKUP_COMMAND
             for s in job.schedules if s.mode == FULL]
    if len(found) != 1:
        return None, None
    try:
        return found[0], _seconds(found[0], "stale_after")
    except ModelError:
        return None, None


def _archive(site: Site, home: Site, problems: list[str], left: list[str]
             ) -> tuple[Archive, ZfsDataset, ZfsDataset] | None:
    copies = restored_copies(site)
    if not copies:
        return None
    if len(copies) > 1:
        problems.append(f"the directory archive: part {site.part.name} has "
                        f"{len(copies)} restored copies ({', '.join(copies)}); a pack sends "
                        "the archive to one")
        return None
    copy = copies[0]
    service = next(s for s in directory_services(site) if copy in providers(site, s))
    servers = providers(home, service) if service in home.services else []
    if not servers:
        problems.append(f"the directory archive: {copy} holds a restored copy of service "
                        f"{service}, which site {home.info.name} does not provide")
        return None
    # Its original where the copy is a twin: one name in two loads.
    server = copy if copy in servers else servers[0]
    theirs, mine = _archive_dataset(home, server), _archive_dataset(site, copy)
    for found, load, host in ((theirs, f"site {home.info.name}", server),
                              (mine, f"part {site.part.name}", copy)):
        if found is None:
            left.append(f"the directory archive: no dataset of {load} is mounted at the "
                        f"backup directory of {host}, and a pack sends it from a dataset "
                        "onto a dataset")
    if theirs is None or mine is None:
        return None
    return (Archive(copy, theirs[0].name, theirs[1], mine[0].name, mine[1],
                    *_renewed_within(home, server)), theirs[0], mine[0])


def _end(load: Site, word: str, hosts: set[str], problems: list[str]) -> End | None:
    if len(hosts) != 1:
        problems.append(f"what the pack sends lies on {len(hosts)} hosts of {word} "
                        f"({', '.join(sorted(hosts))}); a pack runs between one host of the "
                        "site and one of the part")
        return None
    [host] = hosts
    try:
        conn = connection(load, host)
    except ModelError as exc:
        problems += exc.problems
        return None
    if conn.method != "ssh" or conn.via is not None:
        problems.append(f"host {host} of {word}: reached through {conn.via}, and the stream "
                        "of a pack runs between two hosts the controller reaches by ssh "
                        "itself")
        return None
    key = load.host_key_public.get(host)
    if key is None:
        problems.append(host_key_missing(load, host))
        return None
    return End(host, word, conn.address, conn.user, key)


def plan(site: Site, home: Site) -> Plan:
    """The pack of the part `site` from its site `home`. Raises ModelError naming every
    problem: nothing to send, datasets on several hosts of one side, an end the controller
    does not reach by ssh itself or whose host key has no public half."""
    part = site.part
    here, there = f"part {part.name}", f"site {home.info.name}"
    problems: list[str] = []
    left: list[str] = []
    datasets: list[Dataset] = []
    sources: set[str] = set()
    targets: set[str] = set()
    archive = _archive(site, home, problems, left)
    if archive is not None:
        sources.add(archive[1].host)
        targets.add(archive[2].host)
    if part.homes:
        theirs = _homes_parent(home, there, problems)
        mine = _homes_parent(site, here, problems)
        if theirs is not None and mine is not None:
            sources.add(theirs.host)
            targets.add(mine.host)
            datasets += [Dataset(f"{HOME}/{login}", f"{theirs.name}/{login}",
                                 f"{mine.name}/{login}") for login in part.homes]
    for name in _shares(site):
        theirs, mine = home.storage.shares[name].dataset, site.storage.shares[name].dataset
        if theirs is None or mine is None:
            left.append(f"share {name}: it names no dataset, and a pack sends datasets")
            continue
        source, target = zfs_dataset(home, theirs), zfs_dataset(site, mine)
        sources.add(source.host)
        targets.add(target.host)
        datasets.append(Dataset(f"{SHARE}/{name}", source.name, target.name))
    if not problems and archive is None and not datasets:
        problems += [f"{here} names nothing a pack sends: no home, no share with a dataset, "
                     "no restored copy of the directory on a dataset", *left]
    if problems:
        raise ModelError(problems)
    source, target = _end(home, there, sources, problems), _end(site, here, targets, problems)
    if source is not None and target is not None and source.address == target.address:
        problems.append(f"{source.what} and {target.what} share the address "
                        f"{source.address}; nothing could tell the two ends apart")
    if problems:
        raise ModelError(problems)
    return Plan(source, target, archive[0] if archive is not None else None,
                tuple(datasets), tuple(left))


def inputs(found: Plan) -> dict[str, Any]:
    """The plan as the pack's play reads it. Each end by address, with the words a message
    calls it by; nothing here is resolved by a name."""
    def end(e: End) -> dict[str, str]:
        return {"address": e.address, "user": e.user, "what": e.what}

    archive = found.archive
    return {
        "source": end(found.source), "target": end(found.target),
        "datasets": [{"key": d.key, "source": d.source, "target": d.target}
                     for d in found.datasets],
        "archive": {} if archive is None else {
            "source": archive.source, "source_dir": archive.source_dir,
            "target": archive.target, "target_dir": archive.target_dir,
            "prefix": ARCHIVE_PREFIX, "sibling": ARCHIVE_SIBLING}}

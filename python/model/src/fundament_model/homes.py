"""The homes: under every homes parent one dataset per home, `<parent>/<login>`, with a
refquota of its own. Whose: every enabled person row, and every service or shared account whose
`home` lies directly under the path a share of the parent is mounted at. Nothing here is stated
per home; a stated dataset row of that name adds its mounts and properties to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from ._check import LOGIN
from .datasets import size_bytes, zfs_dataset
from .entities import Dataset, MountRow, Share, Site
from .people import active_accounts, persons


@dataclass(frozen=True)
class Home:
    parent: str  # the homes parent, <pool key>/<path>
    login: str  # the dataset's last part, and the directory under the share's export
    owner: str  # the account it is given to
    refquota: str  # as the model states it
    received: bool  # arrives by `zfs send`: never created, sized, owned or written

    @property
    def dataset(self) -> str:
        return f"{self.parent}/{self.login}"


def homes_parents(site: Site) -> list[Dataset]:
    """The datasets whose homes this load makes: a received parent is a copy of another
    host's, and nothing below it is made."""
    return sorted((d for d in site.storage.datasets.values()
                   if d.homes is not None and not d.received), key=lambda d: d.name)


def _entries(site: Site, parent: Dataset) -> list[tuple[str, str, str]]:
    """(directory, owner, refquota) of every home of the parent, persons first; a directory
    two accounts claim comes twice, which `check_homes` refuses."""
    default = str(parent.homes["quota"])
    out = []
    for p in persons(site):
        profile = site.people.profiles.get(p.profile or site.people.default_profile or "")
        out.append((p.login, p.login, p.quotas.get("home")
                    or (profile.quotas.get("home") if profile else None) or default))
    paths = {PurePosixPath(s.mount_path) for s in site.storage.shares.values()
             if s.dataset == parent.name and s.mount_path}
    for acct in active_accounts(site).values():
        if acct.kind in ("service", "shared") and acct.home \
                and PurePosixPath(acct.home).parent in paths:
            out.append((PurePosixPath(acct.home).name, acct.name, default))
    return out


def homes(site: Site) -> list[Home]:
    """Every home of the load, by parent and directory. Received: where a stated row of its
    name says so, and in a part where the part's `homes` lists it, since the pack sends it."""
    def compute() -> list[Home]:
        sent = set(site.part.homes) if site.part is not None else set()
        out = {}
        for parent in homes_parents(site):
            for login, owner, quota in _entries(site, parent):
                stated = site.storage.datasets.get(f"{parent.name}/{login}")
                out.setdefault((parent.name, login), Home(
                    parent.name, login, owner, quota,
                    login in sent or bool(stated and stated.received)))
        return [out[key] for key in sorted(out)]

    if "homes" not in site.cache:
        site.cache["homes"] = compute()
    return site.cache["homes"]


def mountpoint(site: Site, home: Home) -> str:
    """Where the home is mounted on the pool's host: a stated row's, else below the parent's,
    as ZFS inherits it."""
    if home.dataset in site.storage.datasets:
        return zfs_dataset(site, home.dataset).mountpoint
    return f"{zfs_dataset(site, home.parent).mountpoint.rstrip('/')}/{home.login}"


def zfs_name(site: Site, home: Home) -> str:
    return f"{zfs_dataset(site, home.parent).name}/{home.login}"


def holds_homes(site: Site, share: Share) -> bool:
    """The share's dataset is a homes parent: what lies in it is its homes."""
    ds = site.storage.datasets.get(share.dataset or "")
    return ds is not None and ds.homes is not None


def homes_on_pools(site: Site, host: str) -> list[Home]:
    """The homes whose datasets lie on the host's pools."""
    return [h for h in homes(site) if zfs_dataset(site, h.parent).host == host]


def served_homes(site: Site, host: str) -> list[tuple[Share, Home]]:
    """Each home the host serves, with the share of its parent."""
    out = []
    for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
        service = site.services.get(share.service)
        if service is not None and service.provider_host == host:
            out += [(share, h) for h in homes(site) if h.parent == share.dataset]
    return out


def derived_mounts(site: Site) -> list[tuple[Home, MountRow]]:
    """A guest the parent is mounted into gets every home below that mount, by a row of its
    own: a bind of the parent carries no dataset below it. A row of a subdirectory of the
    parent holds no home; a path the home's stated row mounts is that row's."""
    out = []
    for home in homes(site):
        stated = site.storage.datasets.get(home.dataset)
        own = {(m.host, m.path) for m in stated.mounts} if stated else set()
        for row in site.storage.datasets[home.parent].mounts:
            path = f"{row.path.rstrip('/')}/{home.login}"
            if row.subdir is None and (row.host, path) not in own:
                out.append((home, MountRow(row.host, path, None, row.ro, None, row.shift)))
    return out


def home_logins(site: Site) -> set[str]:
    """The logins with a home dataset in the load, derived or stated below a homes parent."""
    parents = {d.name for d in homes_parents(site)}
    return {h.login for h in homes(site)} | {
        d.rpartition("/")[2] for d in site.storage.datasets if d.rpartition("/")[0] in parents}


def check_homes(site: Site) -> list[str]:
    """What the derivation cannot make: a directory two accounts claim or none can name, a
    quota that is no size, a stated home row with a quota of its own, and a derived mount on a
    path something else mounts."""
    problems: list[str] = []
    for parent in homes_parents(site):
        owners: dict[str, str] = {}
        for login, owner, quota in _entries(site, parent):
            where = f"home {parent.name}/{login}"
            if not LOGIN.fullmatch(login):
                problems.append(f"{where}: account {owner}'s home ends in no login's name")
            if owners.setdefault(login, owner) != owner:
                problems.append(f"{where}: claimed by {owners[login]} and by {owner}")
            if not size_bytes(quota):
                problems.append(f"{where}: quota {quota!r} of {owner} is no size such as 50G")
    for home in homes(site):
        stated = site.storage.datasets.get(home.dataset)
        if stated is not None and stated.quota is not None:
            problems.append(f"dataset {home.dataset}: a home's quota is {home.owner}'s "
                            "quotas.home or the parent's homes.quota; its row states none")
    rows = [(f"dataset {d.name}", r) for d in site.storage.datasets.values() for r in d.mounts]
    rows += [(f"share {s.name}", r) for s in site.storage.shares.values() for r in s.binds]
    rows += [(f"volume {v.name}", r) for v in site.storage.volumes.values() for r in v.mounts]
    taken = {(r.host, r.path): source for source, r in rows}
    for home, row in derived_mounts(site):
        if source := taken.get((row.host, row.path)):
            problems.append(f"{source}: {row.path} on {row.host} is the home of {home.owner}, "
                            f"mounted there from {home.dataset}")
        taken[row.host, row.path] = f"home {home.dataset}"
    return problems

"""What the role `pack` decides off the two ends' answers, here rather than in a shell so
that it reads as one rule each.

`zfs_send_plan`: how a dataset travels. Never a raw stream: `zfs send -w` keeps the sender's
encryption, and the receiver would need the sender's key to read what it got. A plain stream
is received into the receiver's own encrypted tree and encrypted under its own key; ssh
protects it on the way. What is left to decide is full or incremental, by the newest
snapshot both ends still hold.

`newest_archive`: which archive of a directory travels, with the sibling file that must go
with it.
"""

from ansible.errors import AnsibleFilterError


def _names(listing):
    """Snapshot names out of `zfs list -H -o name -t snapshot`: the part after `@`, since
    the two ends may name the dataset differently and only that part compares."""
    return [line.strip().rsplit("@", 1)[-1] for line in (listing or "").splitlines()
            if line.strip()]


def zfs_send_plan(dataset, source_listing, target_listing, snapshot, target_exists=True):
    """`full`, `incremental` or `diverged` for `dataset`, the base of an increment, the
    snapshots the target took after it, and the arguments of `zfs send`.

    The source's order decides: `zfs list -s creation` lists by creation, so the last
    common name is the newest, whatever the names sort like. A target that exists and
    shares no snapshot is `diverged`: OpenZFS refuses a full receive over an existing
    encrypted filesystem, and only destroying the target's copy would go on, which is a
    person's call and never a plan."""
    target = _names(target_listing) if target_exists else []
    held = set(target)
    common = [name for name in _names(source_listing) if name in held]
    base = common[-1] if common else None
    mode = "incremental" if base else "diverged" if target_exists else "full"
    return {
        "mode": mode,
        "base": base or "",
        # What a receive would have to destroy: the snapshots taken on the target since.
        "ahead": target[target.index(base) + 1:] if base else [],
        # No -w and no -p, on no branch: the sender's key and properties stay with it.
        "send": (["-i", f"{dataset}@{base}"] if base else []) + [f"{dataset}@{snapshot}"],
    }


def newest_archive(listing, directory, prefix, sibling, now=None):
    """The newest directory `<prefix>*` of a `find -printf '%y\\t%T@\\t%f\\n'` listing, by
    modification time and then by name, with its sibling file `<name><sibling>`, its time
    and its age in days at `now` (the listing host's clock). An archive without its sibling
    is refused: the restore that follows would refuse it only after it had travelled."""
    dirs, files = {}, set()
    for line in (listing or "").splitlines():
        kind, _, rest = line.partition("\t")
        stamp, _, name = rest.partition("\t")
        try:
            mtime = float(stamp)
        except ValueError:
            continue
        if kind == "d" and name.startswith(prefix):
            dirs[name] = mtime
        elif kind == "f":
            files.add(name)
    if not dirs:
        raise AnsibleFilterError(
            f"no {prefix}* archive in {directory}: none was written yet, or each has aged out")
    name = max(dirs, key=lambda n: (dirs[n], n))
    if name + sibling not in files:
        raise AnsibleFilterError(
            f"{name} has no {name}{sibling} beside it in {directory}; the two travel "
            "together or not at all")
    age = None if now is None else round(max(0.0, (float(now) - dirs[name]) / 86400.0), 1)
    return {"name": name, "sibling": name + sibling, "mtime": int(dirs[name]),
            "age_days": age}


class FilterModule:
    def filters(self):
        return {"zfs_send_plan": zfs_send_plan, "newest_archive": newest_archive}

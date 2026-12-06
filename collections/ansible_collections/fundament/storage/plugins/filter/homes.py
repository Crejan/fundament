"""What the homes role does with each home, from the model's rows and what the host says."""

from __future__ import annotations


def home_datasets(wanted, listing):
    """`homes_datasets` against the lines of `zfs list -H -p -t filesystem -o
    name,refquota,mountpoint,mounted`: `create` (dataset -> properties), `properties` (an
    existing home's from its stated row), `grow` (dataset -> bytes), `said` (a live refquota
    that stays) and `astray` (a home not mounted where the model has it). A refquota only
    grows: a live one above the model's stays, and so does none, since any would lower it. A
    received home is in none of them."""
    live = {f[0]: f for f in (line.split("\t") for line in listing)}
    plan = {"create": {}, "properties": {}, "grow": {}, "said": [], "astray": []}
    for name, want in sorted(wanted.items()):
        if want["received"]:
            continue
        bytes_, own = int(want["refquota"]), dict(want["properties"])
        if name not in live:
            plan["create"][name] = {**own, "refquota": str(bytes_)}
            continue
        _, refquota, mountpoint, mounted = live[name]
        if own:
            # Setting the mountpoint it already has unmounts and mounts a dataset in use.
            if own.get("mountpoint") == mountpoint:
                del own["mountpoint"]
            plan["properties"][name] = own
        elif mountpoint != want["mountpoint"]:
            plan["astray"].append(
                f"{name} lies at {mountpoint}, not {want['mountpoint']}; a dataset row of "
                "storage.yml states its properties.mountpoint, or `zfs set` moves it by hand")
        if mounted != "yes":
            plan["astray"].append(f"{name} is not mounted; `zfs mount {name}`")
        held = int(refquota) if refquota.isdigit() else 0
        if held == 0:
            plan["said"].append(
                f"{name} has no refquota, and none is set where none is, since it would lower "
                f"it; `zfs set refquota={want['stated']} {name}` by hand")
        elif held < bytes_:
            plan["grow"][name] = bytes_
        elif held > bytes_:
            plan["said"].append(
                f"{name} keeps its refquota of {held} bytes; the model states {want['stated']}, "
                "and a refquota only grows")
    return plan


def home_paths(exports):
    """Each export and each home directory below it."""
    return [path for export, rows in sorted(exports.items())
            for path in (export, *(f"{export.rstrip('/')}/{name}" for name in sorted(rows)))]


def home_owners(exports, stats, accounts):
    """`homes_exports` against the stat results of `home_paths` and the passwd entries by
    login: `give` (path and the owner and group a home root still owns takes) and `said`. A
    directory on the export's own filesystem is the parent's, standing where a home's mount is
    missing: nothing is written there. An owner other than root is never changed."""
    seen = {r["item"]: r["stat"] for r in stats}
    give, said = [], []
    for export, rows in sorted(exports.items()):
        for name, owner in sorted(rows.items()):
            path = f"{export.rstrip('/')}/{name}"
            root, here = seen[export], seen[path]
            if not here.get("isdir") or here["dev"] == root.get("dev"):
                said.append(f"{path}: no filesystem of its own on this host, the home's mount "
                            "is missing; nothing is written there")
                continue
            account = accounts.get(owner)
            if account is None:
                if here["uid"] == 0:
                    said.append(f"{path}: no account {owner} on this host yet; its home is "
                                "given to it by the first run after it resolves")
                continue
            if here["uid"] == int(account[1]):
                continue
            if here["uid"] != 0:
                said.append(f"{path}: owned by uid {here['uid']}, not by {owner}; an owner "
                            "other than root is never changed")
                continue
            give.append({"path": path, "row": {"owner": owner, "group": account[2]}})
    return {"give": give, "said": said}


class FilterModule:
    def filters(self):
        return {"home_datasets": home_datasets, "home_paths": home_paths,
                "home_owners": home_owners}

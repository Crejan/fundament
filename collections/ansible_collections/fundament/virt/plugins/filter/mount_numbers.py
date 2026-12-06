"""A container's mount numbers (`mpN`) from its live config, not from the model.

The model knows a mount by its guest and its path; the number is the hypervisor's. A path the
guest holds today keeps its number, a new path takes the lowest number nobody holds, and a row
that pins `slot` takes that one (the role refuses it where another path holds it). A number the
live config holds for a path the model no longer has is a stray: never reused, never removed.

Proxmox mounts a container's `mpN` in number order, so a mount below another's path has the higher
number or the other hides it (`ordered`): a new path takes the lowest free number between those of
the mounts above and below it, and a held or pinned one on the wrong side is refused.
"""

import re

from ansible.errors import AnsibleFilterError

_MP = re.compile(r"mp(?P<n>[0-9]+)")
_PCT_LINE = re.compile(r"mp(?P<n>[0-9]+): (?P<value>.*)")
NUMBERS = 256  # mp0 .. mp255, the hypervisor's range
_WHY = {"pinned": "pinned by the site", "kept": "kept, the guest holds it there today",
        "new": "new, the lowest free number"}


def pct_mount_points(config):
    """`pct config` text -> {number: path}, from each `mpN: <source>,mp=<path>,...` line of the
    current config (snapshot sections are not printed without `--snapshot`)."""
    out = {}
    for line in (config or "").splitlines():
        found = _PCT_LINE.fullmatch(line.strip())
        if found is None:
            continue
        for part in found["value"].split(",")[1:]:
            if part.startswith("mp="):
                out[int(found["n"])] = part[len("mp="):]
                break
    return out


def incus_mount_points(devices):
    """`incus config device show` as data -> {number: path}, from each disk device `mpN`."""
    out = {}
    for name, device in (devices or {}).items():
        found = _MP.fullmatch(str(name))
        if found and isinstance(device, dict) and device.get("type") == "disk" and "path" in device:
            out[int(found["n"])] = device["path"]
    return out


def _below(path, other):
    return path.startswith(other.rstrip("/") + "/")


def _number(row, held, taken, ordered):
    """The lowest free number for a new row; `ordered`, between the mounts above and below."""
    dest = row["dest"]
    low, high = -1, NUMBERS
    if ordered:
        low = max((n for p, n in held.items() if _below(dest, p)), default=-1)
        high = min((n for p, n in held.items() if _below(p, dest)), default=NUMBERS)
    free = next((n for n in range(low + 1, high) if n not in taken), None)
    if free is None:
        if high < NUMBERS:
            child = min((p for p, n in held.items() if n == high and _below(p, dest)))
            raise AnsibleFilterError(
                f"no free mount number below mp{high} {child} for {dest}, which would hide it; "
                f"`pct set <vmid> -delete mp{high}` by hand, and the next run numbers both")
        raise AnsibleFilterError(f"no free mount number for {dest}")
    return free


def mount_numbers(mounts, live, ordered=False):
    """The model's mount rows, in their order, each with `slot` (its number) and `why`:
    `pinned` (the row's own `slot`), `kept` (the live config holds the path there) or `new`
    (the lowest number neither pinned, live nor given before; `ordered`, above the mounts over
    its path and below the ones under it). A pinned row whose path the live config holds under
    another number carries that number as `moved_from`."""
    live = {int(n): p for n, p in (live or {}).items()}
    where = {}
    for n in sorted(live):
        where.setdefault(live[n], n)
    pinned = {int(r["slot"]) for r in mounts if r.get("slot") is not None}
    taken = set(live) | pinned
    out = [dict(row) for row in mounts]
    held = dict(where)
    for row in out:
        if row.get("slot") is not None:
            row["slot"], row["why"] = int(row["slot"]), "pinned"
            before = where.get(row["dest"])
            row["moved_from"] = before if before is not None and before != row["slot"] else None
        elif row["dest"] in where:
            row["slot"], row["why"], row["moved_from"] = where[row["dest"]], "kept", None
        else:
            continue
        held[row["dest"]] = row["slot"]
    # A path above takes its number before the paths under it.
    for row in sorted((r for r in out if "why" not in r), key=lambda r: r["dest"].count("/")):
        row["slot"] = _number(row, held, taken, ordered)
        row["why"], row["moved_from"] = "new", None
        taken.add(row["slot"])
        held[row["dest"]] = row["slot"]
    for row in out:
        row["said"] = f"mp{row['slot']} {row['dest']}: {_WHY[row['why']]}"
        if not ordered:
            continue
        for path, n in sorted(held.items()):
            if _below(row["dest"], path) and n > row["slot"]:
                raise AnsibleFilterError(
                    f"mp{row['slot']} {row['dest']} is numbered below mp{n} {path}, which would "
                    f"hide it at the guest's next start; `pct set <vmid> -delete "
                    f"mp{row['slot']}` by hand, and the next run numbers it above")
        if row["why"] == "new" and any(_below(p, row["dest"]) for p in where):
            row["said"] += "; the mounts under it are hidden until the guest's next start"
    return out


def mount_strays(mounts, live):
    """The live numbers whose path no model row has, as `[{slot, path, said}]` in number
    order."""
    wanted = {r["dest"] for r in mounts}
    return [{"slot": int(n), "path": p,
             "said": f"mp{n} {p}: not in the model, left as it is; removing it is by hand"}
            for n, p in sorted((live or {}).items(), key=lambda x: int(x[0])) if p not in wanted]


class FilterModule:
    def filters(self):
        return {"pct_mount_points": pct_mount_points, "incus_mount_points": incus_mount_points,
                "mount_numbers": mount_numbers, "mount_strays": mount_strays}

"""fix-16: a container's mount numbers (`mpN`) from its live config, not from the model.

The model knows a mount by its guest and its path; the number is the hypervisor's. A path the
guest holds today keeps its number, a new path takes the lowest number nobody holds, and a row
that pins `slot` takes that one (the role refuses it where another path holds it). A number the
live config holds for a path the model no longer has is a stray: never reused, never removed.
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


def mount_numbers(mounts, live):
    """The model's mount rows, in their order, each with `slot` (its number) and `why`:
    `pinned` (the row's own `slot`), `kept` (the live config holds the path there) or `new`
    (the lowest number neither pinned, live nor given before). A pinned row whose path the live
    config holds under another number carries that number as `moved_from`."""
    live = {int(n): p for n, p in (live or {}).items()}
    where = {}
    for n in sorted(live):
        where.setdefault(live[n], n)
    pinned = {int(r["slot"]) for r in mounts if r.get("slot") is not None}
    taken = set(live) | pinned
    out = []
    for row in mounts:
        row = dict(row)
        if row.get("slot") is not None:
            row["slot"], row["why"] = int(row["slot"]), "pinned"
            held = where.get(row["dest"])
            row["moved_from"] = held if held is not None and held != row["slot"] else None
        elif row["dest"] in where:
            row["slot"], row["why"], row["moved_from"] = where[row["dest"]], "kept", None
        else:
            free = next((n for n in range(NUMBERS) if n not in taken), None)
            if free is None:
                raise AnsibleFilterError(f"no free mount number for {row['dest']}")
            row["slot"], row["why"], row["moved_from"] = free, "new", None
        taken.add(row["slot"])
        row["said"] = f"mp{row['slot']} {row['dest']}: {_WHY[row['why']]}"
        out.append(row)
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

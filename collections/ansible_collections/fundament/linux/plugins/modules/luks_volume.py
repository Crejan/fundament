from __future__ import annotations

DOCUMENTATION = r"""
module: luks_volume
author: fundament
short_description: Find an encrypted data volume by its LUKS2 label and open it; set it up once
description:
  - The volume is the block device that carries a LUKS2 header with the label C(name). Two
    such devices (an original and its clone on one host) are refused.
  - While no device carries the label, the volume is set up on the one blank whole disk of
    C(size), or on C(device) where it is given. Blank is no file system, partition table or
    other signature, no partition or holder and not read-only; so the root disk is never
    taken. Setting up is C(cryptsetup luksFormat) with the label, the open and one
    C(mkfs.ext4).
  - A device that carries any signature is never formatted. A given C(device) that is a LUKS
    container without a label is opened as it is.
  - Nothing is formatted on a host where C(name) is already open or stands in the crypttab.
  - Check mode reads the disks and changes nothing.
options:
  name:
    description: The volume's name, the LUKS2 label and the name under C(/dev/mapper).
    type: str
    required: true
  size:
    description: The volume's size in GiB; a disk matches when it differs by less than one.
    type: int
    required: true
  device:
    description: The disk to set up, instead of the search. The label wins once a device has it.
    type: str
    default: ""
  key_file:
    description: The file on the host that holds the passphrase.
    type: path
    required: true
"""

EXAMPLES = r"""
- name: Open the data volume
  fundament.linux.luks_volume:
    name: data
    size: 100
    key_file: /root/.data-luks.key
"""

RETURN = r"""
device:
  description: The block device that holds the volume.
  type: str
  returned: success
uuid:
  description: The LUKS UUID; empty in check mode for a volume the real run would set up.
  type: str
  returned: success
formatted:
  description: Whether the run set the volume up (in check mode, would).
  type: bool
  returned: success
"""

# Ansible's module layout: the documentation strings come first.
import json  # noqa: E402
import os  # noqa: E402

from ansible.module_utils.basic import AnsibleModule  # noqa: E402

GIB = 1 << 30
LABEL_MAX = 47  # a LUKS2 header's label field, less its NUL
LUKS = "crypto_LUKS"
CRYPTTAB = "/etc/crypttab"


class Refused(Exception):
    pass


def devices(run):
    """Every block device with what a low-level probe finds on it; run(argv) -> (rc, out, err)."""
    rc, out, err = run(["lsblk", "--json", "--bytes", "--paths",
                        "--output", "NAME,TYPE,SIZE,RO"])
    if rc != 0:
        raise Refused(f"lsblk failed: {err.strip()}")
    found = {}
    queue = list(json.loads(out)["blockdevices"])
    while queue:
        row = queue.pop(0)
        children = row.get("children") or []
        queue += children
        if row["name"] in found:
            continue
        dev = {"path": row["name"], "kind": row["type"], "size": int(row["size"] or 0),
               "ro": row["ro"] in (True, "1"), "children": bool(children),
               "type": "", "label": "", "uuid": "", "pttype": ""}
        found[dev["path"]] = dev
        if not dev["size"]:
            continue
        # --probe reads the device itself: the udev database may lack a LUKS2 label.
        rc, out, err = run(["blkid", "--probe", "--output", "export", dev["path"]])
        if rc not in (0, 2):  # 2: nothing found; 8: more than one signature
            raise Refused(f"blkid cannot tell what is on {dev['path']} (rc {rc}): {err.strip()}")
        tags = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        dev.update({k.lower(): tags[k] for k in ("TYPE", "LABEL", "UUID", "PTTYPE") if k in tags})
    return list(found.values())


def blank(dev):
    return bool(dev["size"]) and not (dev["type"] or dev["pttype"] or dev["children"]
                                      or dev["ro"])


def describe(dev):
    if dev["type"] == LUKS:
        what = f"LUKS, label {dev['label']}" if dev["label"] else "LUKS, no label"
    elif dev["type"]:
        what = dev["type"]
    elif dev["pttype"]:
        what = f"{dev['pttype']} partition table"
    elif dev["ro"]:
        what = "read-only"
    else:
        what = "in use" if dev["children"] else "blank"
    return f"{dev['path']} {dev['size'] / GIB:.1f} GiB ({what})"


def choose(found, name, size, stated, set_up, real=os.path.realpath):
    """(the volume's device, whether to set it up), or Refused naming what the host shows.
    set_up: the host already knows a volume of this name (an open mapping or a crypttab line)."""
    saw = "; saw: " + (", ".join(describe(d) for d in found
                                 if d["kind"] == "disk" or d["type"] == LUKS) or "no disk")
    labelled = [d for d in found if d["type"] == LUKS and d["label"] == name]
    if len(labelled) > 1:
        raise Refused(f"volume {name}: more than one device carries the LUKS label "
                      f"({', '.join(describe(d) for d in labelled)}), an original and its clone? "
                      "Detach all but the one to use")
    if labelled:
        return labelled[0], False
    relabel = (f"a volume set up without a label is labelled once by hand: "
               f"cryptsetup config <device> --label {name}")
    if stated:
        dev = next((d for d in found if real(d["path"]) == real(stated)), None)
        if dev is None:
            raise Refused(f"volume {name}: no device carries the label and the stated device "
                          f"{stated} is no block device of this host{saw}")
        if dev["type"] == LUKS and not dev["label"]:
            return dev, False
        if not blank(dev):
            raise Refused(f"volume {name}: the stated device is not blank and not this volume, "
                          f"refusing to format {describe(dev)}")
        hits = [dev]
    else:
        hits = [d for d in found
                if d["kind"] == "disk" and blank(d) and abs(d["size"] - size * GIB) < GIB]
        if len(hits) != 1:
            raise Refused(f"volume {name}: no device carries the LUKS label, and {len(hits)} "
                          f"blank disks of {size} GiB could take it, where it needs exactly one"
                          f"{saw}. Attach the volume or state its device in storage.yml; {relabel}")
    if set_up:
        raise Refused(f"volume {name}: this host has it already (open, or in {CRYPTTAB}) but no "
                      f"device carries the label, so {hits[0]['path']} is not formatted{saw}. "
                      f"For a volume that is there, {relabel}; for one that is gone for good, "
                      "close it and remove its crypttab line")
    return hits[0], True


def listed(text, name):
    """Whether a crypttab has a line for the name."""
    return any(line.split()[:1] == [name] for line in text.splitlines())


def backing(status):
    """The device of `cryptsetup status`, or ""."""
    for line in status.splitlines():
        key, _, value = line.strip().partition(":")
        if key == "device":
            return value.strip()
    return ""


def converge(run, name, size, stated, key_file, check, mapped, crypttab):
    """The result of the module; mapped: /dev/mapper/<name> exists."""
    if len(name.encode()) > LABEL_MAX:
        raise Refused(f"volume {name}: a LUKS2 label holds {LABEL_MAX} bytes")
    found = devices(run)
    dev, fresh = choose(found, name, size, stated, mapped or listed(crypttab, name))
    mapper = f"/dev/mapper/{name}"

    def must(argv):
        rc, out, err = run(argv)
        if rc != 0:
            raise Refused(f"volume {name}: {' '.join(argv[:2])} failed on {dev['path']}: "
                          f"{err.strip()}")
        return out

    if mapped:
        under = backing(must(["cryptsetup", "status", name]))
        if os.path.realpath(under) != os.path.realpath(dev["path"]):
            raise Refused(f"volume {name}: {mapper} is open on {under or 'an unknown device'}, "
                          f"the volume is on {dev['path']}")
    uuid = dev["uuid"]
    if not check:
        if fresh:
            must(["cryptsetup", "luksFormat", "--type", "luks2", "--label", name,
                  "--batch-mode", "--key-file", key_file, dev["path"]])
        if not mapped:
            must(["cryptsetup", "luksOpen", "--key-file", key_file, dev["path"], name])
        if fresh:
            must(["mkfs.ext4", "-q", "-L", name, mapper])
            uuid = must(["cryptsetup", "luksUUID", dev["path"]]).strip()
    return {"changed": fresh or not mapped, "device": dev["path"], "uuid": uuid,
            "formatted": fresh}


def main():
    module = AnsibleModule(argument_spec={
        "name": {"type": "str", "required": True},
        "size": {"type": "int", "required": True},
        "device": {"type": "str", "default": ""},
        "key_file": {"type": "path", "required": True, "no_log": False},
    }, supports_check_mode=True)
    p = module.params

    def run(argv):
        program = module.get_bin_path(argv[0], required=True)
        return module.run_command([program, *argv[1:]], environ_update={"LC_ALL": "C"})

    try:
        with open(CRYPTTAB, encoding="utf-8") as handle:
            crypttab = handle.read()
    except FileNotFoundError:
        crypttab = ""
    try:
        result = converge(run, p["name"], p["size"], p["device"], p["key_file"],
                          module.check_mode, os.path.exists(f"/dev/mapper/{p['name']}"),
                          crypttab)
    except Refused as exc:
        module.fail_json(msg=f"luks_volume: {exc}")
    if p["device"] and os.path.realpath(p["device"]) != os.path.realpath(result["device"]):
        module.warn(f"volume {p['name']}: {result['device']} carries the label and is used, "
                    f"not the stated device {p['device']}")
    if module.check_mode and result["formatted"]:
        result["msg"] = (f"{result['device']} is blank: the real run formats it as LUKS2 with "
                         f"the label {p['name']}, opens it and makes the file system")
    module.exit_json(**result)


if __name__ == "__main__":
    main()

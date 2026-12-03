"""An encrypted data volume is found by its LUKS2 label and set up once, on a blank disk
(`fundament.linux.luks_volume`).

The host is a stand-in for lsblk, blkid and cryptsetup as the module calls them: lsblk's JSON
tree and blkid's export lines with exit 2 for a device without a signature."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "collections/ansible_collections/fundament/linux/plugins/modules/luks_volume.py"
GIB = 1 << 30


@pytest.fixture(scope="module")
def luks():
    spec = importlib.util.spec_from_file_location("luks_volume_under_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def root():
    return {"size": 40 * GIB, "tags": {"PTTYPE": "gpt"}, "parts": ["/dev/sda1"]}


def blank(gib=100):
    return {"size": gib * GIB, "tags": {}}


def sealed(label="", gib=100):
    tags = {"TYPE": "crypto_LUKS", "UUID": "u-1", **({"LABEL": label} if label else {})}
    return {"size": gib * GIB, "tags": tags}


class Host:
    def __init__(self, **disks):
        self.disks = {f"/dev/{name}": disk for name, disk in disks.items()}
        self.open: dict[str, str] = {}
        self.changes: list[list[str]] = []

    def __call__(self, argv):
        tool, last = argv[0], argv[-1]
        if tool == "lsblk":
            return 0, json.dumps({"blockdevices": [
                {"name": path, "type": "disk", "size": d["size"], "ro": False,
                 **({"children": [{"name": p, "type": "part", "size": GIB, "ro": False}
                                  for p in d["parts"]]} if d.get("parts") else {})}
                for path, d in self.disks.items()]}), ""
        if tool == "blkid":
            tags = self.disks.get(last, {}).get("tags", {})
            return (0, "".join(f"{k}={v}\n" for k, v in tags.items()), "") if tags else (2, "", "")
        if argv[:2] == ["cryptsetup", "status"]:
            return 0, f"/dev/mapper/{last} is active.\n  type:    LUKS2\n  device:  " \
                      f"{self.open[last]}\n", ""
        if argv[:2] == ["cryptsetup", "luksUUID"]:
            return 0, self.disks[last]["tags"]["UUID"] + "\n", ""
        self.changes.append(argv)
        if argv[:2] == ["cryptsetup", "luksFormat"]:
            self.disks[last] = sealed(argv[argv.index("--label") + 1],
                                      self.disks[last]["size"] // GIB)
        elif argv[:2] == ["cryptsetup", "luksOpen"]:
            self.open[last] = argv[-2]
        return 0, "", ""

    def formatted(self):
        return [c[-1] for c in self.changes if c[1] == "luksFormat"]


def converge(luks, host, stated="", check=False, crypttab=""):
    return luks.converge(host, "chat-data", 100, stated, "/root/key", check,
                         "chat-data" in host.open, crypttab)


def test_a_volume_is_set_up_once_and_then_found_by_its_label_wherever_it_sits(luks):
    host = Host(sda=root(), sdb=blank(), sdc=blank(200))
    dry = converge(luks, host, check=True)
    assert (dry["changed"], dry["formatted"], host.changes) == (True, True, [])
    assert converge(luks, host)["device"] == "/dev/sdb"
    assert [c[:2] for c in host.changes] == [
        ["cryptsetup", "luksFormat"], ["cryptsetup", "luksOpen"], ["mkfs.ext4", "-q"]]
    assert converge(luks, host)["changed"] is False
    # A clone elsewhere: other disk names, the stated device of the original gone.
    clone = Host(sda=root(), sdq=sealed("chat-data"), sdr=blank())
    found = converge(luks, clone, stated="/dev/disk/by-id/the-original")
    assert (found["device"], found["uuid"], clone.formatted()) == ("/dev/sdq", "u-1", [])


@pytest.mark.parametrize(("disks", "stated", "says"), [
    # An original and its clone on one machine.
    ({"sdb": sealed("chat-data"), "sdc": sealed("chat-data")}, "", "more than one device"),
    # No blank disk of the size: other signatures, a partition table, another size.
    ({"sdb": sealed(), "sdc": {"size": 100 * GIB, "tags": {"TYPE": "ext4"}}, "sdd": blank(120)},
     "", r"0 blank disks.*saw: /dev/sda .*gpt.*/dev/sdb .*no label.*/dev/sdc .*ext4.*/dev/sdd "
         r".*blank.*cryptsetup config"),
    ({"sdb": blank(), "sdc": blank()}, "", "2 blank disks"),
    ({"sdb": sealed("other")}, "/dev/sdb", "refusing to format"),
    ({"sdb": blank()}, "/dev/sda", "refusing to format"),
])
def test_a_host_where_the_volume_is_not_certain_stops_and_formats_nothing(luks, disks, stated,
                                                                           says):
    host = Host(sda=root(), **disks)
    with pytest.raises(luks.Refused, match=says):
        converge(luks, host, stated=stated)
    assert host.changes == []


def test_a_stated_device_replaces_the_search_and_an_unlabelled_volume_on_it_opens(luks):
    host = Host(sda=root(), sdb=blank(), sdc=blank(7))
    converge(luks, host, stated="/dev/sdc")
    assert host.formatted() == ["/dev/sdc"]
    old = Host(sda=root(), sdb=sealed())
    converge(luks, old, stated="/dev/sdb")
    assert [c[:2] for c in old.changes] == [["cryptsetup", "luksOpen"]]


@pytest.mark.parametrize(("opened", "crypttab"), [
    ({"chat-data": "/dev/sdb"}, ""),
    ({}, "chat-data UUID=u-1 /root/key luks,nofail\n"),
])
def test_a_volume_set_up_without_a_label_is_never_replaced_by_a_new_one(luks, opened, crypttab):
    host = Host(sda=root(), sdb=sealed(), sdc=blank())
    host.open.update(opened)
    with pytest.raises(luks.Refused, match="is not formatted"):
        converge(luks, host, crypttab=crypttab)
    assert host.changes == []

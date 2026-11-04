"""fix-16: a container's mount numbers come from its live config (fundament.virt mount_numbers):
a path keeps the `mpN` it holds, a new path takes the lowest free one, a pinned slot is taken as
it is, and a number the model no longer has is never reused."""

import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "mount_numbers",
    ROOT / "collections/ansible_collections/fundament/virt/plugins/filter/mount_numbers.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
pct_mount_points = _module.pct_mount_points
incus_mount_points = _module.incus_mount_points
mount_numbers = _module.mount_numbers
mount_strays = _module.mount_strays

# A file server whose twelve numbers were given by hand, in an order that is not its sources'
# names: the shape of a site that pinned every slot to match its live guest.
LIVE = {
    0: "/data", 1: "/public", 2: "/home/alpha", 3: "/home/bravo", 4: "/home/charlie",
    5: "/data/games", 6: "/data/books", 7: "/data/music", 8: "/data/pictures",
    9: "/data/video", 10: "/agents", 11: "/archive",
}
CONFIG = "\n".join(
    ["arch: amd64", "hostname: files", "memory: 2048",
     "net0: name=eth0,bridge=vmbr0,hwaddr=02:00:00:00:00:01,ip=192.0.2.10/24,type=veth"]
    + [f"mp{n}: /tank{p},mp={p}" + (",ro=1" if n == 1 else "") for n, p in sorted(LIVE.items())]
    + ["onboot: 1", "unprivileged: 1"])


def _row(dest, **kw):
    return {"src": f"/tank{dest}", "dest": dest, "ro": False, "shift": False, "ensure": False,
            **kw}


# The rows as the model hands them without a single slot: in the order of their source.
UNPINNED = [_row(p) for p in sorted(LIVE.values())]
PINNED = [_row(p, slot=n) for n, p in sorted(LIVE.items())]


def _numbers(rows):
    return {r["dest"]: r["slot"] for r in rows}


def test_the_config_text_reads_as_its_numbers():
    assert pct_mount_points(CONFIG) == LIVE
    assert pct_mount_points("") == {}
    assert pct_mount_points("mp3: local:subvol-100-disk-1,mp=/srv/x,size=8G\nunused0: x") \
        == {3: "/srv/x"}


def test_unpinned_rows_keep_the_numbers_the_pinned_rows_describe():
    unpinned = mount_numbers(UNPINNED, pct_mount_points(CONFIG))
    assert _numbers(unpinned) == _numbers(mount_numbers(PINNED, pct_mount_points(CONFIG))) == {
        p: n for n, p in LIVE.items()}
    assert {r["why"] for r in unpinned} == {"kept"}
    assert mount_strays(UNPINNED, LIVE) == []


def test_a_new_path_that_sorts_first_shifts_nothing():
    rows = [_row("/aaa")] + UNPINNED
    out = mount_numbers(rows, LIVE)
    assert out[0]["slot"] == 12 and out[0]["why"] == "new"
    assert {r["dest"]: r["slot"] for r in out[1:]} == {p: n for n, p in LIVE.items()}


def test_a_fresh_guest_numbers_in_the_rows_order():
    out = mount_numbers([_row("/b"), _row("/a", slot=0), _row("/c")], {})
    assert [(r["dest"], r["slot"], r["why"]) for r in out] == [
        ("/b", 1, "new"), ("/a", 0, "pinned"), ("/c", 2, "new")]


def test_a_stray_number_is_named_and_never_reused():
    live = {0: "/a", 1: "/gone"}
    out = mount_numbers([_row("/a"), _row("/b")], live)
    assert _numbers(out) == {"/a": 0, "/b": 2}
    assert [s["slot"] for s in mount_strays([_row("/a"), _row("/b")], live)] == [1]


def test_a_pinned_path_held_elsewhere_carries_where():
    out = mount_numbers([_row("/a", slot=3)], {1: "/a"})
    assert (out[0]["slot"], out[0]["moved_from"]) == (3, 1)
    assert mount_numbers([_row("/a", slot=1)], {1: "/a"})[0]["moved_from"] is None


def test_incus_devices_read_as_their_numbers():
    devices = {"eth0": {"type": "nic", "name": "eth0"},
               "mp0": {"type": "disk", "path": "/a", "source": "/tank/a"},
               "mp4": {"type": "disk", "path": "/b", "source": "/tank/b"},
               "root": {"type": "disk", "path": "/", "pool": "default"}}
    assert incus_mount_points(devices) == {0: "/a", 4: "/b"}
    assert incus_mount_points(None) == {}

"""What the homes role does with each home: the plan its filters make from the model's rows
and what the host says, and what the model hands it."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

from fundament_model import load_site
from fundament_model.bindings import bind_homes

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "homes_filter",
    ROOT / "collections/ansible_collections/fundament/storage/plugins/filter/homes.py")
homes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(homes)

GIB = 1024 ** 3
HOME = "tank/homes/fay"
LISTING = "{}\t{}\t/tank/homes/fay\tyes"


def _wanted(refquota=10 * GIB, received=False, **over):
    return {HOME: {"refquota": refquota, "stated": "10G", "mountpoint": "/tank/homes/fay",
                   "received": received, "properties": {}, **over}}


@pytest.mark.parametrize("held, grows, said", [
    (5 * GIB, True, False),  # below the model's: it grows
    (10 * GIB, False, False),
    (20 * GIB, False, True),  # above: it stays, and the run says so
    (0, False, True),  # none: setting one would lower it
])
def test_a_home_refquota_is_never_lowered(held, grows, said):
    plan = homes.home_datasets(_wanted(), [LISTING.format(HOME, held or "none")])
    assert (HOME in plan["grow"]) is grows
    assert bool(plan["said"]) is said
    assert not plan["create"] and not plan["properties"]
    assert all(bytes_ > held for bytes_ in plan["grow"].values())


def _stat(uid, dev=7, isdir=True):
    return {"isdir": isdir, "dev": dev, "uid": uid}


def _owners(path_stat, accounts=None):
    exports = {"/tank/homes": {"fay": "fay"}}
    stats = [{"item": "/tank/homes", "stat": _stat(0, dev=1)},
             {"item": "/tank/homes/fay", "stat": path_stat}]
    return homes.home_owners(exports, stats, {"fay": ["fay", "1201", "1201"]}
                             if accounts is None else accounts)


def test_a_home_owned_by_another_than_root_is_never_chowned():
    assert _owners(_stat(0))["give"] == [
        {"path": "/tank/homes/fay", "row": {"owner": "fay", "group": "1201"}}]
    for uid in (1201, 4711):
        assert _owners(_stat(uid))["give"] == []
    assert "an owner other than root is never changed" in " ".join(_owners(_stat(4711))["said"])


def test_nothing_is_written_where_a_homes_mount_is_missing():
    # The directory lies on the export's own filesystem, or is not there: the parent's.
    for missing in (_stat(0, dev=1), _stat(0, isdir=False)):
        out = _owners(missing)
        assert out["give"] == []
        assert "the home's mount is missing; nothing is written there" in " ".join(out["said"])


SITE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example-home"
STORAGE = """\
pools:
  tank: {host: bench-1, key: prompt}
datasets:
  tank/homes: {parent: true, homes: {quota: 10G}}
  tank/homes/fay: {%s}
shares:
  homes: {service: nfs, dataset: tank/homes, export: /tank/homes,
          clients: {segment: office}, sec: sys}
"""


def test_a_received_home_is_never_created_sized_or_owned(tmp_path):
    # What the plan does with one: nothing, whether the host has it or not.
    for listing in ([], [LISTING.format(HOME, 1 * GIB)], [LISTING.format(HOME, "none")]):
        plan = homes.home_datasets(_wanted(received=True, properties={"readonly": "on"}), listing)
        assert plan == {"create": {}, "properties": {}, "grow": {}, "said": [], "astray": []}

    # What the model hands the role: a received home is a dataset to leave alone, and no
    # directory to give an owner.
    for row, owned in (("", True), ("received: true", False)):
        site = tmp_path / ("own" if owned else "received") / SITE.name
        shutil.copytree(SITE, site)
        (site / "storage.yml").write_text(STORAGE % row)
        with (site / "services.yml").open("a") as services:
            services.write("nfs: {type: nfs, provided_by: {host: bench-1}, segments: [office]}\n")
        bound = bind_homes(load_site(site), "bench-1")
        assert bound["homes_datasets"][HOME]["received"] is not owned
        assert bound["homes_exports"] == ({"/tank/homes": {"fay": "fay"}} if owned else {})

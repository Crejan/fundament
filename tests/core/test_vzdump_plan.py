"""home-fix-b: the guest backup plans (fundament.virt vzdump_plan): a second run plans nothing,
a storage and a job are added when absent, a difference is set, a selection the model moved
away from is deleted by name."""

import importlib.util
import pathlib

import pytest
from ansible.errors import AnsibleFilterError

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "vzdump_plan",
    ROOT / "collections/ansible_collections/fundament/virt/plugins/filter/vzdump_plan.py")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
pve_storage_plan = _module.pve_storage_plan
vzdump_job_plan = _module.vzdump_job_plan

STORAGE = {"server": "store.office.example.org", "export": "/srv/scratch",
           "content": ["backup", "iso"], "nodes": ["hv1", "hv2"], "prune": "keep-daily=7"}
LIVE_STORAGE = {"storage": "scratch", "type": "nfs", "server": "store.office.example.org",
                "export": "/srv/scratch", "content": "iso,backup", "nodes": "hv2,hv1",
                "options": "vers=4.2", "prune-backups": "keep-daily=7"}
JOB = {"storage": "scratch", "schedule": "00:30", "mode": "snapshot", "compress": "zstd",
       "prune": "keep-daily=7,keep-weekly=4", "all": True, "vmids": [], "exclude": [102, 100],
       "mailto": "ops@example.org", "bwlimit": 0}
LIVE_JOB = {"id": "nightly", "storage": "scratch", "schedule": "00:30", "mode": "snapshot",
            "compress": "zstd", "prune-backups": "keep-daily=7,keep-weekly=4", "enabled": 1,
            "all": 1, "exclude": "100,102", "mailto": "ops@example.org",
            "mailnotification": "failure"}


def test_a_storage_is_added_when_absent_and_left_when_equal():
    plan = pve_storage_plan("scratch", STORAGE, [])
    assert plan["action"] == "add"
    assert plan["args"][:2] == ["nfs", "scratch"]
    assert plan["args"][plan["args"].index("--content") + 1] == "backup,iso"
    assert pve_storage_plan("scratch", STORAGE, [LIVE_STORAGE])["action"] == ""


def test_a_storage_that_differs_is_set_and_another_type_is_refused():
    plan = pve_storage_plan("scratch", {**STORAGE, "nodes": ["hv1"]}, [LIVE_STORAGE])
    assert plan["action"] == "set" and plan["args"][0] == "scratch"
    with pytest.raises(AnsibleFilterError, match="is a dir storage"):
        pve_storage_plan("scratch", STORAGE, [{**LIVE_STORAGE, "type": "dir"}])


def test_a_job_is_created_when_absent_and_a_second_run_plans_nothing():
    plan = vzdump_job_plan("nightly", JOB, [])
    assert plan["action"] == "add" and plan["args"][:2] == ["--id", "nightly"]
    assert plan["args"][plan["args"].index("--exclude") + 1] == "100,102"
    assert "--bwlimit" not in plan["args"]
    assert vzdump_job_plan("nightly", JOB, [LIVE_JOB])["action"] == ""


def test_a_moved_selection_sets_vmid_and_deletes_the_rest_by_name():
    named = {**JOB, "all": False, "vmids": [101, 100], "exclude": [], "mailto": ""}
    plan = vzdump_job_plan("nightly", named, [LIVE_JOB])
    assert plan["action"] == "set"
    assert plan["args"][plan["args"].index("--vmid") + 1] == "100,101"
    assert plan["args"][-2:] == ["--delete", "all,exclude,mailto,mailnotification"]


def test_a_job_without_a_selection_is_refused():
    with pytest.raises(AnsibleFilterError, match="selects all or names guests"):
        vzdump_job_plan("nightly", {**JOB, "all": False, "vmids": []}, [])


def test_a_retention_the_tool_stored_in_its_own_order_is_no_change():
    # The tool sorts the keep-* keys; an API read may answer a mapping.
    job = {**JOB, "prune": "keep-daily=7,keep-weekly=4,keep-monthly=3"}
    for live in ("keep-daily=7,keep-monthly=3,keep-weekly=4",
                 {"keep-daily": "7", "keep-monthly": "3", "keep-weekly": "4"}):
        plan = vzdump_job_plan("nightly", job, [{**LIVE_JOB, "prune-backups": live}])
        assert plan["action"] == ""
    storage = {**STORAGE, "prune": "keep-daily=7,keep-weekly=4"}
    live = {**LIVE_STORAGE, "prune-backups": "keep-weekly=4,keep-daily=7"}
    assert pve_storage_plan("scratch", storage, [live])["action"] == ""


def test_a_set_leaves_the_fixed_keys_out_and_a_moved_server_is_refused():
    plan = pve_storage_plan("scratch", {**STORAGE, "nodes": ["hv1"]}, [LIVE_STORAGE])
    assert "--server" not in plan["args"] and "--export" not in plan["args"]
    with pytest.raises(AnsibleFilterError, match="pvesm remove scratch"):
        pve_storage_plan("scratch", STORAGE, [{**LIVE_STORAGE, "server": "192.0.2.10"}])

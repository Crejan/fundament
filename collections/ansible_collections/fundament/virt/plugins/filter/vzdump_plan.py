"""home-fix-b: a hypervisor's guest backup configuration as the tool's own commands take it
(unit-tested in tests/core). Two plans against one read of the live state: `pve_storage_plan`
for the NFS storage a job dumps to, `vzdump_job_plan` for the job. Each answers an action
(`add`, `set` or none) and the argv's arguments after the program, so the task's argv keeps a
literal program and a second run plans nothing. A key the live job holds and the model does
not (a selection the job moved away from, a mail that went) is deleted by name, never left to
accumulate."""

from ansible.errors import AnsibleFilterError

# The job's keys the model owns, in the tool's spelling; `all` and `vmid` exclude each other.
JOB_KEYS = ("storage", "schedule", "mode", "compress", "prune-backups", "enabled", "all",
            "vmid", "exclude", "mailto", "mailnotification", "bwlimit")
STORAGE_KEYS = ("server", "export", "content", "nodes", "options", "prune-backups")
# The NFS plugin's fixed keys: pvesm set refuses them even unchanged, so a set leaves them out and
# a storage that differs in one is the operator's to remove before the run adds it anew.
STORAGE_FIXED = ("server", "export")


def _csv(value):
    """A comma list as the tool prints it, order-free; a list as the model sends it."""
    if isinstance(value, (list, tuple)):
        return ",".join(sorted(str(v) for v in value))
    return ",".join(sorted(p for p in str(value or "").split(",") if p))


def _prune(value):
    """A retention as the tool stores it, order-free: it sorts the keys, the model need not; a
    mapping as an API read may answer it."""
    if isinstance(value, dict):
        pairs = (f"{k}={v}" for k, v in value.items())
    else:
        pairs = (p for p in str(value or "").split(",") if p)
    return ",".join(sorted(pairs))


def _storage_desired(storage, options):
    return {"server": storage["server"], "export": storage["export"],
            "content": _csv(storage["content"]), "nodes": _csv(storage["nodes"]),
            "options": options, "prune-backups": storage["prune"]}


def pve_storage_plan(name, storage, live, options="vers=4.2"):
    """`add`/`set` for the NFS storage `name` against the live storage list (pvesh get
    /storage), or none."""
    if not isinstance(storage, dict) or not all(k in storage for k in
                                                ("server", "export", "content", "nodes", "prune")):
        raise AnsibleFilterError(f"pve_storage_plan: {name}: server, export, content, nodes, prune")
    desired = _storage_desired(storage, options)
    current = next((s for s in live or [] if s.get("storage") == name), None)
    args = [a for key in STORAGE_KEYS for a in (f"--{key}", desired[key])]
    if current is None:
        return {"action": "add", "args": ["nfs", name, *args]}
    if current.get("type") != "nfs":
        raise AnsibleFilterError(f"pve_storage_plan: {name} is a {current.get('type')} storage on "
                                 "the node; the model dumps to an NFS share of that name")
    moved = [k for k in STORAGE_FIXED if str(current.get(k, "")) != str(desired[k])]
    if moved:
        raise AnsibleFilterError(
            f"pve_storage_plan: {name}: " + ", ".join(
                f"{k} is {current.get(k, '')}, the model says {desired[k]}" for k in moved)
            + f"; the tool does not change them: move the jobs off it, `pvesm remove {name}`, "
            "and run again")
    args = [a for key in STORAGE_KEYS if key not in STORAGE_FIXED
            for a in (f"--{key}", desired[key])]
    same = all(_csv(current.get(k, "")) == _csv(v) if k in ("content", "nodes")
               else _prune(current.get(k)) == _prune(v) if k == "prune-backups"
               else str(current.get(k, "")) == str(v) for k, v in desired.items())
    return {"action": "" if same else "set", "args": [name, *args]}


def _job_desired(job):
    out = {"storage": job["storage"], "schedule": job["schedule"], "mode": job["mode"],
           "compress": job["compress"], "prune-backups": job["prune"], "enabled": "1"}
    if job.get("all"):
        out["all"] = "1"
        if job.get("exclude"):
            out["exclude"] = _csv(job["exclude"])
    else:
        if not job.get("vmids"):
            raise AnsibleFilterError("vzdump_job_plan: a job selects all or names guests")
        out["vmid"] = _csv(job["vmids"])
    if job.get("mailto"):
        out["mailto"] = job["mailto"]
        out["mailnotification"] = "failure"
    if job.get("bwlimit"):
        out["bwlimit"] = str(int(job["bwlimit"]))
    return out


def vzdump_job_plan(name, job, live):
    """`add` (pvesh create /cluster/backup) or `set` (pvesh set /cluster/backup/<id>) for
    the job `name` against the live job list, or none."""
    for key in ("storage", "schedule", "mode", "compress", "prune"):
        if not isinstance(job, dict) or key not in job:
            raise AnsibleFilterError(f"vzdump_job_plan: {name}: storage, schedule, mode, "
                                     "compress, prune")
    desired = _job_desired(job)
    current = next((j for j in live or [] if j.get("id") == name), None)
    args = [a for key in JOB_KEYS if key in desired for a in (f"--{key}", desired[key])]
    if current is None:
        return {"action": "add", "args": ["--id", name, *args]}

    def shown(key):
        value = current.get(key)
        if key in ("vmid", "exclude"):
            return _csv(value)
        if key in ("all", "enabled"):
            return "1" if value in (1, "1", True) else ""
        if key == "prune-backups":
            return _prune(value)
        return "" if value is None else str(value)

    same = all(shown(k) == (_prune(desired[k]) if k == "prune-backups" and k in desired
                            else desired.get(k, "")) for k in JOB_KEYS)
    gone = [k for k in JOB_KEYS if k not in desired and shown(k)]
    if gone:
        args += ["--delete", ",".join(gone)]
    return {"action": "" if same else "set", "args": [name, *args]}


class FilterModule:
    def filters(self):
        return {"pve_storage_plan": pve_storage_plan, "vzdump_job_plan": vzdump_job_plan}

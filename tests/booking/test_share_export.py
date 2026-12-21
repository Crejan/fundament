"""Shares get their NFS export only once attached to an instance.

So a request naming a share is accepted with an empty export, the share is
attached at instance create, and the export is read back before anything is
pushed to the node. A share that still has none strands the booking - it
must never come up `ready` with the mount silently missing. `job update`
re-reads the exports the same way.
"""

from __future__ import annotations

from booking_fakes import inline_threads
from test_booking_lifecycle import (  # noqa: F401
    UID,
    _fast_clone_polls,
    booking,
    job_of,
    run,
)

from fundament_booking import handlers as handlers_mod
from fundament_booking import service as service_mod
from fundament_booking.wire import SHARE_VOLUME_TYPE

SHARE_REQUEST = '''
max_wait = "8h"
name = "run"

[[hardware]]
type = "1V100.6V"

[[shares]]
name = "datasets"
mount_point = "/mnt/datasets"

[startup]
script = """
#!/bin/bash
echo hello
"""
'''


def _share_plan(svc, job_id):
    return [m for m in job_of(svc, job_id).mount_plan if m.kind == "share"]


def test_a_share_is_accepted_without_an_export_and_attached_at_create(booking):
    svc, verda, _ = booking
    share = verda.add_volume("datasets", region="FIN-01", type=SHARE_VOLUME_TYPE)
    svc.tick()
    reply = svc.handle(UID, {"op": "put", "toml": SHARE_REQUEST, "name": "run"})
    assert reply["ok"], reply
    assert _share_plan(svc, reply["job_id"])[0].mount_command == ""
    run(svc)
    assert verda.volume(share.id).attached_to, "the share was not attached"


def test_the_export_is_read_after_attach_and_pushed(booking):
    svc, verda, host = booking
    verda.add_volume("datasets", region="FIN-01", type=SHARE_VOLUME_TYPE)
    svc.tick()
    job_id = svc.handle(UID, {"op": "put", "toml": SHARE_REQUEST, "name": "run"})["job_id"]
    run(svc)
    assert job_of(svc, job_id).state == "ready", job_of(svc, job_id).message
    assert _share_plan(svc, job_id)[0].mount_command.startswith("mount -t nfs 10.0.0.9")
    assert "/var/lib/fundament-booking/shares" in host.files


def test_a_share_that_never_exports_strands_the_booking(booking):
    svc, verda, _ = booking
    verda.share_exports = False
    verda.add_volume("datasets", region="FIN-01", type=SHARE_VOLUME_TYPE)
    svc.tick()
    job_id = svc.handle(UID, {"op": "put", "toml": SHARE_REQUEST, "name": "run"})["job_id"]
    run(svc)
    job = job_of(svc, job_id)
    assert job.state == "stranded"
    assert "no NFS export" in job.message


def test_update_re_reads_the_export_and_mounts_now(booking):
    svc, verda, host = booking
    share = verda.add_volume("datasets", region="FIN-01", type=SHARE_VOLUME_TYPE)
    svc.tick()
    job_id = svc.handle(UID, {"op": "put", "toml": SHARE_REQUEST, "name": "run"})["job_id"]
    run(svc)
    assert job_of(svc, job_id).state == "ready"
    verda._volumes[share.id] = verda._volumes[share.id].model_copy(update={
        "mount_command": "mount -t nfs 10.0.0.42:/exports/datasets-v2 /mnt/datasets"})
    host.commands.clear()
    with inline_threads(handlers_mod, service_mod):
        reply = svc.handle(UID, {"op": "update", "job_id": job_id})
    assert reply["ok"], reply
    assert _share_plan(svc, job_id)[0].mount_command.startswith("mount -t nfs 10.0.0.42")
    assert any(argv[-2:] == ["/usr/local/sbin/fundament-booking-startup", "--mounts"]
               for _, argv, _ in host.commands), host.commands

"""The booking service reads a missing state.yaml as an empty state, so it must never start on
the bare directory beneath a state mount that is absent: the binding names the mount, the unit
requires and asserts it at every start, and the role refuses before anything starts."""

from __future__ import annotations

import posixpath
from pathlib import Path

import jinja2
import yaml

from fundament_model.bindings import BOOKING_STATE_DIR, bind_booking, booking_state_mount

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/cloud/roles/booking")
STATE_DIR = yaml.safe_load((ROLE / "vars/main.yml").read_text())["booking_state_dir"]


def _unit(mount: str) -> list[str]:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    env.filters.update(comment=lambda text: f"# {text}", dirname=posixpath.dirname,
                       basename=posixpath.basename)
    inputs = {**yaml.safe_load((ROLE / "defaults/main.yml").read_text()),
              **yaml.safe_load((ROLE / "vars/main.yml").read_text()),
              "ansible_managed": "managed", "booking_build": "b1",
              "booking_env_bin": "/opt/kit/envs/booking/current/venv/bin",
              "booking_state_mount": mount}
    return env.get_template("cloud-booking.service.j2").render(**inputs).splitlines()


def test_the_booking_service_does_not_start_on_an_unmounted_state_directory(site, copy):
    assert BOOKING_STATE_DIR == STATE_DIR

    # The binding: the mount the state lies on, a guest's or the host's own volume; none else.
    assert bind_booking(site, "spoke1")["booking_state_mount"] == ""
    assert booking_state_mount(site, "jump") == ""
    copy.replace("storage.yml", "    properties: {recordsize: 16K}\n",
                 "    properties: {recordsize: 16K}\n    mounts: [{host: jump, path: /var/lib}]\n")
    copy.replace("storage.yml", "mount: /srv/data,", f"mount: {STATE_DIR},")
    moved = copy.load()
    assert booking_state_mount(moved, "jump") == "/var/lib"
    assert bind_booking(moved, "spoke1")["booking_state_mount"] == STATE_DIR

    # The unit: the requirement and the assert where a mount is expected, neither without.
    mounted = _unit(STATE_DIR)
    assert f"RequiresMountsFor={STATE_DIR}" in mounted
    assert f"AssertPathIsMountPoint={STATE_DIR}" in mounted
    assert not any(line.startswith(("RequiresMountsFor=", "AssertPathIsMountPoint=", "Condition"))
                   for line in _unit(""))
    assert f"ExecStartPre=/usr/bin/test -O {STATE_DIR}" in _unit("")

    # The tasks: the mount is probed even in a dry run, the refusals come before anything
    # creates the state directory, writes what restarts the service or starts it, and the
    # directory is never created on an unmounted path.
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    names = [t["name"] for t in tasks]
    probe = tasks[names.index("Check that the state directory's mount point is mounted")]
    assert probe["check_mode"] is False and probe["ansible.builtin.command"]["argv"][0] == \
        "mountpoint"
    refusals = [names.index("Refuse to start the service on an unmounted state directory"),
                names.index("Refuse state the service account does not own")]
    create = names.index("Create the service-owned state directory")
    starts = [i for i, t in enumerate(tasks)
              if "notify" in t or "ansible.builtin.systemd_service" in t]
    assert max(refusals) < create < min(starts)
    assert all("ansible.builtin.assert" in tasks[i] for i in refusals)
    assert "booking_state_unmounted" in str(tasks[create]["when"])

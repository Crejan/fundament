"""A Verda account and a booked host, simulated well enough to book against.

These are not stubs that return canned values. They keep state and enforce the
rules the real things enforce - the ones this service has actually been caught
by:

  - a clone is accepted immediately and is NOT bootable until it has finished
    copying, which is where "OS volume must be detached" came from
  - a volume attaches to exactly one instance
  - deleting an instance takes only the volumes the call names
  - the trash is a place, not a deletion

FakeHost interprets what the service pipes to `bash -s` rather than pretending
to be a shell: it recognises the four scripts the service sends, answers the way
a node does, and records everything so a test can assert what a booking did to
its node and in what order. Any step can be made to fail, which is how the
stranded paths are covered.
"""

from __future__ import annotations

import contextlib
import itertools
import re
import subprocess

from fundament_booking.client import VerdaError
from fundament_booking.wire import InstanceTypeFact, VerdaInstance, VerdaVolume

# Reads of a fresh clone before it reports `detached`. More than one on
# purpose: a copy that lands on the first look would never exercise the wait.
CLONE_COPY_POLLS = 2


class FakeVerda:
    """One Verda account, in memory."""

    def __init__(self, types=(("1V100.6V", 1, "V100"),),
                 locations=("FIN-01", "FIN-02"), free=None) -> None:
        self._types = [InstanceTypeFact(instance_type=t, gpus=g, gpu_model=m)
                       for t, g, m in types]
        self._locations = list(locations)
        # (type, region) pairs that can be created right now.
        self._free = set(free) if free is not None else {
            (t.instance_type, loc) for t in self._types for loc in locations}
        self._volumes: dict[str, VerdaVolume] = {}
        self._instances: dict[str, VerdaInstance] = {}
        self._trash: dict[str, VerdaVolume] = {}
        self.share_exports = True  # False: a share never gains an export
        # Reads remaining before a cloning volume reports ready.
        self._copying: dict[str, int] = {}
        self._ids = itertools.count(1)
        self.calls: list[tuple] = []

    # --- what a test sets up ------------------------------------------------
    def add_volume(self, name, region="FIN-01", size=100, **kw) -> VerdaVolume:
        vid = f"vol-{next(self._ids)}"
        vol = VerdaVolume(id=vid, name=name, region=region, size=size,
                          status="detached", **kw)
        self._volumes[vid] = vol
        return vol

    def free_nothing(self) -> None:
        self._free.clear()

    # --- the client surface -------------------------------------------------
    def instance_types(self):
        return list(self._types)

    def locations(self):
        return list(self._locations)

    def availability(self):
        return [{"location_code": loc,
                 "availabilities": sorted(t for t, l in self._free if l == loc)}
                for loc in self._locations]

    def volumes(self):
        out = []
        for vol in self._volumes.values():
            left = self._copying.get(vol.id)
            if left is not None:
                # Reading a copy is what advances it, so a service that never
                # polls never sees it land - same as the real thing.
                self._copying[vol.id] = left - 1
                if left - 1 <= 0:
                    self._copying.pop(vol.id)
                    vol = vol.model_copy(update={"status": "detached"})
                    self._volumes[vol.id] = vol
            # A share has an export only once attached to an instance (the
            # live behaviour that made bookings mount nothing).
            if (vol.is_share and vol.attached_to and not vol.mount_command
                    and self.share_exports):
                vol = vol.model_copy(update={
                    "pseudo_path": f"/exports/{vol.name}",
                    "mount_command": f"mount -t nfs 10.0.0.9:/exports/{vol.name} /mnt/{vol.name}"})
                self._volumes[vol.id] = vol
            out.append(vol)
        return out

    def volume(self, volume_id):
        for vol in self.volumes():
            if vol.id == volume_id:
                return vol
        raise VerdaError(f"no volume {volume_id}")

    def instances(self):
        return list(self._instances.values())

    def trashed_volumes(self):
        return list(self._trash.values())

    def create_volume(self, name, size, vtype, location):
        self.calls.append(("create_volume", name, vtype, location))
        vol = self.add_volume(name, region=location, size=size, type=vtype)
        return vol

    def rename_volume(self, volume_id, name):
        self.calls.append(("rename_volume", volume_id, name))
        vol = self._volumes[volume_id]
        self._volumes[volume_id] = vol.model_copy(update={"name": name})

    def delete_volume(self, volume_id, permanent=False):
        self.calls.append(("delete_volume", volume_id, permanent))
        vol = self._volumes.pop(volume_id, None) or self._trash.pop(volume_id)
        if not permanent:
            self._trash[volume_id] = vol.model_copy(update={"status": "deleted"})

    def clone_volume(self, volume_id, name, location=""):
        self.calls.append(("clone_volume", volume_id, name, location))
        source = self._volumes.get(volume_id)
        if source is None:
            raise VerdaError(f"no volume {volume_id} to clone")
        clone = self.add_volume(name, region=location or source.region,
                                size=source.size)
        self._volumes[clone.id] = clone.model_copy(update={"status": "cloning"})
        self._copying[clone.id] = CLONE_COPY_POLLS
        return self._volumes[clone.id]

    def create_instance(self, *, instance_type, location, image, hostname,
                        description, existing_volumes):
        self.calls.append(("create_instance", instance_type, location, image,
                           hostname))
        if (instance_type, location) not in self._free:
            raise VerdaError(f"no {instance_type} free in {location}")
        boot = self._volumes.get(image)
        if boot is None:
            raise VerdaError(f"no volume {image}")
        if boot.status != "detached":
            # The live failure this rule exists for.
            raise VerdaError("OS volume must be detached")
        iid = f"inst-{next(self._ids)}"
        inst = VerdaInstance(id=iid, name=hostname, instance_type=instance_type,
                             region=location, status="running",
                             ip=f"203.0.113.{len(self._instances) + 10}",
                             description=description)
        self._instances[iid] = inst
        for vid in [image, *(existing_volumes or [])]:
            vol = self._volumes[vid]
            self._volumes[vid] = vol.model_copy(
                update={"attached_to": iid, "status": "attached",
                        "is_os_volume": vid == image})
        return inst

    def instance_action(self, instance_id, action, volume_ids=None,
                        permanent=False):
        self.calls.append(("instance_action", instance_id, action))
        inst = self._instances.get(instance_id)
        if inst is None:
            raise VerdaError(f"no instance {instance_id}")
        if action == "delete":
            del self._instances[instance_id]
            for vid, vol in list(self._volumes.items()):
                if vol.attached_to != instance_id:
                    continue
                if vid in (volume_ids or []):
                    self.delete_volume(vid, permanent=permanent)
                else:
                    # Not named: it survives, detached and untouched.
                    self._volumes[vid] = vol.model_copy(
                        update={"attached_to": "", "status": "detached"})
            return
        self._instances[instance_id] = inst.model_copy(
            update={"status": "running" if action == "start" else "off"})


class FakeHost:
    """A booked node, reached the way the service reaches one.

    Stands in for shell.Ssh: it sees exactly what would be piped to `bash -s`,
    recognises which of the service's scripts it is, and answers as a node
    would. What it was told is kept for the test to inspect.
    """

    PUBKEY = "A" * 43 + "="

    def __init__(self) -> None:
        self.commands: list[tuple[str, list[str], str]] = []
        self.files: dict[str, str] = {}
        self.tunnel_up = False
        self.peers: str = ""
        self.reachable = True
        self._fail: dict[str, str] = {}

    def fail_on(self, marker: str, why: str = "it broke") -> None:
        """Make the script containing `marker` exit non-zero."""
        self._fail[marker] = why

    @staticmethod
    def _done(rc: int, out: str = "", err: str = ""):
        return subprocess.CompletedProcess([], rc, out, err)

    def node(self, ip, argv, timeout, stdin=None):
        self.commands.append((ip, list(argv), stdin or ""))
        if not self.reachable:
            return self._done(255, "", "ssh: connect to host: No route to host")
        script = stdin or " ".join(argv)
        for marker, why in self._fail.items():
            if marker in script:
                return self._done(1, "", why)
        if argv == ["true"]:
            return self._done(0)
        if "wg genkey" in script:
            return self._done(0, self.PUBKEY + "\n")
        if "wg-quick@wg0" in script:
            self.tunnel_up = True
            return self._done(0, "license tunnel up (handshake ok)\n")
        if "/var/lib/extrausers" in script:
            for name in re.findall(r'>"\$d/([^"]+)"\.tmp', script):
                self.files[f"extrausers/{name}"] = ""
            return self._done(0, "identity applied: 1 users\n")
        if "fundament-booking" in script:
            for path in re.findall(r">(/var/lib/fundament-booking/\S+)\.new", script):
                self.files[path] = ""
            return self._done(0)
        return self._done(0)

    def license(self, stdin):
        self.peers = stdin
        return self._done(0, "applied\n")


class FakeSssd:
    """A joined host's SSSD, as the commands the service asks it with see it.

    Stands in for subprocess.run, so what an exit code means stays the service's
    reading. The answers are read from the sources (SSSD 2.9.4, glibc getent.c),
    not measured on a host:

      - getent prints the entry and exits 0. Without one it prints nothing and
        exits 2 and does not say why: a group that is gone, a stopped SSSD and
        an offline one that never cached it are the same answer.
      - a group nobody is in is an entry with an empty last field, exit 0.
      - sss_ssh_authorizedkeys exits 0 with one key per line, 0 with nothing for
        a user without a key, 1 both for a user SSSD does not know and for an
        SSSD that does not answer.
      - dbus-send exits 1 when InfoPipe does not reply, does not know the user
        or does not admit the caller; an attribute the entry lacks is missing
        from the reply.
      - a disabled user (nsAccountLock TRUE in the directory) is a group member,
        a passwd entry and a key like any other; only InfoPipe tells.

    `state`: "up"; "stopped", no socket answers; "hung", a socket takes the
    request and nothing comes back, which only the caller's timeout ends;
    "memory-cache", SSSD stopped a moment ago: getent still answers from the
    client's memory cache, which holds neither keys nor attributes; "keys-down",
    the ssh responder alone does not answer.
    """

    def __init__(self, group: str) -> None:
        self.group = group
        self.state = "up"
        self.members: list[str] = []
        self.users: dict[str, tuple[int, str]] = {}  # name -> uid, key
        self.disabled: set[str] = set()

    def add(self, name: str, uid: int, key: str) -> None:
        self.users[name] = (uid, key)
        self.members.append(name)

    def _entry(self, database: str, name: str) -> str:
        if database == "group" and name == self.group:
            return f"{name}:*:9000:{','.join(self.members)}\n"
        if database == "passwd" and name in self.users:
            uid = self.users[name][0]
            return f"{name}:*:{uid}:{uid}:{name}:/home/{name}:/bin/bash\n"
        return ""

    def run(self, argv, timeout=None, **_ignored):
        def done(rc, out=""):
            return subprocess.CompletedProcess(argv, rc, out, "")

        if self.state == "hung":
            raise subprocess.TimeoutExpired(argv, timeout)
        if argv[0] == "getent":
            answers = self.state in ("up", "memory-cache", "keys-down")
            entry = self._entry(*argv[-2:]) if answers else ""
            return done(0, entry) if entry else done(2)
        name = argv[1] if argv[0] == "sss_ssh_authorizedkeys" else next(
            a.removeprefix("string:") for a in argv if a.startswith("string:"))
        answers = ("up",) if argv[0] == "sss_ssh_authorizedkeys" else ("up", "keys-down")
        if self.state not in answers or name not in self.users:
            return done(1)
        if argv[0] == "sss_ssh_authorizedkeys":
            return done(0, f"{self.users[name][1]}\n")
        attrs = {"mail": f"{name}@example.org"}
        if name in self.disabled:
            attrs["nsAccountLock"] = "TRUE"
        return done(0, "method return time=1 sender=:1.5 -> destination=:1.9\n   array [\n"
                    + "".join(f'      dict entry(\n         string "{k}"\n'
                              f'         variant             array [\n'
                              f'               string "{v}"\n            ]\n      )\n'
                              for k, v in attrs.items()) + "   ]\n")


@contextlib.contextmanager
def inline_threads(*modules):
    """Run the service's worker threads on the caller's thread.

    Booking and preparation are started as threads so a slow node cannot stall
    the poll loop. In a test that would mean sleeping and hoping; running the
    same code inline makes the whole lifecycle deterministic, with no timing
    assumptions and nothing to flake.
    """
    class _Inline:
        def __init__(self, target=None, args=(), kwargs=None, **_ignored):
            self._call = lambda: target(*args, **(kwargs or {}))

        def start(self):
            self._call()

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return False

    saved = [(m, m.threading.Thread) for m in modules]
    for module, _ in saved:
        module.threading.Thread = _Inline
    try:
        yield
    finally:
        for module, original in saved:
            module.threading.Thread = original


class FakeZulip:
    """A ZulipNotifier that records instead of posting.

    Carries the attributes the bot reads off its notifier (site, auth,
    timeouts, channel_template) so ZulipBot can be built on it unchanged.
    """

    def __init__(self, channel_template: str = "bookings/{user}",
                 ids: dict | None = None) -> None:
        self.site = "https://chat.example.org"
        self.auth = ("bot@example.org", "key")
        self.timeouts = (1.0, 1.0)
        self.mode = "channel"
        self.channel_template = channel_template
        self.email_map: dict[str, str] = {}
        self.sent: list[tuple[str, str, str]] = []   # (user, topic, content)
        self.channels: list[str] = []
        self._ids = dict(ids or {"alice": 7})

    def _recipient_for(self, user: str) -> int:
        if user not in self._ids:
            raise RuntimeError(f"no Zulip account for {user}")
        return self._ids[user]

    def send(self, user, topic, content):
        self.sent.append((user, topic, content))

    def send_or_raise(self, user, topic, content):
        self.send(user, topic, content)

    def setup_user(self, user):
        channel = self.channel_template.format(user=user)
        self.channels.append(channel)
        return channel

    def in_topic(self, topic: str) -> list[str]:
        return [c for _u, t, c in self.sent if t == topic]

    def headlines(self) -> list[str]:
        """The bolded first word of each message - what it reports."""
        return [c.split("**")[1] for _u, _t, c in self.sent if "**" in c]

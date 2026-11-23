"""What a booking is called, and how its ownership is read back out.

The hostname is a LABEL - anyone can set one in the console, so no code here or
anywhere else derives ownership from it. The description is the marker this
service writes on the instances it creates, and it is the only evidence the
reaper acts on.
"""

from __future__ import annotations

import re

from .model import Job


def instance_hostname(job: Job) -> str:
    """`<owner>-<name>`: who owns it, and what the user called it.

    A label for the operator's eye and for DNS, nothing more: ownership and the
    job id ride in the instance DESCRIPTION (booking_description), which is what
    the reaper and the adoption path read. A hostname is a label, not a claim -
    the node states nothing about who owns it, and no code derives ownership from
    it. The name is also what `<owner>-<name>.<dns_zone>` resolves to, which is
    the address the ready message hands the user.
    """
    return f"{job.owner_name}-{job.request.name}"


# The ownership marker. create_instance writes it as the instance
# description; ONLY what carries it is ours to delete. A hostname is a
# user-facing label anyone can pick in the console - it must never be the
# reaper's evidence. The optional `/<service_id>` names the deployment that
# created it, so two services against one account (a standby while the
# booking host is up) never delete each other's instances. Running instances
# carry these words: changing them orphans every booking already made.
DESCRIPTION_RE = re.compile(
    r"^verda-booking (\d{5,})(?:/(\S+))? for ([a-z]{1,32})(?: - (.*))?$")


def booking_description(job: Job, service_id: str = "") -> str:
    tag = f"{job.job_id}/{service_id}" if service_id else job.job_id
    return " - ".join(filter(None, [
        f"verda-booking {tag} for {job.owner_name}", job.request.name]))


def parse_description(description: str) -> tuple[str, str, str, str] | None:
    """(job_id, service_id, owner, name) when ours, else None. service_id is
    "" for an instance created before service ids were configured."""
    m = DESCRIPTION_RE.match(description or "")
    return (m.group(1), m.group(2) or "", m.group(3),
            m.group(4) or "") if m else None


# The label rule of the provider's dns-zone source, mirrored so the name in
# the login line is the one DNS actually serves.
_DNS_UNSAFE = re.compile(r"[^a-z0-9-]+")


def dns_label(hostname: str) -> str:
    return _DNS_UNSAFE.sub("-", hostname.strip().lower()).strip("-")[:63].strip("-")


def login_line(job: Job, zone: str, tag: str = "") -> str:
    """What the user types on their machine. The DNS name (site VPN up) spares
    them the raw ip; HostKeyAlias pins the host key on the BOOKING - Verda
    recycles public IPv4 and the image drops its host keys at seal, so the
    next booking on a reused address or name would otherwise trip the
    host-key-mismatch banner and demand ssh-keygen -R."""
    inst = job.instance
    target = f"{dns_label(inst.hostname)}.{zone}" if zone else inst.ip
    tagged = f"-P {tag} " if tag else ""
    return (f"ssh {tagged}-o HostKeyAlias=verda-{job.job_id} "
            f"{job.owner_name}@{target}")

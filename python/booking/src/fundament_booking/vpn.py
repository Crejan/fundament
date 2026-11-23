"""The booked node's WireGuard tunnel.

A self-contained job: allocate a /32 from the pool, ensure the node's keypair,
write its wg0.conf, bring it up, and keep the far side's peer set converged
with the open bookings. What the tunnel CARRIES is not this module's business -
today the peer happens to be the DCV license server, which is why the config
names it that, but nothing here depends on the traffic being licensing.

It reaches back into the service for the state it shares with everything else
(the job list, the lock, the SSH transport); that back-reference is deliberate
and named rather than pretended away.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import subprocess
import threading

from . import shell
from .errors import Stranded
from .logfmt import fields, tail
from .model import Job

log = logging.getLogger("fundament-booking")

# A WireGuard public key is exactly 43 base64 chars plus one `=`. Anything
# else `wg set` would reject, so it must never reach the license VM's peer set.
WG_KEY_RE = re.compile(r"[A-Za-z0-9+/]{43}=")


class Tunnel:
    def __init__(self, svc) -> None:
        self.svc = svc
        # Serialises peer application: a slow poll-thread apply must not land
        # after a just-finished enrollment and remove the peer it added.
        self._apply_lock = threading.Lock()
        self._applied = ""
        self._error = ""

    @property
    def on(self) -> bool:
        c = self.svc.config
        return bool(c.license_wg_endpoint and c.license_wg_pubkey
                    and c.license_mgmt_host)

    def _allocate_wg_ip(self) -> str:
        """The lowest free /32 in the pool. Caller holds the lock; closed
        jobs free their address simply by not counting."""
        pool = ipaddress.ip_network(self.svc.config.node_wg_pool)
        used = {j.wg_ip for j in self.svc.state.jobs if j.is_open and j.wg_ip}
        used |= set(self.svc.config.node_wg_reserved)
        for host in pool.hosts():
            if str(host) not in used and host != pool.network_address + 1:
                return str(host)
        raise Stranded(f"the WireGuard pool {self.svc.config.node_wg_pool} is "
                       "exhausted")

    def _peer_ssh(self, stdin: str) -> subprocess.CompletedProcess:
        """shell.Ssh.license, with a timeout said the way an enrollment reads
        it - no tunnel means no booking, so this strands rather than logs."""
        try:
            return self.svc.sh.license(stdin)
        except shell.Timeout as exc:
            raise Stranded(str(exc)) from exc

    def sync_peers(self, must: bool = False) -> None:
        """Declaratively apply the open bookings' peers on the license VM.
        Cheap when nothing changed; `must` raises instead of logging, for the
        enrollment path where no license means no booking.

        Serialised on `_apply_lock`, with the payload recomputed
        INSIDE it right before the SSH: otherwise a slow poll-thread apply
        could land after a just-finished enrollment and remove the peer it
        added, stranding the fresh booking or cutting a live node's tunnel."""
        if not self.on:
            return
        with self._apply_lock:
            with self.svc.lock:
                peers = sorted((j.wg_pubkey, j.wg_ip) for j in self.svc.state.jobs
                               if j.is_open and j.wg_pubkey and j.wg_ip)
                payload = json.dumps([{"pubkey": p, "ip": i}
                                      for p, i in peers])
                if payload == self._applied and not must:
                    return
            done = self._peer_ssh(payload)
            return self._after_apply(done, payload, peers, must)

    def _after_apply(self, done, payload, peers, must) -> None:
        if done.returncode != 0:
            error = tail(done)
            if must:
                raise Stranded(f"the license server refused the peer update: "
                               f"{error}")
            if error != self._error:
                self._error = error
                log.error(fields(event="license-peers-failed", error=error,
                                 note="retried when the set changes or a "
                                      "booking prepares"))
            return
        with self.svc.lock:
            self._applied = payload
            self._error = ""
        log.info(fields(event="license-peers-applied", peers=len(peers)))

    def enroll(self, job: Job, ip: str) -> None:
        """Wire the node to the license server: key on the node, address
        from the pool, peer on the VM, tunnel up, RLM address answering."""
        done = self.svc.ssh(ip, ["sudo", "bash", "-s"],
                            self.svc.config.install_timeout,
                            stdin=shell.wg_keypair())
        if done.returncode != 0:
            raise Stranded(f"no WireGuard key on the node: {tail(done)}")
        pubkey = (done.stdout or "").strip().splitlines()[-1:] or [""]
        if not WG_KEY_RE.fullmatch(pubkey[0]):
            raise Stranded(f"the node returned no usable WireGuard public "
                           f"key ({tail(done)})")
        with self.svc.lock:
            if not job.wg_ip:
                job.wg_ip = self._allocate_wg_ip()
            job.wg_pubkey = pubkey[0]
            self.svc.save()
        self.sync_peers(must=True)
        c = self.svc.config
        conf = "\n".join([
            "[Interface]",
            "PrivateKey = $(cat /etc/cloud-node/wg.privkey)",
            f"Address = {job.wg_ip}/32",
            "",
            "[Peer]",
            f"PublicKey = {c.license_wg_pubkey}",
            f"Endpoint = {c.license_wg_endpoint}",
            f"AllowedIPs = {', '.join(c.node_wg_allowed)}",
            "PersistentKeepalive = 25",
            "",
        ])
        script = ("set -euo pipefail\numask 077\n"
                  f"cat >/etc/wireguard/wg0.conf <<EOF\n{conf}EOF\n"
                  + shell.wg_up(c.license_wg_ip, job.wg_ip))
        self.svc.ssh_or_strand(job, ip, ["sudo", "bash", "-s"],
                               self.svc.config.install_timeout,
                               "the licensing tunnel could not be brought up",
                               stdin=script)
        log.info(fields(event="license-enrolled", job=job.job_id,
                        wg_ip=job.wg_ip, instance=ip))

"""Open public SSH on a VM only while its way in is down.

The way in is a WireGuard tunnel, one peer's handshake, or the IKEv2 responder the host itself
is, a systemd unit; a host names either or both and the door opens when any it names is lost.

One unit, started by its timer and once by the converge before a later role shuts public SSH,
one execution context, root, and one interpreter: the host kit's, named by the unit. Every run
reads the live state and re-decides; nothing is remembered across runs except what has already
been logged.

  tunnel state  `wg show <interface> latest-handshakes`, the age of the handshake with ONE
                named peer. A missing interface, a missing peer or a peer that has never
                handshaked all count as "no handshake".
  responder     `systemctl is-active <unit>`: only `active` counts. A unit that is not
                installed, failed, stopped or has never started is no responder, and so is a
                `systemctl` that does not answer.
  door state    the firewall, read back on every tick: `ufw status`, or `iptables -C`
                against the tagged INPUT rule.

The rule: handshake older than the grace period (or absent), or the responder not running ->
the door is open; otherwise closed. A way in the host does not name is not watched. The
desired state is enforced on EVERY tick, so a firewall role that removed the rule between two
ticks re-acquires it on the next one.

A converge that runs on the host holds the door: while its marker file is younger than the hold
period the door is never shut, only opened, and the converge's last task ticks once more with
the marker gone. The play shuts public SSH when it has no more work on the host, not at the
tick that finds the responder running while ten minutes of the play are still to come over
connections that public SSH would carry. A converge that dies leaves the marker, and the door
stays open until the period ends: the direction that keeps the host reachable.

A command that does not answer leaves the door reading as shut, which is the direction
that opens it while the tunnel is down, and the next tick asks again.

Settings come from the JSON file the role renders, named by WG_FALLBACK_SETTINGS in the
unit; the binaries are among them, because a tool is bound to its deadline before it
is used and refuses a relative path.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
import time

from fundament_host import (
    CommandFailed,
    atomic_write,
    env,
    journal,
    load_settings,
    metric,
    tool,
    write_metrics,
)

DEFAULT_SETTINGS = "/etc/fundament/wg-fallback-ssh.json"

# Every key the renderer writes, with the value that keeps a missing or broken settings file
# harmless: the door stays shut and nothing is written. The binaries are absolute: each is
# bound to its deadline before the first child, and a timer's PATH is not a shell's.
SCHEMA = {
    "interface": (str, "wg0"),
    "peer": (str, ""),
    "unit": (str, ""),
    "grace_seconds": (int, 900),
    "backend": (str, "iptables"),
    "ssh_port": (int, 22),
    "comment_tag": (str, "fundament-wg-fallback"),
    "metrics_file": (str, "/var/lib/node_exporter/wg_fallback.prom"),
    "state_file": (str, "/run/fundament-wg-fallback-ssh.state"),
    "hold_file": (str, "/run/fundament-wg-fallback-ssh.hold"),
    "hold_seconds": (int, 7200),
    "command_timeout": (int, 15),
    "wg_command": (str, "/usr/bin/wg"),
    "systemctl_command": (str, "/usr/bin/systemctl"),
    "ufw_command": (str, "/usr/sbin/ufw"),
    "iptables_command": (str, "/usr/sbin/iptables"),
}

LOST = "lost"
PRESENT = "present"

OPEN = "open"
CLOSE = "close"
NONE = "none"

# The alert reads these; the open door is the one that matters.
DOOR = "wg_fallback_open"
DOOR_HELP = "Public SSH opened by the tunnel watchdog (1 = open)."
AGE = "wg_fallback_handshake_age_seconds"
AGE_HELP = "Age of the deciding peer's last handshake."

# The tag the recovery page greps under is the unit's SyslogIdentifier; this
# name only groups the lines inside the process.
log = journal("wg-fallback-ssh")


def tunnel_state(age: float | None, grace: float) -> str:
    """Whether the peer counts as reachable. `age` None means never seen."""
    if age is None or age > grace:
        return LOST
    return PRESENT


def decide(lost: bool, is_open: bool, held: bool = False) -> str:
    """The whole decision: what to do to the firewall, this tick. `lost`: a way in the
    host names is lost; `held`: a converge is running and shuts nothing.

    `is_open` is the firewall's own answer, not a remembered one, which is what
    makes the outcome an enforcement rather than a transition: a rule another
    role deleted reads as closed and is re-opened while the way in stays down.
    """
    want_open = lost
    if want_open and not is_open:
        return OPEN
    if not want_open and is_open and not held:
        return CLOSE
    return NONE


def handshake_age(lines, peer: str, now: float) -> float | None:
    """Age in seconds of `peer`'s handshake in `wg show latest-handshakes`.

    The peer's absence and a timestamp of 0 (configured, never handshaked) are
    the same answer, because both mean there is no tunnel to lose.
    """
    for fields in (line.split() for line in lines):
        if len(fields) != 2 or fields[0] != peer:
            continue
        try:
            stamp = float(fields[1])
        except ValueError:
            return None
        if stamp <= 0:
            return None
        return max(0.0, now - stamp)
    return None


class Backend:
    """A firewall the door can be opened in. Three questions, one answer each.

    `firewall` is the bound tool: its binary and its deadline were checked when
    the settings were read, and it is the seam a test replaces.
    """

    def __init__(self, firewall, port: int, tag: str):
        self.fw = firewall
        self.port = port
        self.tag = tag

    def retire(self) -> None:
        """Delete what an earlier setting of this door left behind. Nothing for a backend whose
        rule is its tool's own."""


class UfwBackend(Backend):
    """`ufw allow <port>/tcp`, i.e. the unscoped v4 row of `ufw status`.

    A host firewall role may delete exactly this rule on every run. That is no conflict:
    the next tick reads the firewall back and re-adds it while the tunnel is still down.
    """

    def is_open(self) -> bool:
        try:
            rows = self.fw.lines("status")
        except CommandFailed as unread:
            # A status nobody could read leaves the door reading as
            # shut, so the next tick re-opens it.
            log.warning("%s; the door reads as shut", unread)
            return False
        # The port may carry several rows, a scoped one among them, so every row is examined
        # and only an unscoped v4 ALLOW counts.
        want = [f"{self.port}/tcp", "ALLOW", "Anywhere"]
        return any(line.split() == want for line in rows)

    def open(self) -> bool:
        return self.fw.succeeded("allow", f"{self.port}/tcp")

    def close(self) -> bool:
        return self.fw.succeeded("delete", "allow", f"{self.port}/tcp")


class IptablesBackend(Backend):
    """One tagged INPUT rule, inserted at the top so the default-drop policy
    and the wg0-scoped SSH rule below it are never in the way."""

    def _spec(self) -> list:
        return ["-p", "tcp", "--dport", str(self.port),
                "-m", "comment", "--comment", self.tag, "-j", "ACCEPT"]

    def retire(self) -> None:
        """Every INPUT rule that carries the tag and is not the current spec goes, a duplicate of
        the current one with them: a changed port leaves no old door. A rule of another tag is
        another writer's."""
        try:
            rows = self.fw.lines("-S", "INPUT")
        except CommandFailed as unread:
            log.warning("%s; no old door looked for", unread)
            return
        current = ["-p", "tcp", "-m", "tcp", "--dport", str(self.port),
                   "-m", "comment", "--comment", self.tag, "-j", "ACCEPT"]
        kept = False
        for row in rows:
            words = shlex.split(row)
            tagged = any(w == "--comment" and words[n + 1] == self.tag
                         for n, w in enumerate(words[:-1]))
            if words[:2] != ["-A", "INPUT"] or not tagged:
                continue
            if words[2:] == current and not kept:
                kept = True
            elif self.fw.succeeded("-D", "INPUT", *words[2:]):
                log.info("WG-FALLBACK-RETIRED: INPUT rule of an older setting of the door "
                         "deleted: %s", " ".join(words[2:]))

    def is_open(self) -> bool:
        # The primitive, not the query layer: a non-zero exit is the answer to
        # `iptables -C`, not a failure, so nothing here is worth a warning.
        return self.fw.run("-C", "INPUT", *self._spec()).ok

    def open(self) -> bool:
        return self.fw.succeeded("-I", "INPUT", "1", *self._spec())

    def close(self) -> bool:
        return self.fw.succeeded("-D", "INPUT", *self._spec())


BACKENDS = {"ufw": (UfwBackend, "ufw_command"),
            "iptables": (IptablesBackend, "iptables_command")}


class Watchdog:
    def __init__(self, settings: dict, clock=time.time):
        self.s = settings
        self.clock = clock
        self.published = True
        self.shut_out = False
        timeout = float(self.s["command_timeout"])
        self.wg = tool(self.s["wg_command"], timeout=timeout)
        self.systemctl = tool(self.s["systemctl_command"], timeout=timeout)
        backend, command = BACKENDS[str(self.s["backend"])]
        self.door = backend(tool(self.s[command], timeout=timeout),
                            int(self.s["ssh_port"]), str(self.s["comment_tag"]))

    # -- what the tunnel says ----------------------------------------------

    def _age(self) -> float | None:
        try:
            answered = self.wg.lines("show", str(self.s["interface"]),
                                     "latest-handshakes")
        except CommandFailed as unread:
            # No interface, no wg, no answer inside the deadline: all three are
            # "no handshake", which opens the door. Fail-open on purpose - the
            # tunnel is the only other way in.
            log.warning("%s; reading as no handshake", unread)
            return None
        return handshake_age(answered, str(self.s["peer"]), self.clock())

    def _responder(self) -> str:
        """The unit's state. Only `active` is a responder: whatever else, or no answer inside
        the deadline, opens the door, the direction that keeps the host reachable."""
        answered = self.systemctl.run("is-active", str(self.s["unit"]))
        return PRESENT if answered.ok and answered.stdout.strip() == "active" else LOST

    def _held(self) -> bool:
        """Whether a converge's marker of the hold period stands. No marker, or none that can
        be read, is no hold."""
        try:
            age = self.clock() - os.stat(str(self.s["hold_file"])).st_mtime
        except OSError:
            return False
        return age <= float(self.s["hold_seconds"])

    # -- what the operator sees -------------------------------------------

    def read_state(self) -> dict:
        try:
            with open(str(self.s["state_file"]), encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return {}

    def write_state(self, state: dict) -> None:
        try:
            atomic_write(str(self.s["state_file"]), json.dumps(state) + "\n", mode=0o600)
        except OSError as unwritten:
            # Costs a repeated line on the next tick, nothing else.
            log.warning("state %s not written: %s", self.s["state_file"], unwritten)

    def publish(self, is_open: bool, age: float | None) -> None:
        """The two series the alerts read.

        A write that fails is reported and fails the run: the tick that opens the door is
        the one whose failure matters, the last published `wg_fallback_open 0` would stand
        while public SSH was open on an internet-facing VM, and
        WgFallbackSshOpen would never fire. No handshake has no age, and an
        absent series is what an alert expression can read; a sentinel is not.
        """
        interface = str(self.s["interface"])
        try:
            write_metrics(str(self.s["metrics_file"]), [
                metric(DOOR, DOOR_HELP, int(is_open),
                       {"interface": interface, "port": str(self.s["ssh_port"])}),
                        metric(AGE, AGE_HELP, None if age is None else round(age),
                       {"interface": interface}),
            ])
        except OSError as unwritten:
            self.published = False
            log.error("metrics %s not written: %s - the door is %s and nothing "
                      "says so", self.s["metrics_file"], unwritten,
                      "OPEN" if is_open else "shut")

    # -- the run ----------------------------------------------------------

    def run(self) -> str:
        grace = float(self.s["grace_seconds"])
        watched = bool(self.s["peer"])
        age = self._age() if watched else None
        tunnel = tunnel_state(age, grace) if watched else PRESENT
        responder = self._responder() if self.s["unit"] else PRESENT
        self.door.retire()
        is_open = self.door.is_open()
        held = self._held()
        action = decide(LOST in (tunnel, responder), is_open, held)

        if watched:
            self.report_tunnel(tunnel, age, grace)
        if self.s["unit"]:
            self.report_responder(responder)
        if action == OPEN and self.door.open():
            is_open = True
            log.info("WG-FALLBACK-OPENED: public SSH %s/tcp is open (%s).",
                     self.s["ssh_port"], self.s["backend"])
        elif action == CLOSE and self.door.close():
            is_open = False
            log.info("WG-FALLBACK-CLOSED: public SSH %s/tcp is shut again (%s).",
                     self.s["ssh_port"], self.s["backend"])

        if held and is_open and LOST not in (tunnel, responder):
            log.info("WG-FALLBACK-HELD: a converge is running; public SSH %s/tcp stays open "
                     "until it is done.", self.s["ssh_port"])

        self.shut_out = LOST in (tunnel, responder) and not is_open
        self.publish(is_open, age)
        return action

    def report_tunnel(self, state: str, age: float | None, grace: float) -> None:
        """One line per change of tunnel state, none while it holds.

        The loss line is what dates the outage in the journal - the door may
        open a tick later, or not at all if the firewall command fails. A first
        run with a healthy tunnel has nothing to report and stays silent.
        """
        previous = self.read_state()
        if previous.get("tunnel") == state:
            return
        self.write_state({**previous, "tunnel": state})
        if state == LOST:
            seen = "never" if age is None else f"{age:.0f}s ago"
            log.warning("WG-FALLBACK-LOST: no %s handshake with the deciding peer (%s, "
                        "grace %.0fs). Opening public SSH.",
                        self.s["interface"], seen, grace)
        elif previous.get("tunnel"):
            log.info("WG-FALLBACK-RESTORED: %s handshake with the deciding peer is back "
                     "(%.0fs old). Closing public SSH.", self.s["interface"], age or 0)


    def report_responder(self, state: str) -> None:
        """One line per change of the responder's state, as the tunnel's. A first run that
        finds it running has nothing to report; one that finds it down is the host that never
        had a responder, or lost it, and says so."""
        previous = self.read_state()
        if previous.get("responder") == state:
            return
        self.write_state({**previous, "responder": state})
        if state == LOST:
            log.warning("WG-FALLBACK-LOST: the responder %s does not run. Opening public SSH.",
                        self.s["unit"])
        elif previous.get("responder"):
            log.info("WG-FALLBACK-RESTORED: the responder %s runs again. Closing public SSH.",
                     self.s["unit"])


def main(settings: str = "") -> int:
    """One caller, the unit, and it names the settings file in WG_FALLBACK_SETTINGS; the
    parameter is there so a test can hand over its own. A door that should stand and does not
    fails the run: the converge that waits for the unit stops before a firewall role."""
    watchdog = Watchdog(load_settings(settings or env("WG_FALLBACK_SETTINGS",
                                                      DEFAULT_SETTINGS), SCHEMA))
    watchdog.run()
    return 0 if watchdog.published and not watchdog.shut_out else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

"""The dual-PSU halt decision for this host, re-evaluated on a timer.

Deployed by roles/nut. One caller, `nut-shutdown-decide.timer`, one execution
context, root, and one interpreter: the environment fundament.linux.host_kit builds,
which the unit and this shebang both name, so a run by hand decides what the
timer decides. The decision is made from state read at the moment of the call;
nothing hands it a verdict.

  UPS state     `upsc battery@localhost`, live from the driver
  supply state  psu_ac_ok / psu_present in the psu.prom that
                roles/psu_exporter writes as root every collector interval

The rule, in the order the outcomes are distinguishable:

  UPS online and battery not low  -> nothing to do
  UPS online, `LB` asserted       -> exhausted (recharging, or a weak battery)
  on battery, `LB` not asserted   -> bridging (it can still carry the host)
  on battery, `LB`, mains has AC  -> declined (the UPS circuit failed)
  a halt is already under way     -> nothing to do
  otherwise                       -> halt

A supply that cannot be read is not "ok", so an unreadable, stale or missing
psu.prom still leans towards halting - but never on its own: on battery and
low battery must hold alongside it. That is the halt condition the 2026-09-01
live test proved, and this file does not change it.

Settings come from the JSON file roles/nut renders, so this script is static and
runnable standalone. Every child it starts - the UPS read, the halt - is bound to
its deadline when those settings are read, so a halt command that could never
work is a journal line while the host is still up rather than an exception while
the power is failing.

Operator-visible lines go to stderr at crit, which journald reads off the unit;
the tag the runbook names (`journalctl -t nut`) is the unit's SyslogIdentifier,
and the priority travels as systemd's own prefix. The journal fields this file
used to attach (DECISION, MAINS_STATE, ...) are gone with python3-systemd, which
the pinned environment does not carry: every value they held is in the message
text, in the state file, or in a metric nut-exporter publishes.
"""

from __future__ import annotations

import os
import shlex
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

from fundament_host import (
    CommandFailed,
    atomic_write,
    env,
    journal,
    load_settings,
    parse_metrics,
    tool,
)

DEFAULT_SETTINGS = "/etc/nut/fundament-nut.json"

# `nut` is the tag the runbook sends operators to, and it reaches journald
# through the unit's SyslogIdentifier; this name only groups the lines inside
# the process.
log = journal("nut")

# Every key the renderer writes, with the value that keeps a missing or broken
# settings file harmless: no halt command, and "cannot tell" for the supply.
DEFAULTS = {
    "ups_name": "battery",
    # Absolute, because there is no PATH worth trusting in the process that
    # decides whether to halt a hypervisor - and the bind below refuses a
    # relative one here rather than in the child it would have started.
    "upsc_command": "/usr/bin/upsc",
    "mains_psu": "",
    "halt_command": "",
    "psu_metrics_file": "/var/lib/node_exporter/psu.prom",
    "psu_max_age": 150,
    "halting_file": "/run/nut-decide.halting",
    "state_file": "/run/nut-decide.state",
    "declined_marker": "/var/lib/nut/shutdown-declined",
    "dryrun_marker": "/var/lib/nut/shutdown-dryrun",
    "debounce_seconds": 20,
    "debounce_min_charge": 10,
    "runtime_low": 300,
    "upsc_timeout": 10,
    "halt_timeout": 30,
}


@dataclass
class UpsState:
    """What `upsc` said, or did not."""

    readable: bool = False
    on_battery: bool = False
    low_battery: bool = False
    charge: float | None = None
    runtime: float | None = None


def evaluate(ups: UpsState, read_mains: Callable[[], str]):
    """The decision table. Returns (outcome, mains).

    `read_mains` is called exactly once, on every row, including the ones no
    halt can come out of. It decides nothing there - it is what makes a feed
    lost while the UPS is still `OL` a change somebody sees. With `ignorelb`
    the driver derives LB from charge and runtime regardless of OB, so `OL LB`
    holds for the whole recharge after a cut.
    """
    mains = read_mains()
    if not ups.readable:
        return "blind", mains

    if not ups.on_battery:
        if not ups.low_battery:
            return "healthy", mains
        # OL LB: recharging after a cut, or a battery too weak to reach the
        # threshold. No halt is due and no supply reading could make one due.
        return "exhausted", mains

    if not ups.low_battery:
        return "bridging", mains
    if mains == "ok":
        return "declined", mains
    return "halt", mains


def ups_token(ups: UpsState) -> str:
    """The UPS's discrete state, in the shape the state file records it.

    Only what is discrete: charge and runtime move on every read and would
    make a standing condition log once per timer interval.
    """
    if not ups.readable:
        return "unread"
    return ",".join(["OB" if ups.on_battery else "OL"] + (["LB"] if ups.low_battery else []))


def has_spare_time(ups: UpsState, min_charge: float, runtime_low: float) -> bool:
    """Whether there is reserve to spend on confirming the reading.

    Both floors, because charge is load-blind and runtime is not: 10 % is
    minutes at the measured load and seconds at several times it. An unreadable
    value counts as no reserve, which is the direction that acts.
    """
    if ups.charge is None or ups.runtime is None:
        return False
    return ups.charge > min_charge and ups.runtime > runtime_low


# Each line describes the state this run observed, not a transition into it:
# the gate in `report` re-emits a line whenever any part of the discrete state
# changes, so a line worded as an event would claim one that did not happen.
# The two genuine events - the halt being executed, and a halt condition that
# did not survive the debounce - keep transition wording. No line may assert an
# outcome that depends on a field it merely reports: what such a line predicts
# comes from TRAILERS, keyed on the field it turns on.
MESSAGES = {
    "healthy": "UPS-HEALTHY: online, charge {charge}, mains supply '{psu}' is {mains}.",
    "blind": "UPS-DECIDE-BLIND: upsc returned no state, mains supply '{psu}' is {mains} - nothing can be decided, not halting.",
    "bridging": "UPS-BRIDGING: on battery, charge {charge}, mains supply '{psu}' is {mains} - {trailer}.",
    "declined": "UPS-SHUTDOWN-DECLINED: on battery and LB, but mains supply '{psu}' is {mains} - the UPS circuit failed, not the mains. Not halting.",
    "exhausted": "UPS-PROTECTION-EXHAUSTED: online but LB asserted, charge {charge}, mains supply '{psu}' is {mains} - the battery is recharging or too weak, and one more fault loses this host uncleanly. Not halting.",
    "dryrun": "UPS-SHUTDOWN-DRYRUN: on battery and LB, mains supply '{psu}' is {mains} - an armed host would halt now. Disarmed, not halting.",
    "halt": "UPS-SHUTDOWN-HALT: on battery and LB, mains supply '{psu}' is {mains} - halting with {command}",
    "debounced": "UPS-SHUTDOWN-DEBOUNCED: the halt condition did not survive {delay}s of confirmation. Not halting.",
}

# What a line predicts, where the prediction turns on the supply state the
# line reports. `bridging` is the only outcome whose next step is not yet
# fixed: at LB a lost supply halts and an ok one declines.
TRAILERS = {
    "bridging": {
        "lost": "halting when LB asserts",
        "ok": "will decline at LB while the mains supply holds",
        "unknown": "cannot read the mains supply, halting when LB asserts",
    },
}

# Which outcomes append to which operator-cleared marker file.
MARKERS = {"declined": "declined_marker", "dryrun": "dryrun_marker"}


def trailer_for(outcome: str, mains: str) -> str:
    """An unrecognised supply reading falls back to the `unknown` wording,
    which is the one that promises nothing the state may not deliver."""
    table = TRAILERS.get(outcome)
    if table is None:
        return ""
    return table.get(mains, table["unknown"])


def journal_crit(message: str) -> None:
    """One decision line, at crit, where the runbook looks for it."""
    log.critical(message)


def read_ups_upsc(upsc, ups_name: str) -> UpsState:
    """What `upsc` said, or that it said nothing.

    Every way of not answering is one answer, because a decider that cannot
    read the UPS decides nothing whichever it was. The reason is logged: the
    Result this replaced carried no stderr, so a failed read was silent.
    """
    try:
        values = upsc.key_values(f"{ups_name}@localhost", sep=": ")
    except CommandFailed as unread:
        log.warning("%s", unread)
        return UpsState()
    return ups_state(values)


def ups_state(values: dict) -> UpsState:
    """The UPS state in the variables `upsc` prints. No variable at all is not a
    UPS that is fine: it reads as unread, which is what `blind` is for."""
    if not values:
        return UpsState()
    flags = values.get("ups.status", "").split()

    def number(key):
        try:
            return float(values[key])
        except (KeyError, ValueError):
            return None

    return UpsState(
        readable=True,
        on_battery="OB" in flags,
        low_battery="LB" in flags,
        charge=number("battery.charge"),
        runtime=number("battery.runtime"),
    )


def read_mains_prom(path: str, psu: str, max_age: float, now: float) -> str:
    """ok | lost | unknown, from the psu.prom roles/psu_exporter writes.

    The file rather than the BMC: psu_exporter already reads /dev/ipmi0 as
    root every collector interval, and a second reader buys nothing but a
    second way to hang. Stale, unsuccessful, absent and unparseable all mean
    `unknown`, which is the answer that leans towards halting.

    The parse is fundament_host's, not python3-prometheus-client's: this file runs on
    an interpreter this repo pins, where a distro library is not there to import
    - and a missing import here reads as an unreadable supply, which is the
    direction that halts. A file that cannot be fully read is the whole file's
    failure, which is why the parser is the strict one.

    Metric names are a contract with roles/psu_exporter; tests/unit pins them.
    """
    if not psu:
        return "unknown"
    try:
        with open(path, encoding="utf-8") as handle:
            values = {(sample.name, sample.labels.get("psu")): sample.value
                      for sample in parse_metrics(handle.read())}
    except (OSError, ValueError):
        return "unknown"
    if values.get(("psu_collector_success", None)) != 1:
        return "unknown"
    last_run = values.get(("psu_collector_last_run_seconds", None))
    if last_run is None or now - last_run > max_age:
        return "unknown"
    # Presence first: a supply that will not say it is there reports no feed
    # state worth reading, and psu-ipmi.sh publishes none for it.
    if values.get(("psu_present", psu)) != 1:
        return "unknown"
    ac_ok = values.get(("psu_ac_ok", psu))
    if ac_ok is None:
        return "unknown"
    return "ok" if ac_ok == 1 else "lost"


class Decider:
    """One evaluation, with every outside reader injectable for the tests."""

    def __init__(
        self,
        settings: dict,
        read_ups=None,
        read_mains=None,
        run_halt=None,
        log=journal_crit,
        sleep=time.sleep,
        clock=time.time,
    ):
        self.s = settings
        self.log = log
        self.sleep = sleep
        self.clock = clock
        # Bound here, not per call: the binary and the deadline are properties
        # of the tool, and a relative one is refused while the host is still up.
        self._upsc = tool(self.s["upsc_command"], timeout=float(self.s["upsc_timeout"]))
        self._halt = self._halt_tool()
        self._read_ups = read_ups or (lambda: read_ups_upsc(self._upsc, self.s["ups_name"]))
        self._read_mains = read_mains or (
            lambda: read_mains_prom(
                self.s["psu_metrics_file"],
                str(self.s["mains_psu"]),
                float(self.s["psu_max_age"]),
                self.clock(),
            )
        )
        self._run_halt = run_halt or self._exec_halt

    def _halt_tool(self):
        """(tool, arguments) for the halt command, or (None, []).

        Bound at load time, not when a halt is due: the difference between
        learning that the command is unusable now and learning it while the
        mains are gone is the host. A disarmed host has nothing to check.
        """
        command = str(self.s["halt_command"]).strip()
        if not command:
            return None, []
        try:
            words = shlex.split(command)
            return tool(words[0], timeout=float(self.s["halt_timeout"])), words[1:]
        except (IndexError, ValueError, CommandFailed) as unusable:
            self.log(f"UPS-SHUTDOWN-UNUSABLE: {command} is not a command that could "
                     f"halt this host ({unusable}). Nothing would halt it.")
            return None, []

    # -- state and markers ------------------------------------------------

    def last_state(self) -> tuple:
        """The discrete state the previous run left, or empty strings.

        Field 0 and 1 are a contract with nut-exporter.py: outcome, then the
        run time behind `nut_decide_last_run_seconds`. A file written before
        field 3 existed reads as an empty token, so the first run after an
        upgrade logs once.
        """
        try:
            with open(self.s["state_file"], encoding="utf-8") as handle:
                fields = handle.read().split()
            fields += [""] * (4 - len(fields))
            return fields[0], fields[2], fields[3]
        except (OSError, IndexError):
            return "", "", ""

    def publish(self, outcome: str, mains: str, ups: UpsState) -> tuple:
        """Record the discrete state; return the one it replaced.

        Written on every run, so its mtime is the decider's liveness stamp,
        while the returned predecessor gates everything that logs or marks: at
        one run per timer interval a standing condition would otherwise fill
        both the journal and the marker files.
        """
        before = self.last_state()
        try:
            atomic_write(self.s["state_file"],
                         f"{outcome} {int(self.clock())} {mains} {ups_token(ups)}\n")
        except OSError as unwritten:
            # Not raised, for the same reason `claim_halt` fails open: an
            # unwritable /run must not stand between us and a halt. But it was
            # silent, and this file's mtime is the only liveness the exporter
            # has - nut_decide_last_run_seconds comes from it.
            log.warning("state file %s not written: %s", self.s["state_file"], unwritten)
        return before

    def mark(self, outcome: str, mains: str) -> None:
        path = self.s[MARKERS[outcome]]
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.clock()))
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(f"{stamp} {outcome} mains-psu={self.s['mains_psu']} state={mains}\n")
            os.chmod(path, 0o644)
        except OSError as unwritten:
            # An append, so not atomic_write's business. Reported rather than
            # swallowed: the marker is what an operator clears by hand, and one
            # that was never written is a declined halt nobody hears about.
            log.warning("marker %s not appended: %s", path, unwritten)

    def emit(self, outcome: str, mains: str, ups: UpsState, **fmt) -> None:
        """The only place a decision reaches the journal.

        One line at crit under the tag the unit carries, and everything a
        reader needs is in the text: the decision is the leading token, the
        supply index and its state are interpolated, and the charge is the
        trajectory of a discharge. What the journal fields also carried -
        battery.runtime - is in nut_battery_runtime_seconds, which the
        collector publishes every fast interval.
        """
        self.log(
            MESSAGES[outcome].format(
                psu=self.s["mains_psu"],
                mains=mains,
                charge="?" if ups.charge is None else f"{ups.charge:g}%",
                command=self.s["halt_command"],
                trailer=trailer_for(outcome, mains),
                **fmt,
            )
        )

    def report(self, outcome: str, mains: str, ups: UpsState) -> None:
        """Record the state, and log it only when it changed.

        Two gates, because the two records answer different questions. The
        journal answers "what is true now", so every discrete state it reports
        is compared: under one `bridging` outcome, `lost` and `ok` predict
        opposite behaviour once `LB` asserts, so a supply that comes back has
        to log. The markers answer "did this outcome ever occur", so they key
        on the outcome alone and a supply flap under a standing outcome
        appends nothing. `emit` stays outside both: the halt and a swallowed
        debounce are events and always log.

        On battery the suppression lifts: the repeated line carries the charge,
        and that trajectory is the record of the discharge. `OL LB`, the
        hours-long recharge afterwards, is not on battery and stays at one
        line.
        """
        before = self.publish(outcome, mains, ups)
        if not ups.on_battery and before == (outcome, mains, ups_token(ups)):
            return
        self.emit(outcome, mains, ups)
        if outcome in MARKERS and before[0] != outcome:
            self.mark(outcome, mains)

    # -- guards -----------------------------------------------------------

    def halt_in_progress(self) -> bool:
        return os.path.exists(self.s["halting_file"])

    def claim_halt(self) -> bool:
        """O_EXCL: the file is created by exactly one caller, or by none."""
        try:
            fd = os.open(self.s["halting_file"], os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return False
        except OSError:
            return True  # /run unwritable must not stand between us and a halt
        os.write(fd, f"{int(self.clock())}\n".encode())
        os.close(fd)
        return True

    def release_halt(self) -> None:
        """Undo the claim when the halt never started.

        Without this one `shutdown` that times out or fails disarms the host
        for the rest of its uptime: every later run sees the sentinel and
        returns before the halt and the state file. A retry that duplicates an
        already-running shutdown is harmless; a host that has stopped trying
        is not.
        """
        try:
            os.unlink(self.s["halting_file"])
        except OSError:
            pass

    # -- the run ----------------------------------------------------------

    def run(self) -> str:
        ups = self._read_ups()
        outcome, mains = evaluate(ups, self._read_mains)
        if outcome != "halt":
            self.report(outcome, mains, ups)
            return outcome

        if self.halt_in_progress():
            self.publish("halting", mains, ups)
            return "halting"

        return self._decide_halt(ups, mains)

    def _decide_halt(self, ups: UpsState, mains: str) -> str:
        delay = float(self.s["debounce_seconds"])
        if delay > 0 and has_spare_time(
            ups, float(self.s["debounce_min_charge"]), float(self.s["runtime_low"])
        ):
            self.sleep(delay)
            ups = self._read_ups()
            outcome, mains = evaluate(ups, self._read_mains)
            if outcome != "halt":
                self.emit("debounced", mains, ups, delay=f"{delay:g}")
                self.report(outcome, mains, ups)
                return "debounced"

        if not str(self.s["halt_command"]).strip():
            self.report("dryrun", mains, ups)
            return "dryrun"

        if not self.claim_halt():
            self.publish("halting", mains, ups)
            return "halting"
        self.publish("halt", mains, ups)
        self.emit("halt", mains, ups)
        if not self._run_halt(str(self.s["halt_command"])):
            self.release_halt()
            self.publish("halt-failed", mains, ups)
            return "halt-failed"
        return "halt"

    def _exec_halt(self, command: str) -> bool:
        halt, arguments = self._halt
        if halt is None:   # unusable, and _halt_tool has already said so
            return False
        result = halt.run(*arguments)
        if result.ok:
            return True
        # CommandFailed renders why a command failed the one way this product
        # spells it, with the stderr the old line dropped.
        self.log("UPS-SHUTDOWN-FAILED: %s. Retrying on the next trigger."
                 % CommandFailed([halt.binary, *arguments], result=result,
                                 timeout=halt.timeout))
        return False


def main(settings: str = "") -> int:
    """The timer passes nothing: the unit names the settings file in
    NUT_SETTINGS, and the parameter is there so a test can hand over its own."""
    try:
        Decider(load_settings(settings or env("NUT_SETTINGS", DEFAULT_SETTINGS),
                              DEFAULTS)).run()
    except Exception as exc:  # noqa: BLE001 - the traceback still propagates
        try:
            journal_crit(f"UPS-DECIDE-CRASHED: {type(exc).__name__}: {exc}. Nothing was decided.")
        except Exception:  # noqa: BLE001 - logging must not mask the failure
            pass
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))

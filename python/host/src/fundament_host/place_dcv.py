"""The `dcv` adapter of procession's place (its SPEC 7 and 10): the manager's part of the seat
protocol (fundament.workstation.dcv_server), unchanged. place runs it once per question, the
verb as the last argument; answers and exit codes are the contract's, read and written through
the binding p_ermit, which only the service's environment holds.

A seat's state is read from its metrics, never from a shell on it. A seat is reached with the
system's ssh, so the host's ssh_config and known hosts apply."""

from __future__ import annotations

import json
import shlex
import sys
import urllib.parse
from datetime import UTC, datetime
from typing import Any

from .http import http_request
from .process import run

# The claim helper restarts the display manager and waits for a desktop; place's limit for the
# call lies above.
SSH_TIMEOUT = 100
# place waits 5 s for a status.
METRICS_TIMEOUT = 4
UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400}

_NOTHING = {"type": "object", "properties": {}, "additionalProperties": False}
_STRINGS = {"type": "array", "items": {"type": "string"}}


def _rating(exposure: str, damage: str, disruption: str) -> dict[str, str]:
    return {"exposure": exposure, "damage": damage, "disruption": disruption}


DESCRIPTION: dict[str, Any] = {
    "schema_version": 1,
    "capability": "dcv",
    "settings": {"type": "object",
                 "properties": {"host": {"type": "string",
                                         "pattern": "^[A-Za-z0-9][A-Za-z0-9.-]*$"},
                                "sessions": _STRINGS, "accounts": _STRINGS},
                 "required": ["host"], "additionalProperties": False},
    "status": [
        {"name": "desktop", "title": "Desktop running", "type": "bool"},
        {"name": "session_owner", "title": "Desktop of", "type": "text"},
        {"name": "token_expires", "title": "Link valid until", "type": "timestamp"},
        {"name": "seat_holder", "title": "Seat held on host by", "type": "text"},
    ],
    "actions": [
        {"name": "start", "title": "Start desktop", "requires": "holder-or-sharee",
         "params": {"type": "object",
                    "properties": {"session": {"type": "string"}, "as": {"type": "string"}},
                    "required": ["as"], "additionalProperties": False},
         "choices": {"session": [{"from": "settings", "pointer": "/sessions"}],
                     "as": [{"from": "holder"}, {"from": "settings", "pointer": "/accounts"}]},
         "params_order": ["as", "session"], "result": "none",
         "rating": _rating("internal", "recoverable", "brief")},
        {"name": "connect", "title": "Connect (new link)", "requires": "holder-or-sharee",
         "params": _NOTHING, "result": "secret-url",
         "rating": _rating("secret", "none", "none")},
        {"name": "stop", "title": "Stop desktop", "requires": "holder",
         "params": _NOTHING, "result": "none",
         "confirm": "The desktop ends and unsaved work is lost. The reservation stays.",
         "rating": _rating("internal", "lasting", "brief")},
    ],
    # The changes that can end a login's hold on a seat.
    "events": ["released", "handed-over"],
}


class Refused(Exception):
    """The action is not done, and the message says why to who asked (exit 1)."""


class Unreachable(Exception):
    """The seat or the metrics server cannot be asked now (exit 2)."""


def seconds(duration: str) -> int:
    """place's duration spelling (digits and one of s, m, h, d) as the helper takes it."""
    return int(duration[:-1]) * UNITS[duration[-1]]


def concerned(reservations: list[dict], caller: str) -> dict | None:
    """The reservation an action concerns, by the rule of the contract."""
    own = [r for r in reservations if r["holder"] == caller]
    shared = [r for r in reservations
              if any(s["login"] == caller for s in r["shared_with"])]
    found = own or shared or (reservations if len(reservations) == 1 else [])
    return found[0] if found else None


def claim(config: dict, reservation: dict, account: str, session: str = "") -> list[str]:
    """The server claim helper's command line, as a seat manager's."""
    argv = ["sudo", "-n", config["claim_helper"], "--user", account,
            "--duration", str(seconds(config["token_ttl"])),
            "--email", reservation["holder_mail"], "--name", reservation["holder_name"]]
    sharees = [s["mail"] for s in reservation["shared_with"] if s["mail"]]
    if sharees:
        argv += ["--shared-with", ",".join(sharees)]
    if session:
        argv += ["--session", session]
    return argv


def release(config: dict) -> list[str]:
    return ["sudo", "-n", config["release_helper"]]


def on_seat(config: dict, host: str, argv: list[str]) -> str:
    """Run one helper on the seat; its stdout. ssh's own 255 is the seat not reached."""
    done = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                "-l", config["ssh_user"], "--", host, shlex.join(argv)], timeout=SSH_TIMEOUT)
    said = (done.stderr.strip().splitlines() or ["no reason given"])[-1]
    if not done.started or done.timed_out or done.returncode == 255:
        raise Unreachable(f"{host}: {'no answer in time' if done.timed_out else said}")
    if done.returncode != 0:
        raise Refused(f"{host}: {said}")
    return done.stdout


def metrics(config: dict, resource: str) -> dict[str, Any]:
    """The seat as its exporter last reported it: `holder` (the seat record's user, or ""),
    `expires` (its token's, epoch seconds, 0 without) and `sessions` (their owners, the
    console's first). A host with no series is not reported as free."""
    names = [config[k] for k in ("reservation_metric", "expiry_metric", "session_metric")]
    query = f'{{__name__=~"{"|".join(names)}",instance="{resource}"}}'
    url = (f"{config['prometheus_url'].rstrip('/')}/api/v1/query?"
           + urllib.parse.urlencode({"query": query}))
    answer = http_request(url, timeout=METRICS_TIMEOUT)
    if not answer.ok:
        raise Unreachable(f"the metrics server: {answer.error or answer.status}")
    series = answer.json()["data"]["result"]
    found: dict[str, list[tuple[dict, float]]] = {name: [] for name in names}
    for one in series:
        found[one["metric"]["__name__"]].append((one["metric"], float(one["value"][1])))
    held, expiry, sessions = (found[name] for name in names)
    if not held:
        raise Unreachable(f"no seat metrics of {resource}")
    ordered = sorted((labels for labels, value in sessions if value),
                     key=lambda labels: labels.get("type") != "console")
    return {"holder": next((labels.get("user", "") for labels, value in held if value), ""),
            "expires": int(max((value for _, value in expiry), default=0)),
            "sessions": [labels.get("owner", "") for labels in ordered]}


def named(reservations: list[dict] | None) -> set[str]:
    """Every login the reservations name, in any role. A hand-over keeps the identifier, so
    `applied` can hold one twice, with two holders: nothing here is keyed by it."""
    return {login for r in reservations or []
            for login in (r["holder"], *(s["login"] for s in r["shared_with"]), *r["logins"])}


def ended(holder: str, reservations: list[dict], applied: list[dict] | None) -> bool:
    """Whether the seat's holder is a login the register had and has no longer: the only seat
    the adapter releases unasked."""
    return holder in named(applied) - named(reservations)


def status(seat: dict, reservations: list[dict],
           applied: list[dict] | None) -> dict[str, Any]:
    """The contract's status answer of a seat as `metrics` read it. A holder on the host whom
    the register ended differs; one it names in neither state is drift."""
    holder, sessions = seat["holder"], seat["sessions"]
    left = ended(holder, reservations, applied)
    drift = bool(holder) and not left and holder not in named(reservations)
    expires = (datetime.fromtimestamp(seat["expires"], UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
               if holder and seat["expires"] else None)
    return {"fields": {"desktop": bool(sessions),
                       "session_owner": sessions[0] if sessions else "",
                       "token_expires": expires, "seat_holder": holder},
            "in_use": bool(sessions),
            "foreign_holder": holder if drift else None,
            "differs": f"seat still held by {holder}, whom no reservation names any more"
                       if left else None}


def reconcile(config: dict, resource: dict, reservations: list[dict],
              applied: list[dict] | None) -> None:
    """Make the seat follow the register, by the metrics as `status` reads it. A new holder
    starts their own desktop; drift is a person's to decide."""
    if ended(metrics(config, resource["id"])["holder"], reservations, applied):
        on_seat(config, resource["settings"]["host"], release(config))


def desktop_account(reservation: dict, holder_on_seat: str) -> str:
    """Whose desktop a new link opens. The seat's own record says; where it names none of the
    reservation's accounts (not scraped yet), the first account the holder uses, else the
    holder. The helper refuses a claim past another's seat either way."""
    accounts = (reservation["holder"], *reservation["logins"])
    if holder_on_seat in accounts:
        return holder_on_seat
    return reservation["logins"][0] if reservation["logins"] else reservation["holder"]


def link(config: dict, claimed: str) -> str:
    """The viewer's URL of a claim helper's answer."""
    said = json.loads(claimed)
    token = urllib.parse.quote(str(said["token"]), safe="")
    return f"https://{said['host']}:{int(config['port'])}/?authToken={token}#console"


def act(config: dict, resource: dict, reservations: list[dict], action: str, params: dict,
        caller: str) -> dict[str, Any]:
    host = resource["settings"]["host"]
    if action == "stop":
        on_seat(config, host, release(config))
        return {"result": None}
    reservation = concerned(reservations, caller)
    if reservation is None:
        raise Refused("no reservation of this resource is yours or shared with you")
    if action == "start":
        account = params["as"]
        on_seat(config, host, claim(config, reservation, account, params.get("session", "")))
        done: dict[str, Any] = {"result": None}
        if account != reservation["holder"]:
            done["reservation_logins"] = [account]
        return done
    if action == "connect":
        try:
            seen = metrics(config, resource["id"])["holder"]
        except Unreachable:
            seen = ""  # the seat itself decides
        account = desktop_account(reservation, seen)
        return {"result": link(config, on_seat(config, host, claim(config, reservation, account)))}
    raise Refused("no such action")


def main(argv: list[str] | None = None) -> None:
    import p_ermit
    from p_ermit import adapter, text

    argv = sys.argv if argv is None else argv
    if argv[1:] == ["check"]:
        return  # the environment's self-test: the binding loads on this host
    call = adapter.read_call(argv, sys.stdin)
    if call.verb == "describe":
        adapter.answer(DESCRIPTION)
    try:
        if call.verb == "status":
            seen = metrics(call.config, call.resource["id"])
            # Text from a host is escaped by the adapter before it answers.
            seen["holder"] = text.escape(seen["holder"]).text
            seen["sessions"] = [text.escape(owner).text for owner in seen["sessions"]]
            adapter.answer(status(seen, call.reservations, call.applied))
        if call.verb == "reconcile":
            reconcile(call.config, call.resource, call.reservations, call.applied)
            adapter.answer({})
        if call.verb == "act":
            try:
                adapter.check_params(DESCRIPTION, call)
            except p_ermit.Error as refused:
                raise Refused(str(refused)) from None
            adapter.answer(act(call.config, call.resource, call.reservations, call.action,
                               call.params, call.caller["login"]))
        raise Refused(f"the verb {call.verb} is not served")
    except Refused as refused:
        adapter.refuse(text.escape(str(refused)).text)
    except Unreachable as away:
        adapter.unreachable(text.escape(str(away)).text)


if __name__ == "__main__":
    main()

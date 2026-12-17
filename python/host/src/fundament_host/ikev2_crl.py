"""The online signer's revocation list on a Linux IKEv2 responder, and the responder's right to
run (`fundament.network.ikev2_responder`).

A responder without a current list does not run. strongSwan takes a client's certificate while it
holds no list at all, so the daemon is kept down rather than trusted to refuse; down, the host's
way in (`wg_fallback_ssh`) opens public SSH. A list is current when the daemon would use it (the
signer's authority key identifier and signature) and its next update lies ahead.

- `fundament-ikev2-crl gate` is the unit's `ExecCondition`: exit 0 with a current list, 1 without,
  so systemd leaves the unit inactive at a boot, an upgrade or a start by hand.
- `fundament-ikev2-crl refresh` (the converge, `fundament ca revoke` and a timer) fetches the
  list from the signer under the VPN CA, places it where the daemon would use it, loads it, and
  starts or stops the unit to match. `--mode check` fetches and judges, and changes nothing;
  there `--signer -` reads the signer's certificate from stdin and judges against it, for a check
  run whose converge would place a new certificate before this program runs.
  It prints one JSON object on stdout and exits non-zero where no good list arrived or a step
  failed.

The parsing and the signature check are openssl's. The signer's name is resolved by whatever
resolves names on the host.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

from .certs import _openssl_time, fetch_crl
from .files import atomic_write
from .locks import lock
from .process import Result, run
from .settings import load_settings

SETTINGS = "/etc/fundament/ikev2-crl.json"

# Every key the role renders. The defaults of what the site states are empty: without the file
# nothing is fetched and no list counts as current.
SCHEMA = {
    "url": (str, ""),
    "root": (str, ""),
    "signer": (str, ""),
    "crl": (str, ""),
    "unit": (str, "strongswan"),
    "timeout": (int, 30),
    "openssl": (str, "/usr/bin/openssl"),
    "systemctl": (str, "/usr/bin/systemctl"),
    "swanctl": (str, "/usr/sbin/swanctl"),
    # What the running daemon was last told to load; on /run, so a boot forgets it.
    "loaded": (str, "/run/fundament-ikev2-crl.loaded"),
    "lock": (str, "/run/fundament-ikev2-crl.lock"),
}

_AKI = "X509v3 Authority Key Identifier:"
_SKI = "X509v3 Subject Key Identifier:"


def _after(text: str, heading: str) -> str:
    """The line under an extension's heading in openssl's text, without its `keyid:`."""
    lines = iter(text.splitlines())
    for line in lines:
        if line.strip().startswith(heading):
            return next(lines, "").strip().removeprefix("keyid:").upper()
    return ""


class Responder:
    def __init__(self, settings: dict, clock=time.time):
        self.s = settings
        self.clock = clock

    def _run(self, binary: str, *args: str) -> Result:
        return run([self.s[binary], *args], timeout=float(self.s["timeout"]))

    def refusal(self, path: str) -> str:
        """Why the list at `path` is not current, or "". The same answers as the converge's
        filter `vpn_crl_refusal` gives for the appliance."""
        if not path or not Path(path).is_file():
            return "no revocation list is held"
        text = self._run("openssl", "crl", "-in", path, "-noout", "-text")
        if not text.ok:
            return "is no PEM CRL"
        signer = self._run("openssl", "x509", "-in", self.s["signer"], "-noout", "-ext",
                           "subjectKeyIdentifier")
        wanted = _after(signer.stdout, _SKI) if signer.ok else ""
        if not wanted:
            return ("cannot be checked: the online signer's certificate is not held, or has no "
                    "subject key identifier")
        named = _after(text.stdout, _AKI)
        if not named:
            return ("carries no authority key identifier: strongSwan matches a list to its "
                    "authority by it, so the daemon would ignore the list")
        if named != wanted:
            return ("names another authority key identifier than the online signer's: "
                    "strongSwan would ignore it")
        if not self._run("openssl", "crl", "-in", path, "-noout", "-CAfile", self.s["signer"],
                         "-no-CApath", "-no-CAstore").ok:
            return "is not signed by the online signer's key: strongSwan would ignore it"
        until = self.next_update(path)
        if until is None:
            return "names no next update"
        if until <= self.clock():
            return (f"lapsed on {time.strftime('%Y-%m-%d %H:%M', time.gmtime(until))} UTC: a "
                    "list past its next update names nothing")
        return ""

    def next_update(self, path: str) -> float | None:
        answer = self._run("openssl", "crl", "-in", path, "-noout", "-nextupdate")
        return _openssl_time(answer.stdout, "nextUpdate") if answer.ok else None

    def _fetch(self) -> tuple[str, str]:
        if not self.s["url"]:
            return "", "no signer is stated"
        try:
            return fetch_crl(self.s["url"], self.s["root"])
        except OSError as unread:  # the root that is the fetch's only trust is not readable
            return "", f"no CRL from {self.s['url']}: {self.s['root']}: {unread}"

    def _state(self) -> str:
        return self._run("systemctl", "is-active", self.s["unit"]).stdout.strip()

    def refresh(self, dry_run: bool = False) -> dict:
        """Fetch, place, then bring the unit into line with the list held. In a dry run the
        answer says what a real one would do."""
        said = {"fetched": False, "why": "", "refused": "", "changed": False, "current": False,
                "held": "", "next_update": "", "running": False, "started": False,
                "stopped": False, "error": ""}
        body, said["why"] = self._fetch()
        said["fetched"] = bool(body)
        held = Path(self.s["crl"])
        # The list the unit's state is judged by: the one held, or in a dry run the new one.
        judged = self.s["crl"]
        with tempfile.TemporaryDirectory() as scratch:
            if body:
                new = Path(scratch) / "crl.pem"
                text = body.strip() + "\n"
                new.write_text(text)
                said["refused"] = self.refusal(str(new))
                if not said["refused"] and (not held.is_file() or held.read_text() != text):
                    said["changed"] = True
                    if dry_run:
                        judged = str(new)
                    else:
                        atomic_write(str(held), text, mode=0o644)
            said["held"] = self.refusal(judged)
            said["current"] = not said["held"]
            if said["current"]:
                said["next_update"] = time.strftime(
                    "%Y-%m-%dT%H:%MZ", time.gmtime(self.next_update(judged)))
        self._follow(said, dry_run)
        return said

    def _follow(self, said: dict, dry_run: bool) -> None:
        """A current list: the running daemon loads it, a stopped unit that is enabled starts.
        None: the unit stops, which ends its tunnels."""
        unit = self.s["unit"]
        state = self._state()
        active = state == "active"
        if not said["current"]:
            # A unit on its way up or restarting is stopped like one that runs.
            said["stopped"] = state not in ("inactive", "failed", "")
            if said["stopped"] and not dry_run:
                self._step(said, "systemctl", "stop", unit)
            said["running"] = bool(said["error"])
            return
        digest = hashlib.sha256(Path(self.s["crl"]).read_bytes()).hexdigest() \
            if Path(self.s["crl"]).is_file() else ""
        marker = Path(self.s["loaded"])
        if active:
            said["running"] = True
            if not dry_run and (not marker.is_file() or marker.read_text() != digest):
                # --clear: a list that replaces an older one must not leave the older one loaded.
                if self._step(said, "swanctl", "--load-creds", "--clear", "--noprompt"):
                    atomic_write(str(marker), digest, mode=0o644)
            return
        # A unit someone disabled stays down: that is how the responder is held off by hand.
        if not self._run("systemctl", "is-enabled", unit).ok:
            return
        said["started"] = said["running"] = True
        if not dry_run:
            if self._step(said, "systemctl", "start", unit) and self._state() == "active":
                # The unit's own ExecStartPost loaded what is on disk.
                atomic_write(str(marker), digest, mode=0o644)
            else:
                said["started"] = said["running"] = False
                said["error"] = said["error"] or f"{unit} did not start; read journalctl -u {unit}"

    def _step(self, said: dict, binary: str, *args: str) -> bool:
        answer = self._run(binary, *args)
        if not answer.ok:
            said["error"] = f"{binary} {' '.join(args)}: {answer.stderr.strip()}"
        return answer.ok


def _told(said: dict, url: str) -> str:
    """The journal's line: what the operator reads when a step of a first run waits."""
    lines = []
    if not said["fetched"]:
        lines.append(said["why"])
    if said["refused"]:
        lines.append(f"the CRL of {url} {said['refused']}")
    if not said["current"]:
        lines.append(f"the responder admits nobody: {said['held']}")
    else:
        lines.append(f"the list held is current until {said['next_update']}")
    lines += [text for key, text in (("changed", "a new list"), ("started", "responder started"),
                                     ("stopped", "responder stopped")) if said[key]]
    if said["error"]:
        lines.append(said["error"])
    return "; ".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-ikev2-crl")
    parser.add_argument("--settings", default=SETTINGS)
    parser.add_argument("command", choices=["gate", "refresh"])
    parser.add_argument("--mode", choices=["apply", "check"], default="apply",
                        help="check: fetch and judge, change nothing")
    parser.add_argument("--signer", choices=["-"],
                        help="check only: the signer's certificate to judge by is on stdin")
    args = parser.parse_args(argv)
    if args.signer and (args.mode != "check" or args.command != "refresh"):
        parser.error("--signer - belongs to `refresh --mode check`: a real run judges by the "
                     "certificate the host holds")
    settings = load_settings(args.settings, SCHEMA)
    responder = Responder(settings)
    if args.command == "gate":
        why = responder.refusal(settings["crl"])
        if why:
            print(f"no current revocation list, {settings['unit']} does not start: {why}",
                  file=sys.stderr, flush=True)
        return 1 if why else 0
    # The timer, a converge and a revocation may meet; the gate takes no lock, since a refresh
    # that starts the unit holds it while systemd runs the gate.
    with contextlib.ExitStack() as stack, lock(settings["lock"], wait_sec=4 * settings["timeout"]):
        if args.signer:
            scratch = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            (scratch / "signer.pem").write_text(sys.stdin.read())
            settings["signer"] = str(scratch / "signer.pem")
        said = responder.refresh(dry_run=args.mode == "check")
    print(_told(said, settings["url"]), file=sys.stderr, flush=True)
    print(json.dumps(said))
    return 0 if said["fetched"] and not said["refused"] and not said["error"] else 1


if __name__ == "__main__":
    sys.exit(main())

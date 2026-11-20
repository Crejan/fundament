"""fundament-cert-receive: install a pushed certificate where the host's servers read it.

The forced command of the `cert-push` account, run as root through its one sudo grant. The
issuer sends `{"key": <PEM>, "fullchain": <PEM>}` on stdin. The pair is checked with
`openssl` before anything is written: the key is the certificate's, the certificate is valid
now and names every name the settings list, so a wrong or stale push never replaces a
working pair. Each place (key file, chain file) is written only where it differs, then the
reload units are reloaded. stdout says `installed` or `unchanged`, the caller's verdict.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from .files import atomic_write
from .log import journal
from .process import run
from .settings import SettingsError, load_settings

SETTINGS = "/etc/fundament/cert-receive.json"
SCHEMA: dict[str, Any] = {"names": list, "places": list, "reload": (list, [])}
LIMIT = 256 << 10  # a key and a chain are a few KiB; more is no certificate push
TIMEOUT = 30

log = journal("fundament-cert-receive")


class Refused(Exception):
    """The push is not installed; the pair in place stays."""


def _openssl(args: list[str], pem: str) -> str:
    result = run(["openssl", *args], timeout=TIMEOUT, input=pem)
    if not result.ok:
        raise Refused(f"openssl {args[0]}: {result.stderr.strip() or 'failed'}")
    return result.stdout


def check(key: str, chain: str, names: list[str]) -> None:
    """The key is the leaf's, the leaf is valid now and carries every name."""
    if "PRIVATE KEY-----" not in key or "BEGIN CERTIFICATE" not in chain:
        raise Refused("the push holds no PEM key or no PEM certificate")
    if _openssl(["pkey", "-pubout"], key) != _openssl(["x509", "-noout", "-pubkey"], chain):
        raise Refused("the key is not the certificate's")
    if run(["openssl", "x509", "-noout", "-checkend", "0"], timeout=TIMEOUT,
           input=chain).returncode != 0:
        raise Refused("the certificate has expired")
    # -text, not -ext: every OpenSSL and LibreSSL prints the extension the same way.
    text = _openssl(["x509", "-noout", "-text"], chain).splitlines()
    at = next((n for n, line in enumerate(text) if "Subject Alternative Name" in line), None)
    sans = text[at + 1] if at is not None and at + 1 < len(text) else ""
    held = {part.strip()[len("DNS:"):] for part in sans.split(",")
            if part.strip().startswith("DNS:")}
    missing = [n for n in names if n not in held]
    if missing:
        raise Refused(f"the certificate does not name {', '.join(missing)}")


def _current(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def install(settings: dict[str, Any], key: str, chain: str) -> bool:
    """Write every place that differs; True when one did."""
    changed = False
    for place in settings["places"]:
        for path, data, mode in ((place["chain"], chain, 0o644), (place["key"], key, 0o600)):
            if _current(path) != data:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                atomic_write(path, data, mode=mode)
                log.info("installed %s", path)
                changed = True
    return changed


def reload(units: list[str]) -> None:
    for unit in units:
        result = run(["systemctl", "reload-or-restart", unit], timeout=TIMEOUT)
        if not result.ok:
            raise Refused(f"{unit}: reload failed: {result.stderr.strip() or 'no output'}")


def main() -> int:
    try:
        settings = load_settings(SETTINGS, SCHEMA)
        raw = sys.stdin.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise Refused(f"the push is larger than {LIMIT} bytes")
        try:
            push = json.loads(raw)
        except ValueError as exc:
            raise Refused(f"the push is no JSON: {exc}") from None
        if not isinstance(push, dict) or not all(
                isinstance(push.get(k), str) for k in ("key", "fullchain")):
            raise Refused("the push is {key, fullchain}, two PEM strings")
        check(push["key"], push["fullchain"], settings["names"])
        changed = install(settings, push["key"], push["fullchain"])
        if changed:
            reload(settings["reload"])
    except (Refused, SettingsError) as exc:
        log.error("%s", exc)
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print("installed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())

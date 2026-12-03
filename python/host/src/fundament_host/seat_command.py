"""fundament-seat-command: the forced command of a seat manager's restricted key. The manager
sends the seat protocol's own command line; it runs where that is one of the two server helpers
through `sudo -n`, and nothing else does. No shell reads it."""

from __future__ import annotations

import os
import shlex
import sys

# Where fundament.workstation.dcv_server installs them; the manager's grant names the same two.
HELPERS = ("/usr/local/sbin/_fundament-server-claim-helper",
           "/usr/local/sbin/_fundament-server-release-helper")
SUDO = "/usr/bin/sudo"


def allowed(command: str) -> list[str]:
    """The argv `command` stands for, or ValueError."""
    words = shlex.split(command)
    if words[:2] != ["sudo", "-n"] or len(words) < 3 or words[2] not in HELPERS:
        raise ValueError("this key runs the seat's server helpers only")
    return [SUDO, *words[1:]]


def main() -> None:
    try:
        argv = allowed(os.environ.get("SSH_ORIGINAL_COMMAND", ""))
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    os.execv(argv[0], argv)

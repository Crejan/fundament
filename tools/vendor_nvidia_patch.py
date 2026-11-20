#!/usr/bin/env python3
"""The upstream NVENC and FBC session limit patch scripts nvidia_desktop ships, pinned to one
commit of their repository (`make vendor/nvidia-patch [COMMIT=<sha>]`).

    vendor_nvidia_patch.py             report the newest upstream commit and the pinned one
    vendor_nvidia_patch.py --commit C  fetch both scripts at C, show the diff, write them and
                                       the pin

The pin is the role's `files/nvidia-patch.lock.json`: repository, full commit, sha256 of each
script. A test holds the scripts to their digests, so a hand edit fails `make check`. Nothing
is written unless both scripts arrived; offline, it says so and changes nothing. Network:
api.github.com (the commit) and raw.githubusercontent.com (the scripts); urllib honours the
proxy variables.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ROLE = ROOT / "collections/ansible_collections/fundament/workstation/roles/nvidia_desktop"
PIN = ROLE / "files" / "nvidia-patch.lock.json"
TIMEOUT = 30


def fetch(url: str, accept: str | None = None) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": accept} if accept else {})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return response.read()


def resolve(repository: str, ref: str) -> str:
    """The full commit a ref or abbreviated commit names; the API answers it bare."""
    url = f"https://api.github.com/repos/{repository}/commits/{ref}"
    return fetch(url, "application/vnd.github.sha").decode().strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--commit", help="the upstream commit to pin")
    args = parser.parse_args()
    pin = json.loads(PIN.read_text())
    repository = pin["repository"]
    try:
        if not args.commit:
            newest = resolve(repository, "HEAD")
            state = "the pin" if newest == pin["commit"] else "newer than the pin"
            print(f"{repository}: newest commit {newest} ({state})")
            print(f"pinned: {pin['commit']}")
            if newest != pin["commit"]:
                print(f"update: make vendor/nvidia-patch COMMIT={newest}")
            return 0
        commit = resolve(repository, args.commit)
        fetched = {name: fetch(f"https://raw.githubusercontent.com/{repository}/{commit}/{name}")
                   for name in pin["files"]}
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        print(f"{repository} unreachable ({error}); nothing changed", file=sys.stderr)
        return 1

    for name, data in fetched.items():
        old = (ROLE / "files" / name).read_text().splitlines(keepends=True)
        new = data.decode().splitlines(keepends=True)
        diff = difflib.unified_diff(old, new, f"a/{name}", f"b/{name}@{commit[:12]}")
        sys.stdout.writelines(diff)
    for name, data in fetched.items():
        (ROLE / "files" / name).write_bytes(data)
    pin = {"repository": repository, "commit": commit,
           "files": {name: hashlib.sha256(data).hexdigest() for name, data in fetched.items()}}
    PIN.write_text(json.dumps(pin, indent=2) + "\n")
    print(f"pinned {repository} at {commit}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

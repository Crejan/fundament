#!/usr/bin/env python3
"""Install a published release of the product on a controller (doc/operate/install-release.md).

    python3 tools/probe/install_release.py --release 0.8.0 --checksum <sha256 of SHA256SUMS> \\
        --source <the release download address>

The release's wheels are published beside a SHA256SUMS; the anchor is the checksum of that one
file, which the site pins (`release_sha256` in site.yml) and which reached the site from the
operator's own build, never from a download. This script trusts nothing it downloads without
it, in this order, and stops at the first difference:

  1. SHA256SUMS is fetched and its sha256 is the pinned one
  2. it names exactly the release's own files (the five wheels of the version, constraints.txt
     and python-version) and nothing else, each once, each with a well-formed digest
  3. each named file is fetched into a directory of this run and has its digest
  4. the interpreter the release was built on (`python-version`) is on this machine
  5. `uv tool install` from those local files only: the product's own distributions by path, the
     public packages at the versions of constraints.txt
  6. a record beside the tool says which release it was installed from, which `fundament
     --version` prints (`published wheels sha256:...`)

Nothing is installed before 3 has passed: a partial download, a changed or an unnamed file leaves
the tool that was there as it was. A download address is the caller's to state (`--source`, the
address under which a release's tag holds its files: `<source>/v<version>/<file>`), also for a
mirror; the product names none.

Stdlib only and Python 3.9 (the command line tools' `python3`), handlib.py beside it. Exit 0: the
release is installed; 1: a step stopped, nothing was installed unless the last step says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from handlib import LOG_DIR, Hand, Stop, passwd_home, refuse_agent

SUMS = "SHA256SUMS"
RECORD = "fundament-release.json"  # in the tool's environment; release.published reads it
TOOL = "fundament-cli"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
CHECKSUM = re.compile(r"[0-9a-f]{64}")
# https, no `user:token@` (the address lands in argv and the log header). Plain http only to this
# machine: the install test serves its stand-in release there, and nothing crosses a network.
SOURCE = re.compile(r"(https://[^\s?#@/]+|http://(127\.0\.0\.1|localhost)(:[0-9]+)?)(/[^\s?#]*)?")
LINE = re.compile(r"([0-9a-f]{64})  ([A-Za-z0-9_.-]+)")
SUMS_LIMIT = 1 << 20
FILE_LIMIT = 512 << 20
CHUNK = 1 << 16
# What `make wheels` leaves in dist/ beside the wheels, and the python the wheels were built on.
CONSTRAINTS = "constraints.txt"
PYTHON = "python-version"
DISTRIBUTIONS = ("model", "secrets", "cli", "iso", "intake")


def names(version: str) -> list[str]:
    """The files of a release, the only ones its SHA256SUMS may name."""
    wheels = [f"fundament_{name}-{version}-py3-none-any.whl" for name in DISTRIBUTIONS]
    return sorted([*wheels, CONSTRAINTS, PYTHON])


def fetch(url: str, limit: int, into: Path | None = None) -> bytes | str:
    """The body of `url`: its bytes, or with `into` the sha256 of what was written there.
    A refusal of the server, a short or an endless answer is a Stop."""
    request = urllib.request.Request(url, headers={"User-Agent": "fundament-install"})
    digest, size, body = hashlib.sha256(), 0, []
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            out = into.open("wb") if into else None
            try:
                while chunk := answer.read(CHUNK):
                    size += len(chunk)
                    if size > limit:
                        raise Stop(f"{url} is longer than {limit} bytes")
                    digest.update(chunk)
                    if out:
                        out.write(chunk)
                    else:
                        body.append(chunk)
            finally:
                if out:
                    out.close()
    except urllib.error.HTTPError as exc:
        raise Stop(f"{url}: the server answered {exc.code} {exc.reason}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise Stop(f"{url}: not reachable: {getattr(exc, 'reason', exc)}") from None
    return digest.hexdigest() if into else b"".join(body)


def parse(sums: bytes, version: str) -> dict[str, str]:
    """name -> digest of a SHA256SUMS of this release; a Stop for any line, name or set that is
    not exactly the release's own."""
    try:
        text = sums.decode("ascii")
    except UnicodeDecodeError:
        raise Stop(f"{SUMS} is not plain text") from None
    found: dict[str, str] = {}
    for number, line in enumerate(text.splitlines(), 1):
        match = LINE.fullmatch(line)
        if not match:
            raise Stop(f"{SUMS} line {number} is not `<sha256>  <file name>`")
        digest, name = match.groups()
        if name in found:
            raise Stop(f"{SUMS} names {name} twice")
        found[name] = digest
    own = names(version)
    outside = sorted(set(found) - set(own))
    if outside:
        raise Stop(f"{SUMS} names a file that is not one of release {version}: "
                   + ", ".join(outside))
    unnamed = sorted(set(own) - set(found))
    if unnamed:
        raise Stop(f"{SUMS} does not name: " + ", ".join(unnamed))
    return found


def uv_dir(hand: Hand, what: str) -> Path:
    done = hand.run(["uv", "tool", "dir", *([] if what == "tool" else ["--bin"])])
    out = done.stdout.strip()
    if done.returncode != 0 or not Path(out).is_absolute():
        raise Stop(f"`uv tool dir` gave no directory (exit {done.returncode}): is uv on the PATH?",
                   "install uv (a Mac: brew install uv)")
    return Path(out)


def install(hand: Hand, version: str, checksum: str, source: str) -> None:
    hand.expect(VERSION.fullmatch(version) is not None, "--release is three numbers", version)
    hand.expect(CHECKSUM.fullmatch(checksum) is not None,
                "--checksum is 64 lower-case hex digits, the sha256 of the release's SHA256SUMS",
                checksum)
    hand.expect(SOURCE.fullmatch(source) is not None,
                "--source is an https address without credentials (http only on this machine)",
                source)
    base = f"{source.rstrip('/')}/v{version}"
    stage = Path(tempfile.mkdtemp(prefix="fundament-release-"))
    hand.on_exit(lambda: shutil.rmtree(stage, ignore_errors=True), f"remove {stage}")

    hand.begin("checksum", f"{SUMS} of release {version} is the one the site pins")
    sums = fetch(f"{base}/{SUMS}", SUMS_LIMIT)
    got = hashlib.sha256(sums).hexdigest()
    hand.say(f"pinned:  {checksum}", plain=True)
    hand.say(f"fetched: {got}", plain=True)
    hand.expect(got == checksum, f"{SUMS} has the pinned sha256",
                f"it is {got[:12]}..., the pin is {checksum[:12]}...",
                "nothing was installed; the pin comes from the operator's own release run "
                "(doc/operate/release.md), never from a download")

    hand.begin("names", f"{SUMS} names exactly the files of release {version}")
    digests = parse(sums, version)
    hand.say(f"as expected: {len(digests)} files, each named once")

    hand.begin("files", "each file is fetched and has the digest SHA256SUMS names")
    for name, digest in digests.items():
        have = fetch(f"{base}/{name}", FILE_LIMIT, into=stage / name)
        hand.expect(have == digest, f"{name} has its digest",
                    f"it is {have[:12]}..., {SUMS} names {digest[:12]}...",
                    "nothing was installed and the earlier tool stays")
    python = (stage / PYTHON).read_text(encoding="ascii").strip()
    hand.expect(re.fullmatch(r"[0-9]+\.[0-9]+", python) is not None,
                f"{PYTHON} names an interpreter of two numbers", python)

    hand.begin("interpreter", f"Python {python}, the one the release was built on, is here")
    found = hand.run(["uv", "python", "find", "--system", python])
    hand.expect(found.returncode == 0, f"uv finds Python {python} on the PATH or in its own "
                "directory", "", f"nothing is downloaded for it: brew install python@{python} "
                f"(a Mac), or uv python install {python}, then run this again")

    hand.begin("install", "uv installs the verified files, and nothing from an index but the "
               "public packages at the versions of constraints.txt")
    wheel = {name: stage / f"fundament_{name}-{version}-py3-none-any.whl"
             for name in DISTRIBUTIONS}
    argv = ["uv", "tool", "install", "--reinstall", "--python", python, "--no-python-downloads",
            "--constraints", str(stage / CONSTRAINTS)]
    for name in ("model", "secrets", "iso", "intake"):
        argv += ["--with", str(wheel[name])]
    argv.append(f"{wheel['cli']}[docs]")
    hand.expect(hand.stream(argv) == 0, "uv installed the release", "", "the earlier tool is as "
                "uv leaves it after a failed install: `fundament --version` says which it is")

    hand.begin("record", "the tool says which published release it was installed from")
    record = uv_dir(hand, "tool") / TOOL / RECORD
    # The wheel's path is what the install's own PEP 610 record (direct_url.json) names too, so
    # the record stops holding where a later install, of a build, names another file.
    record.write_text(json.dumps({"release": version, "sha256": checksum,
                                  "wheel": str(wheel["cli"])}, sort_keys=True) + "\n",
                      encoding="utf-8")
    hand.say(f"written: {record}")
    hand.say(f"installed: release {version}, published wheels, {SUMS} sha256:{checksum}",
             plain=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--release", required=True, help="the release's version, three numbers")
    parser.add_argument("--checksum", required=True,
                        help="the sha256 of the release's SHA256SUMS, as the site pins it")
    parser.add_argument("--source", required=True,
                        help="the address under which a release tag holds its files, "
                        "<source>/v<version>/<file>")
    parser.add_argument("--log-dir", type=Path, help="this run's log (default "
                        "~/Library/Logs/fundament)")
    a = parser.parse_args()
    refuse_agent()
    hand = Hand("install-release", a.log_dir or passwd_home() / LOG_DIR)
    hand.header({"release": a.release, "source": a.source})
    return hand.main(lambda: install(hand, a.release, a.checksum, a.source))


if __name__ == "__main__":
    sys.exit(main())

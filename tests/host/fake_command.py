"""A stand-in for a command a host program calls (zfs, restic, mount).

`answers` maps a word of the call to what it does - out, err, rc, sleep, and
`write`, files it leaves behind as {path: text} - and
the first word found decides, so a path or a dataset can single out one call;
`*` answers any call. Every call is appended to calls.json beside it, with its
environment and the time, which is how a test reads what ran and in which order.
"""

import hashlib
import json
import os
import sys
import tempfile
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

PROGRAM = (
    f"#!{sys.executable}\n"
    "import json, os, sys, time\n"
    "here = os.path.dirname(os.path.abspath(sys.argv[0]))\n"
    "answers = json.load(open(here + '/answers.json'))\n"
    "with open(here + '/calls.json', 'a') as log:\n"
    "    log.write(json.dumps([sys.argv[1:], dict(os.environ), time.time()]) + '\\n')\n"
    "for word, answer in answers.items():\n"
    "    if word == '*' or word in sys.argv[1:]:\n"
    "        time.sleep(answer.get('sleep', 0))\n"
    "        for path, text in answer.get('write', {}).items():\n"
    "            os.makedirs(os.path.dirname(path), exist_ok=True)\n"
    "            open(path, 'w').write(text)\n"
    "        sys.stdout.write(answer.get('out', ''))\n"
    "        sys.stderr.write(answer.get('err', ''))\n"
    "        raise SystemExit(answer.get('rc', 0))\n"
    "raise SystemExit('fake: no answer for ' + ' '.join(sys.argv[1:]))\n"
)


@cache
def _program() -> Path:
    """The stand-in, written once per content into the checkout's .cache/ and shared by every
    test process and run: macOS holds the first run of a freshly written executable for
    seconds while it scans it, which a per-test or per-worker copy raced against the command
    timeouts under test. Each test links to it; it reads its answers beside the link."""
    digest = hashlib.sha256(PROGRAM.encode()).hexdigest()[:16]
    path = ROOT / ".cache" / "test-programs" / f"fake-command-{digest}"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as part:
            part.write(PROGRAM)
        os.chmod(part.name, 0o755)
        os.replace(part.name, path)  # a concurrent writer wrote the same bytes
    return path


def fake(directory, answers):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "answers.json").write_text(json.dumps(answers))
    path = directory / "fake"
    path.unlink(missing_ok=True)
    path.symlink_to(_program())
    return str(path)


def calls(directory):
    """[argv, environ, time] of every call so far."""
    log = directory / "calls.json"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

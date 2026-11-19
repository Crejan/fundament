"""A stand-in for a command a host program calls (zfs, restic, mount).

`answers` maps a word of the call to what it does - out, err, rc, sleep, and
`write`, files it leaves behind as {path: text} - and
the first word found decides, so a path or a dataset can single out one call;
`*` answers any call. Every call is appended to calls.json beside it, with its
environment and the time, which is how a test reads what ran and in which order.
"""

import atexit
import json
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path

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
    """The stand-in, written once per test process: macOS holds the first run of a freshly
    written executable for seconds while it scans it, which a per-test copy would race
    against the timeouts under test. Each test links to it; it reads its answers beside the
    link."""
    home = Path(tempfile.mkdtemp(prefix="fake-command-"))
    atexit.register(shutil.rmtree, home, ignore_errors=True)
    path = home / "fake"
    path.write_text(PROGRAM)
    path.chmod(0o755)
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

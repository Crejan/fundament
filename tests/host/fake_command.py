"""A stand-in for a command a host program calls (zfs, restic, mount).

`answers` maps a word of the call to what it does - out, err, rc, sleep, and
`write`, files it leaves behind as {path: text} - and
the first word found decides, so a path or a dataset can single out one call;
`*` answers any call. Every call is appended to calls.json beside it, with its
environment and the time, which is how a test reads what ran and in which order.
"""

import json
import sys


def fake(directory, answers):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "answers.json").write_text(json.dumps(answers))
    path = directory / "fake"
    path.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys, time\n"
        f"here = {str(directory)!r}\n"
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
    path.chmod(0o755)
    return str(path)


def calls(directory):
    """[argv, environ, time] of every call so far."""
    log = directory / "calls.json"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

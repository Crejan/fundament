"""A play whose output nobody reads any more (`fundament play ... | head`, a terminal that went
away): Ansible stops at its next line to it, and the runner must say so rather than raise."""

from __future__ import annotations

import os
import sys

from test_play_added_groups import run  # noqa: F401  (the fixture)

from fundament_cli.converge import play as play_module


def test_a_run_whose_reader_went_away_ends_its_work_and_says_so(run):  # noqa: F811
    seen = {}

    def verb(site):
        read, write = os.pipe()
        os.close(read)
        saved = os.dup(1), os.dup(2), sys.stdout, sys.stderr
        os.dup2(write, 1)
        os.dup2(write, 2)
        # Line-buffered as the interpreter's own stderr is: the report's write meets the pipe.
        sys.stdout = os.fdopen(os.dup(1), "w", buffering=1)
        sys.stderr = os.fdopen(os.dup(2), "w", buffering=1)
        try:
            seen["code"] = play_module.main(
                ["--site", str(site), "network.vpn_groups", "-e", "person=ann"])
        finally:
            sys.stdout.close()
            sys.stderr.close()
            os.dup2(saved[0], 1)
            os.dup2(saved[1], 2)
            sys.stdout, sys.stderr = saved[2], saved[3]
            os.close(write)
        return seen["code"]

    code, _, _ = run("example-hosted", "network.vpn_groups", verb=verb)
    kept = sorted(run.top.glob(".local/state/**/report.txt"))
    assert code == 1 and len(kept) == 1
    assert "nobody reads stdout and stderr any more" in kept[0].read_text()

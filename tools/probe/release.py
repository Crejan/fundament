#!/usr/bin/env python3
"""The operator's release of the product (doc/operate/release.md), one command, on the Mac.

In the operator's own account, in the root of the product's checkout, after `gastown/sync --apply`
brought agent/main there:

    git switch --detach agent/main && make release

It takes no value. The candidate is agent/main, the version is the tree's (the root
pyproject.toml), the tag is `v<version>`. In this order; whatever differs is a STOP and says what
was left done:

  1. the checkout: the product's, no changed or untracked file, at the candidate
  2. the candidate and the tag: the tag is on no other commit, here or at the remote, and main
     here and at the remote can move forward to the candidate
  3. what only this Mac shows: the candidate builds here (`make wheels` into a directory of the
     run) and the built tool, run from there without installing it, prints its version and says
     "not a release" for the one right reason, that the tag does not exist yet
  4. main moves to the candidate by fast-forward and is pushed
  5. one question, answered by typing the tag's name; a pushed tag is not taken back. Then the
     annotated tag is made on the commit step 3 showed, and pushed
  6. the build once more: `fundament --version` now says the release

A run again goes on where the last one stopped; each step first looks at what is there and says
"already" for what is done. Nothing runs on this Mac but the build and `--version` of the built
tool: the full check ran in the guest. What the end prints is the lines to send to the mayor, and
its last line is the log's path (one log under ~/Library/Logs/fundament/, no secret in it).

Stdlib only and Python 3.9 (the command line tools' `python3`), handlib.py beside it. Exit 0: the
release is tagged and pushed and the build says so; 1: a step stopped.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import tempfile
from pathlib import Path

from handlib import LOG_DIR, Hand, Stop, passwd_home, refuse_agent

TOP = Path(__file__).resolve().parents[2]
ZERO = "0" * 40
VERSION_LINE = re.compile(r'^version = "(\d+\.\d+\.\d+)"$', re.M)


class Release:
    def __init__(self, hand: Hand, remote: str):
        self.hand, self.remote = hand, remote
        self.work = Path()  # the run's own directory, removed at the end
        self.left = "nothing was pushed or tagged"
        self.version = ""
        self.tag = ""
        self.sha = ""  # the candidate

    # -- git ---------------------------------------------------------------------------

    def git(self, *args: str, show: bool = False):
        return self.hand.run(["git", "-C", str(TOP), *args], show=show)

    def rev(self, ref: str) -> str:
        """The commit `ref` names, or ''."""
        done = self.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        return done.stdout.strip() if done.returncode == 0 else ""

    def behind(self, old: str, new: str) -> bool:
        return self.git("merge-base", "--is-ancestor", old, new).returncode == 0

    def remote_ref(self, ref: str) -> str:
        """The commit `ref` names at the remote (a tag peeled), or ''."""
        done = self.git("ls-remote", self.remote, ref, f"{ref}^{{}}")
        if done.returncode != 0:
            raise Stop(f"cannot read {ref} at the remote {self.remote}: "
                       f"{done.stderr.strip() or 'git ls-remote failed'}")
        found = {}
        for line in done.stdout.splitlines():
            sha, _, name = line.partition("\t")
            found[name] = sha
        return found.get(f"{ref}^{{}}") or found.get(ref, "")

    def unchanged(self) -> bool:
        """What the build records as `changed files`: tracked changes and untracked files."""
        return not self.git("status", "--porcelain").stdout.strip()

    # -- the steps ---------------------------------------------------------------------

    def body(self) -> None:
        hand = self.hand
        self.work = Path(tempfile.mkdtemp(prefix="fundament-release-"))
        hand.on_exit(lambda: shutil.rmtree(self.work, ignore_errors=True),
                     f"remove {self.work}")
        try:
            self.checkout()
            self.candidate()
            shown = self.shown()
            self.main_moves(shown)
            self.tagged(shown)
            self.built_again()
        except Stop:
            hand.say(f"left: {self.left}")
            raise
        hand.begin("report")
        hand.say("The release is tagged, pushed and built. Send this to the mayor:")
        hand.say(f"version: {self.version}")
        hand.say(f"tag: {self.tag}")
        hand.say(f"commit: {self.sha}")
        hand.say("This checkout stays at the release's commit; nothing else of it was changed.")

    def checkout(self) -> None:
        hand = self.hand
        hand.begin("checkout")
        for tool in ("git", "make", "uv"):
            hand.expect(shutil.which(tool) is not None, f"{tool} is on the PATH")
        top = self.git("rev-parse", "--show-toplevel").stdout.strip()
        hand.expect(top != "" and Path(top).resolve() == TOP, f"{TOP} is a git checkout")
        pyproject = TOP / "pyproject.toml"
        hand.expect('name = "fundament-workspace"' in pyproject.read_text()
                    and (TOP / "python" / "cli" / "pyproject.toml").is_file(),
                    "the checkout is the product's")
        hand.expect(self.unchanged(), "no tracked file is changed and none is untracked",
                    self.git("status", "--short").stdout.strip().replace("\n", " / "),
                    "commit or remove them: the build records a changed file and no release "
                    "can be made from it")

    def candidate(self) -> None:
        hand = self.hand
        hand.begin("candidate")
        self.sha = self.rev("agent/main")
        hand.expect(self.sha != "", "agent/main exists here", "",
                    "run gastown/sync --apply, then git switch --detach agent/main")
        head = self.rev("HEAD")
        hand.expect(head == self.sha, "the checkout is at agent/main",
                    f"it is at {head[:12]}, agent/main is {self.sha[:12]}",
                    "git switch --detach agent/main, then run this again")
        found = VERSION_LINE.search((TOP / "pyproject.toml").read_text())
        hand.expect(found is not None, "pyproject.toml carries a version of three numbers")
        self.version = found.group(1)
        self.tag = f"v{self.version}"
        hand.say(f"candidate: {self.sha} ({self.git('log', '-1', '--format=%s').stdout.strip()})")
        hand.say(f"version: {self.version}, tag: {self.tag}")
        for where, tagged in (("here", self.rev(f"refs/tags/{self.tag}")),
                              (f"at {self.remote}", self.remote_ref(f"refs/tags/{self.tag}"))):
            hand.expect(tagged in ("", self.sha), f"{self.tag} is on no other commit {where}",
                        f"it is on {tagged[:12]}",
                        "a release that is tagged is not made again: raise the version in a "
                        "commit of its own, land it, sync, and run this again")
        self.git("fetch", self.remote, "main")  # an absent main is the first push
        remote_main = self.remote_ref("refs/heads/main")
        for where, tip in (("here", self.rev("refs/heads/main")),
                           (f"at {self.remote}", remote_main)):
            hand.expect(tip == "" or self.behind(tip, self.sha),
                        f"main {where} can move forward to the candidate",
                        f"it is at {tip[:12]}, which is not behind the candidate",
                        "main moves only forward: what main holds that agent/main does not is "
                        "the operator's to sort out before a release")

    def build(self, name: str) -> str:
        """`make wheels` into a directory of the run and the version line of the built tool,
        run from there without installing it."""
        hand = self.hand
        dist = self.work / name
        code = hand.stream(["make", "-C", str(TOP), "wheels", f"DIST={dist}"])
        hand.expect(code == 0, "the wheels build", f"make exited {code}")
        wheels = sorted(dist.glob(f"fundament_cli-{self.version}-*.whl"))
        hand.expect(len(wheels) == 1, f"the build made one fundament-cli wheel of {self.version}")
        python = (TOP / ".python-version").read_text().strip()
        done = hand.run(
            ["uv", "tool", "run", "--python", python, "--no-python-downloads",
             "--find-links", str(dist), "--constraints", str(dist / "constraints.txt"),
             "--from", str(wheels[0]), "fundament", "--version"],
            cwd=str(dist), env={"UV_CACHE_DIR": str(self.work / "uv-cache")}, timeout=1800)
        hand.expect(done.returncode == 0, "the built tool runs",
                    done.stderr.strip() or f"exit {done.returncode}")
        return done.stdout.strip()

    def shown(self) -> str:
        """What this Mac shows of the candidate before the tag; the commit it was built from."""
        hand = self.hand
        hand.begin("build", "the candidate builds on this Mac, and says why it is no release yet")
        if self.rev(f"refs/tags/{self.tag}") == self.sha:
            hand.say(f"already: {self.tag} is made here; the build before the tag is not repeated")
            return self.sha
        line = self.build("dist-candidate")
        want = (f"fundament {self.version} (not a release: no tag {self.tag}; "
                f"built from {self.sha})")
        hand.expect(line == want, "the built tool names the candidate and why it is no release",
                    f"it printed: {line}; expected: {want}")
        return self.sha

    def still_shown(self, shown: str) -> None:
        """Between the build and a step that publishes, the checkout, the candidate or main
        may have moved: what is published is the commit that was shown, or nothing."""
        self.hand.expect(
            self.rev("HEAD") == shown and self.rev("agent/main") == shown and self.unchanged(),
            "the checkout and agent/main are still the commit that was shown and nothing "
            "is changed", "something moved since the build", "run this again from the start")

    def main_moves(self, shown: str) -> None:
        hand = self.hand
        hand.begin("main", "main moves forward to the candidate and is pushed")
        self.still_shown(shown)
        here = self.rev("refs/heads/main")
        if here == self.sha:
            hand.say("already: main here is at the candidate")
        else:
            hand.say("doing: move main here")
            done = self.git("update-ref", "refs/heads/main", self.sha, here or ZERO, show=True)
            hand.expect(done.returncode == 0, "main here moved to the candidate",
                        done.stderr.strip())
            self.left = "main here was moved to the candidate; nothing was pushed or tagged"
        if self.remote_ref("refs/heads/main") == self.sha:
            hand.say(f"already: main at {self.remote} is at the candidate")
            return
        hand.say(f"doing: push main to {self.remote}")
        done = self.git("push", self.remote, f"{self.sha}:refs/heads/main", show=True)
        hand.expect(done.returncode == 0, f"main at {self.remote} moved to the candidate",
                    done.stderr.strip())
        self.left = "main was moved and pushed to the candidate; no tag was made"

    def tagged(self, shown: str) -> None:
        hand = self.hand
        hand.begin("tag", f"{self.tag} on the commit that was built and shown")
        pushed = self.remote_ref(f"refs/tags/{self.tag}") == self.sha
        if pushed:
            hand.say(f"already: {self.tag} is at {self.remote} on the candidate")
            return
        self.still_shown(shown)
        hand.expect(self.rev("refs/heads/main") == shown, "main is the commit that was shown")
        hand.say(f"A pushed tag is not taken back: {self.tag} on {shown} is published once "
                 f"it reaches {self.remote}.")
        answer = hand.ask(f"Type the tag's name to make and push it: {self.tag}")
        hand.expect(answer == self.tag, "the tag's name was typed",
                    f"{answer!r}: nothing was tagged or pushed")
        if self.rev(f"refs/tags/{self.tag}") == shown:
            hand.say(f"already: {self.tag} is made here")
        else:
            done = self.git("tag", "-a", self.tag, shown, "-m", f"fundament {self.version}",
                            show=True)
            hand.expect(done.returncode == 0, f"{self.tag} is made on {shown}",
                        done.stderr.strip())
            self.left = f"{self.tag} was made here and is not pushed; main was pushed"
        done = self.git("push", self.remote, f"refs/tags/{self.tag}", show=True)
        hand.expect(done.returncode == 0, f"{self.tag} is pushed", done.stderr.strip())
        hand.expect(self.remote_ref(f"refs/tags/{self.tag}") == shown,
                    f"{self.tag} at {self.remote} is on {shown}")
        self.left = f"{self.tag} is pushed and stays; only the build after it differs"

    def built_again(self) -> None:
        hand = self.hand
        hand.begin("release build", "the build after the tag says it is the release")
        line = self.build("dist-release")
        want = f"fundament {self.version} (release {self.tag}, built from {self.sha})"
        hand.expect(line == want, "`fundament --version` names the release",
                    f"it printed: {line}; expected: {want}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remote", default="origin",
                        help="the remote main and the tag are pushed to (default %(default)s)")
    parser.add_argument("--log-dir", type=Path, help="this run's log (default "
                        "~/Library/Logs/fundament)")
    a = parser.parse_args()
    refuse_agent()
    log_dir = a.log_dir.resolve() if a.log_dir else passwd_home() / LOG_DIR
    hand = Hand("release", log_dir)
    hand.header({"checkout": TOP, "remote": a.remote})
    return hand.main(Release(hand, a.remote).body)


if __name__ == "__main__":
    sys.exit(main())

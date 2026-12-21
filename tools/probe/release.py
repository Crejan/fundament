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
  3. the build, once: the annotated tag is made here first, so the build records the commit the
     tag is on and `fundament --version` says the release; `make wheels` builds the candidate
     into the directory the files are kept in, the built tool, run from there without installing
     it, prints its version, and the files get a SHA256SUMS. These are the release's files: no
     other build is made, and these are the ones uploaded
  4. main moves to the candidate by fast-forward and is pushed
  5. one question, answered by typing the tag's name; a pushed tag is not taken back. Then the
     tag is made again with the sha256 of that SHA256SUMS in its message (the release's anchor:
     a checkout that has the tag has the checksum; nothing is committed to main for it, which
     would leave main ahead of agent/main) and pushed. On any other answer, a STOP or Ctrl-C
     before the push, the local tag this run made is removed and the run says so: a tag left
     here would make a later build call itself a release
  6. the upload to GitHub with the GitHub CLI: a draft with the wheels, constraints.txt,
     python-version and SHA256SUMS, fetched back and compared, then published. A failed upload
     leaves the tag as it is, names the command to repeat, and keeps the built files
     (reproducibility is not assumed: the tag's checksum is of these bytes)

A run again goes on where the last one stopped; each step first looks at what is there and says
"already" for what is done. Nothing runs on this Mac but the build and `--version` of the built
tool: the full check ran in the guest. What the end prints is the lines to send to the mayor and
the two values a site pins (`release_sha256`, `release_source`), and its last line is the log's
path (one log under ~/Library/Logs/fundament/, no secret in it).

Stdlib only and Python 3.9 (the command line tools' `python3`), handlib.py beside it. Exit 0: the
release is tagged and pushed and the build says so; 1: a step stopped.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
import tempfile
from pathlib import Path

from handlib import LOG_DIR, Hand, Stop, passwd_home, refuse_agent
from install_release import SUMS, names

TOP = Path(__file__).resolve().parents[2]
ZERO = "0" * 40
VERSION_LINE = re.compile(r'^version = "(\d+\.\d+\.\d+)"$', re.M)
# The line of the tag's message that is the release's anchor, read by whoever has the tag.
TAG_LINE = "published wheels sha256:"
TAG_CHECKSUM = re.compile(rf"^{TAG_LINE}([0-9a-f]{{64}})$", re.M)
GITHUB = re.compile(r"(?:https://github\.com/|ssh://git@github\.com/|git@github\.com:)"
                    r"([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$")
KEPT = Path("Library/Caches/fundament")


class Release:
    def __init__(self, hand: Hand, remote: str, repo: str, keep: Path | None):
        self.hand, self.remote = hand, remote
        self.repo = repo  # OWNER/NAME on GitHub, given or found in the remote's address
        self.keep_base = keep
        self.keep = Path()  # the release's files, kept until the upload is done
        self.checksum = ""  # sha256 of the SHA256SUMS of the release's files
        self.work = Path()  # the run's own directory, removed at the end
        self.made = False  # this run made the local tag, and it is not pushed (yet)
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
            self.built()
            self.main_moves()
            self.tag_pushed()
            self.uploaded()
        except Stop:
            hand.say(f"left: {self.left}")
            raise
        shutil.rmtree(self.keep, ignore_errors=True)
        hand.begin("report")
        hand.say("The release is tagged, pushed, built and published. Send this to the mayor:")
        hand.say(f"version: {self.version}")
        hand.say(f"tag: {self.tag}")
        hand.say(f"commit: {self.sha}")
        hand.say("A site pins the release in its site.yml with these two lines, the checksum "
                 "being the one of this run and nothing a download shows:")
        hand.say(f"release_sha256: \"{self.checksum}\"", plain=True)
        hand.say(f"release_source: \"https://github.com/{self.repo}/releases/download\"")
        hand.say("This checkout stays at the release's commit; nothing else of it was changed.")

    def checkout(self) -> None:
        hand = self.hand
        hand.begin("checkout")
        for tool in ("git", "make", "uv", "gh"):
            hand.expect(shutil.which(tool) is not None, f"{tool} is on the PATH",
                        hint="gh is the GitHub CLI (brew install gh, then gh auth login): the "
                        "upload needs it, and nothing is pushed before it is there"
                        if tool == "gh" else "")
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
        if not self.repo:
            found = GITHUB.match(self.git("remote", "get-url", self.remote).stdout.strip())
            hand.expect(found is not None, f"the remote {self.remote} names a repository on "
                        "github.com", "", "give it with --repo OWNER/NAME")
            self.repo = found.group(1)
        hand.say(f"repository on GitHub: {self.repo}")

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
        self.keep = (self.keep_base or passwd_home() / KEPT) / f"release-{self.tag}"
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

    def build(self, dist: Path) -> str:
        """`make wheels` into `dist` and the version line of the built tool, run from there
        without installing it."""
        hand = self.hand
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

    def still_shown(self) -> None:
        """Between the build and a step that publishes, the checkout, the candidate or main
        may have moved: what is published is the commit that was built, or nothing."""
        self.hand.expect(
            self.rev("HEAD") == self.sha and self.rev("agent/main") == self.sha
            and self.unchanged(),
            "the checkout and agent/main are still the commit that was built and nothing "
            "is changed", "something moved since the build", "run this again from the start")

    def main_moves(self) -> None:
        hand = self.hand
        hand.begin("main", "main moves forward to the candidate and is pushed")
        self.still_shown()
        here = self.rev("refs/heads/main")
        if here == self.sha:
            hand.say("already: main here is at the candidate")
        else:
            hand.say("doing: move main here")
            done = self.git("update-ref", "refs/heads/main", self.sha, here or ZERO, show=True)
            hand.expect(done.returncode == 0, "main here moved to the candidate",
                        done.stderr.strip())
            self.left = "main here was moved to the candidate; nothing was pushed"
        if self.remote_ref("refs/heads/main") == self.sha:
            hand.say(f"already: main at {self.remote} is at the candidate")
            return
        hand.say(f"doing: push main to {self.remote}")
        done = self.git("push", self.remote, f"{self.sha}:refs/heads/main", show=True)
        hand.expect(done.returncode == 0, f"main at {self.remote} moved to the candidate",
                    done.stderr.strip())
        self.left = "main was moved and pushed to the candidate; no tag was pushed"

    def pushed(self) -> bool:
        return self.remote_ref(f"refs/tags/{self.tag}") == self.sha

    def tag_made(self) -> None:
        """The annotated tag, here, before the build: the build records the commit the tag is
        on, and that is what makes it the release's own. Not pushed until the question is
        answered, and taken back where the run ends before that."""
        hand = self.hand
        if self.rev(f"refs/tags/{self.tag}") == self.sha:
            hand.say(f"already: {self.tag} is made here, not by this run, and stays "
                     f"(git tag -d {self.tag} takes it back)")
            return
        done = self.git("tag", "-a", self.tag, self.sha, "-m", f"fundament {self.version}",
                        show=True)
        hand.expect(done.returncode == 0, f"{self.tag} is made here on {self.sha}",
                    done.stderr.strip())
        self.made = True
        hand.on_exit(self.tag_taken_back, f"the local tag {self.tag} of this run is removed "
                     "unless it was pushed")
        self.left = f"{self.tag} was made here for the build and is not pushed; nothing was pushed"

    def tag_taken_back(self) -> None:
        """Never a tag that was there before this run, never a pushed one: where the remote
        cannot be read the tag stays, as it may be pushed."""
        hand = self.hand
        if not self.made:
            return
        try:
            at_remote = self.remote_ref(f"refs/tags/{self.tag}")
        except Stop as stop:
            hand.say(f"the local tag {self.tag} stays: {stop.reason}; remove it with "
                     f"git tag -d {self.tag} if it is not at {self.remote}")
            return
        if at_remote:
            hand.say(f"the local tag {self.tag} stays: it is at {self.remote}")
            return
        done = self.git("tag", "-d", self.tag)
        if done.returncode != 0:
            raise RuntimeError(done.stderr.strip() or "git tag -d failed")
        self.made = False
        hand.say(f"the local tag {self.tag}, made by this run and not pushed, is removed")

    # -- the release's files -----------------------------------------------------------

    def sums_of(self, directory: Path) -> str:
        """The SHA256SUMS text of the files in `directory`, which must be the release's own."""
        # uv build leaves a .gitignore in the directory it builds into: no part of a release.
        files = sorted(item.name for item in directory.iterdir()
                       if item.name not in (SUMS, ".gitignore"))
        self.hand.expect(files == names(self.version),
                         "the build left the files of a release and nothing else",
                         "it left " + ", ".join(files),
                         f"a release has {', '.join(names(self.version))}")
        return "".join(f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}  {name}\n"
                       for name in files)

    def tag_checksum(self) -> str:
        """The checksum in the message of the tag as this checkout has it, or ''."""
        done = self.git("tag", "-l", "--format=%(contents)", self.tag)
        found = TAG_CHECKSUM.search(done.stdout)
        return found.group(1) if found else ""

    def built(self) -> None:
        hand = self.hand
        hand.begin("build", "the candidate is built once, with its tag made here: these are the "
                   "release's files")
        if self.pushed():
            # The tag names these bytes and a build is not assumed to make them again.
            if not self.rev(f"refs/tags/{self.tag}"):
                self.git("fetch", self.remote, f"refs/tags/{self.tag}:refs/tags/{self.tag}")
            self.checksum = self.tag_checksum()
            hand.expect(self.checksum != "", f"{self.tag} carries the checksum of its wheels",
                        "its message has none", "it was not made by this script: nothing of it "
                        "is published from here")
            kept = self.keep / SUMS
            if not self.keep.is_dir():
                hand.say("already: the release was built; its kept files are gone (a finished "
                         "release removes them), so GitHub is the one to check")
                return
            hand.expect(kept.is_file()
                        and hashlib.sha256(kept.read_bytes()).hexdigest() == self.checksum
                        and kept.read_text() == self.sums_of(self.keep),
                        f"the files kept in {self.keep} are the ones {self.tag} names",
                        "they are not those", f"{self.tag} is pushed and its checksum is of the "
                        "build that was made then; remove the kept directory only if the "
                        "release is on GitHub, else a release is not made again: raise the "
                        "version in a commit of its own")
            hand.say("already: the release was built; its files are kept")
            return
        self.tag_made()
        line = self.build(self.keep)
        want = f"fundament {self.version} (release {self.tag}, built from {self.sha})"
        hand.expect(line == want, "`fundament --version` names the release",
                    f"it printed: {line}; expected: {want}")
        text = self.sums_of(self.keep)
        (self.keep / SUMS).write_text(text, encoding="ascii")
        self.checksum = hashlib.sha256(text.encode("ascii")).hexdigest()
        hand.say(f"{SUMS} of {len(text.splitlines())} files, sha256:{self.checksum}", plain=True)

    def tag_pushed(self) -> None:
        """The one question, and on the answer the tag with the checksum of the built files,
        pushed."""
        hand = self.hand
        hand.begin("tag", f"{self.tag} carries the checksum of the files that were built and "
                   "is pushed")
        if self.pushed():
            hand.say(f"already: {self.tag} is at {self.remote} on the candidate")
            return
        self.still_shown()
        hand.expect(self.rev("refs/heads/main") == self.sha, "main is the commit that was built")
        hand.say(f"A pushed tag is not taken back: {self.tag} on {self.sha} is published once "
                 f"it reaches {self.remote}.")
        self.left = ("main was pushed; no tag was pushed, the local tag of this run is removed; "
                     f"the build is kept in {self.keep} and a run again builds anew")
        answer = hand.ask(f"Type the tag's name to make and push it: {self.tag}")
        hand.expect(answer == self.tag, "the tag's name was typed",
                    f"{answer!r}: no tag was pushed")
        hand.expect(self.sums_of(self.keep) == (self.keep / SUMS).read_text(),
                    "the kept files are the ones that were built and shown")
        done = self.git("tag", "-a", "-f", self.tag, self.sha, "-m", f"fundament {self.version}",
                        "-m", TAG_LINE + self.checksum, show=True)
        hand.expect(done.returncode == 0, f"{self.tag} carries the checksum", done.stderr.strip())
        done = self.git("push", self.remote, f"refs/tags/{self.tag}", show=True)
        hand.expect(done.returncode == 0, f"{self.tag} is pushed", done.stderr.strip())
        hand.expect(self.remote_ref(f"refs/tags/{self.tag}") == self.sha,
                    f"{self.tag} at {self.remote} is on {self.sha}")
        self.made = False
        self.left = (f"{self.tag} is pushed and stays; the release is not on GitHub, the built "
                     f"files are kept in {self.keep}")

    # -- GitHub ------------------------------------------------------------------------

    def gh(self, *args: str, cwd: Path | None = None):
        return self.hand.run(["gh", *args], cwd=str(cwd or self.work),
                             env={"GH_PROMPT_DISABLED": "1"})

    def fetched_back(self) -> None:
        """The release's assets, downloaded again from GitHub: a Stop unless they are the files
        of a release and nothing else, SHA256SUMS is the one this release is anchored to and
        every file has the digest it names. What a controller checks, from the other side."""
        hand = self.hand
        back = self.work / "uploaded"
        shutil.rmtree(back, ignore_errors=True)
        done = self.gh("release", "download", self.tag, "--repo", self.repo, "--dir", str(back))
        hand.expect(done.returncode == 0, "the files are fetched back from GitHub",
                    done.stderr.strip())
        got = sorted(item.name for item in back.iterdir())
        hand.expect(got == sorted([*names(self.version), SUMS]),
                    "GitHub holds the release's files and nothing else", "it holds "
                    + ", ".join(got))
        sums = (back / SUMS).read_bytes()
        hand.expect(hashlib.sha256(sums).hexdigest() == self.checksum,
                    f"{SUMS} on GitHub is the one {self.tag} carries the checksum of")
        for line in sums.decode("ascii").splitlines():
            digest, _, name = line.partition("  ")
            hand.expect(hashlib.sha256((back / name).read_bytes()).hexdigest() == digest,
                        f"{name} on GitHub has the digest {SUMS} names")

    def uploaded(self) -> None:
        hand = self.hand
        again = (f"git switch --detach agent/main && make release (it goes on here, with the "
                 f"files kept in {self.keep})")
        hand.begin("upload", f"{self.tag} is a published release of {self.repo} with the "
                   "files that were built")
        self.left = (f"{self.tag} is pushed and stays; the release is not complete on GitHub, "
                     f"the built files are kept in {self.keep}; repeat the upload: {again}")
        done = self.gh("api", "--paginate", f"repos/{self.repo}/releases?per_page=100", "--jq",
                       '.[] | .tag_name + " " + (.draft | tostring)')
        hand.expect(done.returncode == 0, f"the releases of {self.repo} are read",
                    done.stderr.strip())
        state = dict(line.split(" ", 1) for line in done.stdout.split("\n") if " " in line)
        if state.get(self.tag) == "false":
            self.fetched_back()
            hand.say(f"already: {self.tag} is published on GitHub with the built files")
            return
        if self.tag in state:
            hand.say(f"a draft {self.tag} is on GitHub: its files are checked, then it is "
                     "published")
        else:
            hand.expect((self.keep / SUMS).is_file(), f"the built files are kept in {self.keep}",
                        "they are not", f"{self.tag} is pushed and not on GitHub, and its "
                        "checksum is of bytes that are gone: raise the version in a commit of "
                        "its own")
            files = [*names(self.version), SUMS]
            notes = self.work / "notes.md"
            notes.write_text(f"fundament {self.version}, built from {self.sha}.\n\n"
                             f"    sha256:{self.checksum}\n\nThe sha256 is of SHA256SUMS, "
                             "which names every other file; a controller installs from it "
                             "(doc/operate/install-release.md).\n", encoding="ascii")
            made = self.gh("release", "create", self.tag, *files, "--repo", self.repo,
                           "--draft", "--verify-tag", "--title", self.tag,
                           "--notes-file", str(notes), cwd=self.keep)
            hand.expect(made.returncode == 0, f"the draft of {self.tag} is made whole",
                        made.stderr.strip(), f"if a draft is left: gh release delete {self.tag} "
                        f"--repo {self.repo}, then {again}")
        self.fetched_back()
        edit = self.gh("release", "edit", self.tag, "--repo", self.repo, "--draft=false")
        hand.expect(edit.returncode == 0, f"{self.tag} is published", edit.stderr.strip())
        view = self.gh("release", "view", self.tag, "--repo", self.repo, "--json",
                       "isDraft,url", "--jq", '(.isDraft | tostring) + " " + .url')
        hand.expect(view.returncode == 0 and view.stdout.startswith("false "),
                    f"GitHub says {self.tag} is published", view.stderr.strip() or view.stdout)
        hand.say(view.stdout.strip().split(" ", 1)[1])
        self.left = f"{self.tag} is pushed and published"


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remote", default="origin",
                        help="the remote main and the tag are pushed to (default %(default)s)")
    parser.add_argument("--repo", default="", help="OWNER/NAME of the repository on GitHub that "
                        "has the release (default: the one the remote's address names)")
    parser.add_argument("--keep-dir", type=Path, help="where the built files are kept until "
                        "the upload is done (default ~/Library/Caches/fundament)")
    parser.add_argument("--log-dir", type=Path, help="this run's log (default "
                        "~/Library/Logs/fundament)")
    a = parser.parse_args()
    refuse_agent()
    log_dir = a.log_dir.resolve() if a.log_dir else passwd_home() / LOG_DIR
    hand = Hand("release", log_dir)
    hand.header({"checkout": TOP, "remote": a.remote})
    return hand.main(Release(hand, a.remote, a.repo, a.keep_dir).body)


if __name__ == "__main__":
    sys.exit(main())

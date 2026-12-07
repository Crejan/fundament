"""The second boundary as a check (runner brief C1, decision 40): converge runs only merged
code, from the operator's checkout on `main`.

No agent-written code may run in the process that holds the store. That rests on the
workflow (agents work in worktrees and commit on agent branches, the operator merges), and
this check is a guard against the common mistakes, converging an agent's worktree or a dirty
tree, not a proof: a checkout that passes can still hold anything its history holds. There
is no override.

No program the checkout configures runs while it is checked, and none can hold the check:
- git runs in the store's hermetic environment (no GIT_*, no system or global config) with
  core.fsmonitor=false and core.hooksPath=/dev/null (git_config());
- a config that defines a filter driver (filter.*, from any scope or include, as git LFS
  installs) is refused before any ls-files or status, the commands that would run it;
- the settings a local config could use to narrow the status are pinned (CHECK_CONFIG);
- every git call runs in its own process group under GIT_TIMEOUT_SEC; past it the group is
  killed and the check refuses.
The other keys under which git runs a program were checked; see PROGRAM_KEYS.
"""

from __future__ import annotations

import os
import re
import signal
import stat
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from fundament_model.loader import layout_reads
from fundament_secrets.errors import SecretError
from fundament_secrets.gitcrypt import (
    UPLOAD_PACK,
    git_config,
    git_env,
    relation,
    remote_env,
)

from .errors import Refused
from .settings import path_refusal

BRANCH = "main"
WORKTREES = (".claude", "worktrees")
_GUARD = ("the converge runs only merged code from the operator's checkout on main; this "
          "check is a guard, not a proof (the boundary is the workflow, decision 40), and "
          "has no override")


# The checkout's own config could narrow what the check sees; the command line outranks it.
# Every key a local config can set to hide an edit or a file is fixed here, each with why.
# core.ignoreStat (assume-unchanged on add), sparse checkout (skip-worktree) and
# info/exclude are refused instead; git_config() already pins core.excludesFile,
# core.attributesFile and core.fsmonitor; status.showUntrackedFiles and diff.ignoreSubmodules
# are overridden by the status flags. Left alone: core.ignoreCase (names on a
# case-insensitive filesystem, not content; forcing it reports phantom files on macOS),
# core.precomposeUnicode (names), status.* output keys under --porcelain=v1 -z.
CHECK_CONFIG = (
    "core.trustctime=true",  # false: a same-size edit with its mtime put back is clean
    "core.checkStat=default",  # minimal: only mtime seconds and size are compared
    "core.fileMode=true",  # false: a mode change (chmod +x) is invisible
    "core.symlinks=true",  # false: a link compares as a plain file of its target's path
    "core.untrackedCache=false",  # a cache in the index decides which files are new
    "core.autocrlf=false",  # a conversion makes status compare another text than the file
    "core.useReplaceRefs=false",  # refs/replace/ would make status compare other objects
    "status.showUntrackedFiles=all",
)
# The attributes under which the bytes in the worktree differ from the blob while status
# stays clean (eol/text/crlf conversion, ident collapsing, working-tree-encoding) and the
# filter attribute; any value but unspecified or unset on a site file is refused.
ATTRIBUTES = ("text", "eol", "crlf", "ident", "working-tree-encoding", "filter")
_PASSING = ("unspecified", "unset")
HEX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


# One git call of the check gets this long; a call that waits on something (a configured
# program, a lock held elsewhere) is a refusal, never a hang of the runner or the pre-flight.
GIT_TIMEOUT_SEC = 30.0
# After the kill, this long for the output to close: a program that left the process group
# can hold the pipes; the check refuses then all the same, within deadline plus grace.
GIT_GRACE_SEC = 2.0
# Config keys under which `status` or `ls-files` would run a program of the checkout:
# filter drivers (clean, smudge, process, required; git ignores a filter attribute whose
# driver no config defines). Checked and not refused: core.fsmonitor and core.hooksPath
# (pinned off by git_config()), diff.*.textconv and diff.external (status runs no diff
# driver), core.pager and pager.* (porcelain to a pipe starts no pager), core.sshCommand,
# credential.* and core.askPass (no network), alias.* (never invoked by name here).
PROGRAM_KEYS = ("filter.",)
# The freshness read (`freshness`) contacts the site's remote over ssh or a local path only:
# every other transport (a remote helper, git://'s proxy, https's credential helper) could
# run a program the checkout's config names; a config key that rewrites a URL or allows a
# protocol refuses the read.
REMOTE_CONFIG = ("protocol.allow=never", "protocol.ssh.allow=always",
                 "protocol.file.allow=always")
REMOTE_KEYS = ("protocol.", "url.")


class _Hung(Exception):
    pass


@dataclass(frozen=True)
class Shared:
    """What a site reads beside its own directory in its checkout, each a `/`-terminated
    prefix there: the shared roles directory (`site.yml site_roles`), every file of
    which a reader reads. A part lies inside its site's directory and adds nothing."""
    roles: tuple[str, ...] = ()

    @property
    def prefixes(self) -> tuple[str, ...]:
        return self.roles

    def reads(self, path: str) -> bool:
        """Whether a reader of the site reads the checkout's file at `path`."""
        return any(path.startswith(p) for p in self.roles)


def _git(cwd: str, *args: str, stdin: bytes | None = None, text: bool = True,
         config: tuple[str, ...] = (),
         env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess:
    """One git call of the check or the snapshot: hermetic, replace objects off, pinned
    config (`config` adds pairs, `env` variables), its own process group and a deadline.
    `stdin` is fed as
    bytes; `text=False` returns stdout as bytes (blob contents)."""
    pinned = [arg for pair in (*CHECK_CONFIG, *config) for arg in ("-c", pair)]
    argv = ["git", *git_config(), *pinned, *args]
    # Its own process group: a program git started dies with it on the deadline.
    child = subprocess.Popen(argv, cwd=cwd, env={**git_env(os.environ), **(env or {})},
                             stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
    try:
        out, err = child.communicate(stdin, timeout=GIT_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:
            pass  # gone meanwhile
        try:
            child.communicate(timeout=GIT_GRACE_SEC)
        except subprocess.TimeoutExpired:
            # Something left the group (its own session) and holds git's output open.
            child.stdout.close()
            child.stderr.close()
            child.wait(timeout=GIT_GRACE_SEC)  # git itself was killed
        raise _Hung(f"git {args[0]} did not finish within {GIT_TIMEOUT_SEC:g} s (a "
                    "program the checkout configures, or a lock held elsewhere)") from None
    err = err.decode(errors="replace")
    if text:
        out = out.decode(errors="replace")
    return subprocess.CompletedProcess(argv, child.returncode, out, err)


def _programs(path: str) -> str | None:
    """A config key, from any scope or include git reads here, under which the check's
    git would run a program of the checkout; checked before any status."""
    listed = _git(path, "config", "--list", "--show-origin", "-z")
    if listed.returncode != 0:
        return f"git config failed: {listed.stderr.strip()}"
    fields = listed.stdout.split("\0")
    for origin, entry in zip(fields[0::2], fields[1::2], strict=False):
        key = entry.split("\n", 1)[0]
        if key.lower().startswith(PROGRAM_KEYS):
            return (f"its config defines {key} ({origin}), a program git would run on "
                    "the checkout's files while it is checked (a filter driver, as git "
                    "LFS installs); a site with a filter cannot converge")
    return None


def _out(cwd: str, *args: str) -> str | None:
    r = _git(cwd, *args)
    return r.stdout.strip() if r.returncode == 0 else None


def _rule(path: str, site: bool, shared: Shared) -> str | None:
    if os.path.realpath(path) != path:
        return (f"it is not its real path ({os.path.realpath(path)}); configure the real "
                "path, so a link cannot point the run at another checkout")
    if not os.path.isdir(path):
        return "it is not a directory"
    parts = Path(path).parts
    if any(parts[i:i + 2] == WORKTREES for i in range(len(parts) - 1)):
        return "it lies under .claude/worktrees, where agents work"
    top = _out(path, "rev-parse", "--show-toplevel")
    if top is None:
        return "it is not inside a git checkout"
    # A subdirectory of its checkout is a site directory too; the whole checkout is checked.
    if os.path.realpath(top) != top or not Path(path).is_relative_to(top):
        return (f"git names {top} as its top directory, which does not hold it (a "
                "core.worktree setting moves the checkout)")
    dirs = _out(path, "rev-parse", "--path-format=absolute", "--absolute-git-dir",
                "--git-common-dir")
    lines = (dirs or "").splitlines()
    if len(lines) != 2:
        return "git cannot name its git dir"
    if lines[0] != lines[1]:
        return (f"it is a worktree (git dir {lines[0]}, common dir {lines[1]}); the "
                "operator's checkout is the repository's own")
    dot = os.path.join(top, ".git")
    try:
        mode = os.lstat(dot).st_mode
    except OSError:
        mode = 0
    if not stat.S_ISDIR(mode):
        return (f"{dot} is not a directory (a gitfile or a link puts the repository's "
                "state outside the checkout)")
    if os.path.realpath(lines[0]) != dot:
        return f"its git dir {lines[0]} is not {dot}"
    head = _out(path, "symbolic-ref", "-q", "HEAD")
    if head != f"refs/heads/{BRANCH}":
        return f"HEAD is {head or 'detached'}, not branch {BRANCH}"
    return _tree(path, lines[1], site, shared)


def _entries(path: str, *args: str) -> list[str] | str:
    r = _git(path, *args)
    if r.returncode != 0:
        return f"git {args[0]} failed: {r.stderr.strip()}"
    return [e for e in r.stdout.split("\0") if e]


def _local_patterns(common: str, name: str) -> list[str]:
    """The patterns of info/<name> (exclude, attributes); `git init` writes comments only."""
    try:
        text = Path(common, "info", name).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    return [line for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def _replaced(path: str, common: str) -> str | None:
    """A replace ref or a graft: git would show other objects than the commit holds (G5).
    Every call here runs with replace objects off; their presence is refused as well."""
    refs = _out(path, "for-each-ref", "--count=1", "--format=%(refname)", "refs/replace/")
    if refs is None:
        return "git for-each-ref failed"
    graft = os.path.join(common, "info", "grafts")
    if refs or os.path.lexists(graft):
        return (f"{refs or graft}: a replace ref or graft makes git show other objects than "
                "the commit holds; remove it")
    return None


def _tree(path: str, common: str, site: bool, shared: Shared) -> str | None:
    """The whole checkout: every index entry plain (no assume-unchanged, skip-worktree or
    other state that hides an edit), no submodule, no repository-local exclude, no replace
    ref or graft, and a status that sees every untracked file and every submodule. For a
    site checkout also: no ignored file under the site directory that a reader reads, and
    (`_site_tree`) no link and no converting attribute in the site's committed tree; the
    same for what the site reads beside it (`shared`)."""
    if problem := _programs(path):
        return problem
    if problem := _replaced(path, common):
        return problem
    tagged = _entries(path, "ls-files", "-v", "-z")
    if isinstance(tagged, str):
        return tagged
    hidden = [e for e in tagged if not e.startswith("H ")]
    if hidden:
        return (f"the index marks {len(hidden)} file(s) so that git status does not see "
                f"edits ({hidden[0][:1]!r} on {hidden[0][2:]}); clear the flag with "
                "git update-index --no-assume-unchanged / --no-skip-worktree")
    staged = _entries(path, "ls-files", "-s", "-z")
    if isinstance(staged, str):
        return staged
    links = [e.split("\t", 1)[-1] for e in staged if e.startswith("160000 ")]
    if links:
        return (f"it holds a submodule ({links[0]}), whose content this check cannot "
                "vouch for")
    if patterns := _local_patterns(common, "exclude"):
        return (f"{common}/info/exclude hides untracked files ({patterns[0]}); use the "
                "tracked .gitignore")
    if patterns := _local_patterns(common, "attributes"):
        return (f"{common}/info/attributes changes how files compare ({patterns[0]}); use "
                "the tracked .gitattributes")
    # traditional with all: every ignored file by name, also inside an ignored directory.
    ignored = ("--ignored=traditional",) if site else ()
    status = _git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                  "--ignore-submodules=none", *ignored)
    if status.returncode != 0:
        return f"git status failed: {status.stderr.strip()}"
    entries = [e for e in status.stdout.split("\0") if e]
    changed = [e for e in entries if not e.startswith("!! ")]
    if changed:
        return (f"the tree is not clean ({len(changed)} changed or untracked: "
                f"{changed[0].strip()}{', ...' if len(changed) > 1 else ''})")
    if site:
        prefix = _out(path, "rev-parse", "--show-prefix")
        if prefix is None:
            return "git cannot name the site directory's prefix"
        read = [e[3:] for e in entries if e.startswith("!! ") and (
            (e[3:].startswith(prefix) and layout_reads(e[3:][len(prefix):]))
            or shared.reads(e[3:]))]
        if read:
            return (f"git ignores {read[0]}{', ...' if len(read) > 1 else ''}, a file the "
                    "site's readers read; the run reads the commit only, so commit it or "
                    "remove it")
        # HEAD's tree first (a committed link), then the disk (ignored ones too).
        if os.path.islink(path):
            return f"{path} is a link; name the site directory by its own path"
        for pre in (prefix, *shared.prefixes):
            if problem := _site_tree(path, pre) or _site_links(path, pre):
                return problem
    return None


def _site_links(path: str, prefix: str) -> str | None:
    """No link on disk under the directory at `prefix`, ignored or not, `public/` and dot
    directories included, and none on the way from the checkout's top to it: the store and
    the gate read and write the worktree's `public/`, and a link there leads outside it
    (decision 48, ruling 5). The git directory is git's own and not walked."""
    top = _out(path, "rev-parse", "--show-toplevel")
    if top is None:
        return "git cannot name the checkout's top directory"
    site = top
    for part in [p for p in prefix.split("/") if p]:
        site = os.path.join(site, part)
        if os.path.islink(site):
            return f"{site} is a link; the way to the site directory holds no links"
    failed: list[OSError] = []
    for root, dirs, files in os.walk(site, onerror=failed.append, followlinks=False):
        if root == site and site == top:
            dirs[:] = [d for d in dirs if d != ".git"]
            files = [f for f in files if f != ".git"]
        dirs.sort()
        for name in sorted(dirs + files):
            full = os.path.join(root, name)
            if os.path.islink(full):
                rel = os.path.relpath(full, site)
                return (f"{rel} is a link; links are not allowed in a site, ignored or not "
                        "(its store and gate read and write the directory itself)")
    if failed:
        return f"the site directory cannot be walked ({failed[0]})"
    return None


def _site_tree(path: str, prefix: str) -> str | None:
    """The site directory in HEAD's tree: no link (G3) and no attribute that converts a
    file between blob and worktree (G6). The index equals HEAD after a clean status, so
    the index's attributes (`--cached`; `--source` needs git 2.40) are HEAD's."""
    if problem := path_refusal(prefix):
        return f"the site directory's path in the checkout: {problem}"
    # --full-tree: in a subdirectory ls-tree would filter the subtree's paths by the cwd.
    listed = _entries(path, "ls-tree", "-r", "-z", "--full-tree", f"HEAD:{prefix}")
    if isinstance(listed, str):
        return listed
    names = []
    for entry in listed:
        meta, _, name = entry.partition("\t")
        if meta.startswith("120000 "):
            return (f"{prefix}{name} is a link; a site holds no links (the run reads the "
                    "commit, and a link points outside it)")
        names.append(name)
    attrs = _git(path, "check-attr", "-z", "--cached", "--stdin", *ATTRIBUTES,
                 stdin="".join(f"{n}\0" for n in names).encode())
    if attrs.returncode != 0:
        return f"git check-attr failed: {attrs.stderr.strip()}"
    fields = attrs.stdout.split("\0")
    for name, attr, value in zip(fields[0::3], fields[1::3], fields[2::3], strict=False):
        if value not in _PASSING:
            return (f"{prefix}{name} has the attribute {attr}={value} (.gitattributes): the "
                    "file in the worktree may differ from the commit while git status says "
                    "clean; drop the attribute for site files")
    return None


def checkout_refusal(path: str | os.PathLike, role: str,
                     shared: Shared | None = None) -> str | None:
    """Why the `role` checkout (site or product) at `path` may not converge, or None. A
    site checkout gets the site rules too (ignored files read, links, attributes), over the
    site directory and what it reads beside it (`shared`)."""
    text = os.fspath(path)
    try:
        problem = _rule(text, site=role == "site", shared=shared or Shared())
    except _Hung as exc:
        problem = str(exc)
    if problem is None:
        return None
    return f"the {role} checkout {text} is refused: {problem}; {_GUARD}"


def pinned(before: str | None, after: str | None, branch: str | None) -> str | None:
    """Why the commit read before and after a check is not one commit on `main`, or None."""
    if before is None or not HEX.fullmatch(before):
        return f"HEAD is unreadable ({before!r})"
    if after != before:
        return (f"HEAD moved from {before} to {after or 'nothing'} during the check; a "
                "commit made while the run checks is a refusal, not a race")
    if branch != f"refs/heads/{BRANCH}":
        return f"HEAD left branch {BRANCH} during the check ({branch or 'detached'})"
    return None


def _head(path: str) -> tuple[str | None, str | None]:
    return (_out(path, "rev-parse", "--verify", "-q", "HEAD^{commit}"),
            _out(path, "symbolic-ref", "-q", "HEAD"))


def checked_commit(path: str | os.PathLike, role: str = "site", *,
                   during: Callable[[], None] | None = None,
                   shared: Shared | None = None) -> str:
    """The commit the check vouched for: HEAD read before and after the whole check, the
    same commit on main both times, or Refused. Every reader of the run then reads this
    commit (the snapshot), never the worktree. `during` runs between the check and the
    second read (a test moves HEAD there); `shared` as for `checkout_refusal`."""
    text = os.fspath(path)
    try:
        before = _head(text)[0]
        refusal = checkout_refusal(text, role, shared)
        if refusal is not None:
            raise Refused(refusal)
        if during is not None:
            during()
        after, branch = _head(text)
    except _Hung as exc:
        raise Refused(f"the {role} checkout {text} is refused: {exc}; {_GUARD}") from None
    if problem := pinned(before, after, branch):
        raise Refused(f"the {role} checkout {text} is refused: {problem}; {_GUARD}")
    return before


def freshness(path: str | os.PathLike) -> tuple[str, str | None]:
    """The checkout's `main` against its upstream, read with one ls-remote (network, no
    fetch, nothing written): the line and its fix, None when nothing is to fix. The remote is
    the checkout's own, which its worktrees share with agents: only ssh or a local path is
    contacted, and a checkout config that rewrites URLs or allows another protocol is not
    contacted at all. The account's own URL rewrites and ssh command apply (`remote_env`)."""
    text = os.fspath(path)
    try:
        remote = _out(text, "config", "--get", f"branch.{BRANCH}.remote")
        merge = _out(text, "config", "--get", f"branch.{BRANCH}.merge")
        if not remote or not merge or remote == ".":
            return f"{BRANCH} has no upstream: freshness not checked", None
        reach = remote_env(text, os.environ)
        named = _git(text, "remote", "get-url", remote, env=reach)
        url = (named.stdout.strip() if named.returncode == 0 else "") or "no URL"
        upstream = f"{remote}/{merge.removeprefix('refs/heads/')}"
        where = f"remote {url}, upstream {upstream}"
        listed = _git(text, "config", "--list", "-z")
        keys = [e.split("\n", 1)[0] for e in listed.stdout.split("\0") if e]
        if found := [k for k in keys if k.lower().startswith(REMOTE_KEYS)]:
            return (f"{where}, not contacted: its config sets {found[0]}, which could make "
                    "the read run a program"), f"remove {found[0]} from the checkout's config"
        tip = _git(text, "ls-remote", UPLOAD_PACK, remote, merge, config=REMOTE_CONFIG,
                   env=reach)
        head = _out(text, "rev-parse", "HEAD")
        if tip.returncode != 0 or head is None:
            return (f"{where}, not reached (ls-remote): {tip.stderr.strip()}",
                    "check the network and the remote's URL")
        if not tip.stdout.split():
            return f"{where}: the remote has no {merge}", f"push {BRANCH} to {remote}"
        state = relation(lambda *args: _git(text, *args), head, tip.stdout.split()[0])
    except _Hung as exc:
        return f"freshness unknown: {exc}", "check the network and the remote"
    except SecretError as exc:
        return f"freshness unknown: {exc}", "correct this account's git configuration"
    line = f"{where}, {state} (ls-remote)"
    if state == "fresh":
        return line, None
    if state.startswith("behind"):
        return line, f"git -C {text} pull --ff-only, then check again"
    return line, (f"bring {BRANCH} in line with {upstream} (the controllers converge what "
                  "the remote's main holds)")


def commit_time(path: str | os.PathLike, commit: str) -> str:
    """The committer time of `commit`, UTC to the second (`YYYY-MM-DDTHH:MM:SSZ`): what the
    run hands its bindings as `Site.as_of`, stable while the pinned commit stays."""
    try:
        seconds = _out(os.fspath(path), "log", "-1", "--format=%ct", commit)
    except _Hung as exc:
        raise Refused(f"the time of the site commit {commit}: {exc}") from None
    if seconds is None or not seconds.isdigit():
        raise Refused(f"the time of the site commit {commit} is unreadable ({seconds!r})")
    return datetime.fromtimestamp(int(seconds), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def worktree_commit(path: str | os.PathLike) -> tuple[str | None, str | None]:
    """For a reader of the working tree: (HEAD, None) where the checkout holds exactly that
    commit, `.cache/` aside; else HEAD or None, with why the tree is not it."""
    text = os.fspath(path)
    try:
        head = _out(text, "rev-parse", "--verify", "-q", "HEAD^{commit}")
        if head is None:
            return None, "no git checkout with a commit"
        if problem := _programs(text):
            return head, f"not compared: {problem}"
        listed = _git(text, "status", "--porcelain", "--untracked-files=all", "--",
                      ":/", ":(top,exclude,glob)**/.cache/**")
    except _Hung as exc:
        return None, str(exc)
    if listed.returncode != 0:
        return head, f"git status failed: {listed.stderr.strip()}"
    return head, "the checkout holds uncommitted changes" if listed.stdout else None


def prefix(path: str | os.PathLike) -> str | None:
    """The directory's path inside its checkout, `/`-terminated, empty at the top."""
    try:
        return _out(os.fspath(path), "rev-parse", "--show-prefix")
    except _Hung:
        return None


def toplevel(path: str | os.PathLike) -> str | None:
    """The checkout's top directory, read the same hermetic way; None outside a checkout
    or when git does not answer in time."""
    try:
        return _out(os.fspath(path), "rev-parse", "--show-toplevel")
    except _Hung:
        return None

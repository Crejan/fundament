#!/usr/bin/env python3
"""PreToolUse hook on Bash: refuse the git operations no agent may run.

Reads the hook payload on stdin and exits 2 (block, reason on stderr) when
the command would:

- skip the hooks: --no-verify or an abbreviation of it, -n of commit and am (alone
  or in a group of short flags); on a command that runs hooks, a hooks path set on
  the command line (-c or --config-env of core.hooksPath or of an included file) or
  any GIT_CONFIG* variable in its environment prefix or exported before it in the
  same command; or write core.hooksPath with git config;
- commit, merge, pull, rebase, reset, switch, checkout, cherry-pick, revert, am,
  apply, stash or filter-branch inside the ROOT checkout, which stays on
  agent/main, or there move, delete or rename a branch (branch, update-ref,
  symbolic-ref, a fetch refspec onto a local branch);
- commit, merge, pull, rebase, reset, cherry-pick, revert, am, filter-branch or
  switch branches in any checkout whose current branch is main;
- from anywhere, write, delete or rename main: update-ref, symbolic-ref,
  branch -f/-d/-m/-C, checkout -B, switch -C, worktree add -B, a fetch, pull or
  push refspec onto it; or run update-ref --stdin, whose refs the guard cannot
  see;
- outside a Gas City session only: push, or add, remove, move, prune, lock or
  unlock a worktree;
- in a Gas City session only: create, move, delete or push one of the operator's
  other refs, which are the tags, the release branches and wip/*. The repository
  names no release branch; the guard takes `release`, `release/...` and
  `release-...` for one. main counts as one of these branches there, so that it is
  not created or moved by its name either. Refused there:

    tag                  every use that does not list or verify
    branch               create, -f, -d, -m, -c onto or of one
    checkout, switch,    -b, -B, -c, -C, --create, --orphan naming one; one made
    worktree add         from a remote's by its name, --track or a worktree path
    stash branch         naming one
    rebase               naming one as the branch to rebase
    commit, merge, pull, while one is checked out, as on main
    rebase, reset, cherry-pick, revert, am, filter-branch
    update-ref           of one, or of HEAD while one is checked out
    symbolic-ref         writing one, or pointing a ref at one
    fetch, pull          a refspec onto one; fetch --prune-tags, -P
    push                 onto or deleting one; --tags, --follow-tags, `tag <name>`;
                         a local tag by its name

  Listing, reading, branching off one and `fetch --tags` pass. Not seen: the
  branches `rebase --update-refs` moves, `filter-branch --tag-name-filter`,
  refspecs and followTags from the config, and the deletion on a remote of a tag
  that this repository does not have.

`cd <dir> &&` and `VAR=x`/`env` prefixes are followed, newlines split commands
and redirections are dropped. Subshells, `sh -c '...'`, aliases, variables and
`--git-dir` are not looked into, and the checked-out branch is the one before the
command runs: the guard is a tripwire, not a wall. A heredoc line that reads like
a git command is inspected too: a false refusal is the safe direction. For the
hooks, each command is also read as the shell's quoting ends it. A hooks path
already in a config file, and a hook file changed or removed, are not seen.

A Gas City session (GC_SESSION_ID in the hook's environment) may push and change
worktrees, though not onto the operator's refs: a polecat works in a worktree of its own and
pushes its branch to the guest-local origin, and the refinery lands it there from
a worktree of its own. Nothing lands in the root checkout. The rest is refused to
it too.

Everything else passes, and so does a hook payload that is no JSON: a guard that
blocks on its own confusion wedges the session, and the worst a pass can do here
is what the landing check and the operator catch.

The one exception is git itself: where the guard needs git's answer (is this the
root checkout, which branch is checked out) and gets none (timeout, error, git
missing), it blocks the command and says so, so the person can run it again.
An empty answer is never read as "not this case".
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SPLIT_RE = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
REDIRECT_RE = re.compile(r"\d*(?:>>?|<)(.*)")
BRANCH_DELETE = {"-d", "-D", "--delete"}
BRANCH_RENAME = {"-m", "-M", "--move"}
BRANCH_COPY = {"-c", "-C", "--copy"}
BRANCH_FORCE = {"-f", "--force"}
# What moves, deletes or renames a branch that is there.
BRANCH_MOVES = BRANCH_DELETE | BRANCH_RENAME | BRANCH_FORCE | {"-C"}
# Short flags of `git branch` written as one, none of which takes a value.
BRANCH_CLUSTER_RE = re.compile(r"-[acCdDfimMqrv]{2,}")
# The option that resets a branch it names, whether or not the branch is there.
FORCE_CREATE_RE = {"checkout": re.compile(r"-[qfm]*B(.*)"),
                   "switch": re.compile(r"(?:-[qfm]*C|--force-create=?)(.*)"),
                   "worktree": re.compile(r"-[qf]*B(.*)")}
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace",
                     "--config-env", "--attr-source"}
MAIN_BLOCKED = {"commit", "merge", "pull", "rebase", "reset", "cherry-pick", "revert",
                "am", "filter-branch"}
ROOT_ONLY_VERBS = MAIN_BLOCKED | {"switch", "checkout", "stash", "apply"}
WORKTREE_BLOCKED = {"add", "remove", "move", "prune", "lock", "unlock"}
INTEGRATION = "agent/main"
# The operator's refs besides main: tags, release branches, wip/*. A release branch
# has no name in this repository, so the usual spellings all count.
OPERATOR_PREFIXES = ("refs/tags/", "refs/heads/wip/", "refs/heads/release/",
                     "refs/heads/release-")
# The option that creates or resets the branch it names.
CREATE_RE = {"checkout": re.compile(r"(?:-[qfmtl]*[bB]|--orphan=?)(.*)"),
             "switch": re.compile(r"(?:-[qfmt]*[cC]|--(?:force-)?cr(?:e(?:a(?:te?)?)?)?=?|"
                                  r"--orphan=?)(.*)"),
             "worktree": re.compile(r"-[qf]*[bB](.*)")}
TRACK_RE = re.compile(r"-[qfm]*t|--track(?:=.*)?")
# With one of these `git branch <name>` lists or configures, and creates nothing.
BRANCH_NO_CREATE = {"-l", "--list", "--contains", "--no-contains", "--merged",
                    "--no-merged", "--points-at", "--show-current", "-u",
                    "--set-upstream-to", "--unset-upstream", "--edit-description"}
# With one of these `git tag` lists or verifies.
TAG_READS_RE = re.compile(r"-i?[lv]|-i?l?n\d*|--(?:list|verify|contains|no-contains|"
                          r"merged|no-merged|points-at)(?:=.*)?")
# The commands that run a hook before they record or send commits.
HOOKED = {"commit", "merge", "pull", "rebase", "cherry-pick", "revert", "am", "push"}
# git reads -n as --no-verify for these two only (merge, pull, rebase: no diffstat;
# cherry-pick, revert: no commit; push: dry run). Per verb: the short options whose
# value is the rest of the word or else the next one, and those that take only the
# rest.
SHORT_NO_VERIFY = {"commit": ("mFCct", "uS"), "am": ("Cp", "S")}
CONFIG_WRITES = {"set", "unset", "--unset", "--unset-all", "--add", "--replace-all"}


# A loaded guest answers slowly; the hook's own limit (60 s) is the ceiling, and a
# segment asks git once at most before it is refused.
GIT_TIMEOUT = 30


class NoAnswer(Exception):
    """git gave no answer the guard can read: timeout, git missing, or an error."""


def git(cwd: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """git's answer; an exit code outside `ok` is no answer."""
    try:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                              text=True, check=False, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"git {args[0]} did not answer in {GIT_TIMEOUT} s") from None
    except OSError as e:
        raise NoAnswer(f"git {args[0]} could not run: {e.strerror or e}") from None
    if done.returncode not in ok:
        lines = done.stderr.strip().splitlines()
        raise NoAnswer(f"git {args[0]} failed with {done.returncode}"
                       + (f": {lines[-1]}" if lines else ""))
    return done


def is_root_checkout(cwd: Path) -> bool:
    """True inside the main worktree of a repository (not a linked worktree)."""
    out = git(cwd, "rev-parse", "--path-format=absolute", "--git-dir",
              "--git-common-dir").stdout.split("\n")
    if len(out) < 2 or not out[0]:
        raise NoAnswer("git rev-parse returned no git directory")
    return out[0] == out[1]


def current_branch(cwd: Path) -> str:
    """The checked-out branch; empty on a detached HEAD."""
    return git(cwd, "branch", "--show-current").stdout.strip()


def switches_branch(verb: str, rest: list[str], repo: Path) -> bool:
    """switch always; checkout with -b/-B/--detach or a ref not followed by paths."""
    if verb == "switch":
        return True
    if verb != "checkout":
        return False
    if any(a in ("--detach", "--orphan") or re.match(r"-[qfm]*[bB]", a) for a in rest):
        return True
    if "--" in rest:
        k = rest.index("--")
        if rest[k + 1:]:
            return False  # restores paths from a tree-ish
        rest = rest[:k]
    return any(not a.startswith("-") and (a == "-" or is_commit(repo, a)) for a in rest)


def is_commit(repo: Path, name: str) -> bool:
    """Exit 1 of --quiet is git's answer "no such commit"; any other failure is none."""
    return git(repo, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}",
               ok=(0, 1)).returncode == 0


def positionals(args: list[str]) -> list[str]:
    return [a for a in args if not a.startswith("-")]


def full_ref(name: str) -> str:
    """The ref a refspec's destination names."""
    if name.startswith("refs/"):
        return name
    if name.startswith(("heads/", "remotes/", "tags/")):
        return f"refs/{name}"
    return f"refs/heads/{name}"


def takes_in_main(ref: str) -> bool:
    """True where a destination, a pattern perhaps, is or covers main."""
    return fnmatch.fnmatchcase("refs/heads/main", full_ref(ref))


def fetched_refs(rest: list[str]) -> list[str]:
    """The refs the refspecs of a fetch or pull write. The first positional is the
    repository."""
    specs = positionals(rest)[1:]
    specs += [a.partition("=")[2] for a in rest if a.startswith("--refmap=")]
    return [full_ref(dst) for src, _, dst in (s.partition(":") for s in specs)
            if dst and not src.startswith("^")]


def fetched_branches(rest: list[str]) -> list[str]:
    """The local branches a fetch or pull writes."""
    return [r for r in fetched_refs(rest)
            if r.startswith("refs/heads/") or takes_in_main(r)]


def push_writes_main(rest: list[str], repo: Path) -> bool:
    """True where a push writes or deletes main on the other side, whatever the remote."""
    if {"--all", "--branches", "--mirror"} & set(rest):
        return True
    specs = positionals(rest)[1:]
    if not specs:
        return current_branch(repo) == "main"
    for spec in specs:
        src, colon, dst = spec.lstrip("+").partition(":")
        if not colon:
            dst = current_branch(repo) if src == "HEAD" else src
        elif not src and not dst:
            return True  # ":" pushes every branch both sides have, main among them
        if dst and takes_in_main(dst):
            return True
    return False


def branch_flags(rest: list[str]) -> set[str]:
    flags = set()
    for a in rest:
        flags |= {f"-{c}" for c in a[1:]} if BRANCH_CLUSTER_RE.fullmatch(a) else {a}
    return flags


def branch_written(rest: list[str], repo: Path) -> list[str]:
    """The branch names a `git branch` moves, deletes or renames."""
    flags, names = branch_flags(rest), positionals(rest)
    if flags & BRANCH_DELETE:
        return names
    if flags & BRANCH_RENAME:
        # With one name it is the checked-out branch that is renamed to it.
        return names + [current_branch(repo)] if len(names) == 1 else names
    if flags & BRANCH_COPY:
        return names[-1:]
    return names[:1] if flags & BRANCH_FORCE else []


def named_by(patterns: dict, verb: str, rest: list[str]) -> list[str]:
    """The branch names the option of `patterns` for this verb is given."""
    pattern = patterns.get(verb)
    names = []
    for i, a in enumerate(rest):
        if pattern and (m := pattern.fullmatch(a)):
            names += [m[1]] if m[1] else rest[i + 1:i + 2]
    return names


def moves_a_ref(verb: str, rest: list[str]) -> bool:
    """The plumbing and the fetch that move a branch of the checkout they run in."""
    if verb == "update-ref":
        return True
    if verb == "symbolic-ref":  # one name reads, a second one or --delete writes
        return len(positionals(rest)) > 1 or bool({"-d", "--delete"} & set(rest))
    return verb == "fetch" and bool(fetched_branches(rest))


def operators(ref: str) -> bool:
    """True where a destination is, or as a pattern covers, a tag, a release branch
    or a wip/ branch."""
    head, star, _ = full_ref(ref).partition("*")
    if star:
        return any(p.startswith(head) or head.startswith(p) for p in OPERATOR_PREFIXES)
    return head == "refs/heads/release" or head.startswith(OPERATOR_PREFIXES)


def operators_branch(name: str) -> bool:
    return name == "main" or operators(f"refs/heads/{name}")


def without_values(args: list[str], options: set[str]) -> list[str]:
    """`args` without the word that gives one of `options` its value."""
    words = iter(args)
    out = []
    for word in words:
        out.append(word)
        if word in options:
            next(words, None)
    return out


def writes_a_tag(rest: list[str]) -> bool:
    words = without_values(rest, {"--sort", "--format", "-m", "--message", "-F", "--file"})
    return not any(map(TAG_READS_RE.fullmatch, words)) and bool(positionals(words))


def branch_changed(rest: list[str], repo: Path) -> list[str]:
    """The branch names a `git branch` creates, moves, deletes or renames."""
    flags = branch_flags(rest)
    if flags & (BRANCH_MOVES | BRANCH_COPY):
        return branch_written(rest, repo)
    if {f.partition("=")[0] for f in flags} & BRANCH_NO_CREATE:
        return []
    return positionals(without_values(rest, {"--sort", "--format"}))[:1]


def made_by_name(verb: str, rest: list[str], repo: Path) -> list[str]:
    """The branches checkout, switch and worktree add create without an option that
    names them: from --track, from a remote's branch, from a worktree's path."""
    if verb == "worktree":
        if rest[:1] != ["add"]:
            return []
        rest = rest[1:]
    elif verb not in ("checkout", "switch"):
        return []
    if named_by(CREATE_RE, verb, rest) or {"--detach", "-d", "--"} & set(rest):
        return []
    names = positionals(without_values(rest, {"--reason"}))
    if verb == "worktree":
        if len(names) == 1:
            return [Path(names[0]).name]
        names = names[1:]
    if any(map(TRACK_RE.fullmatch, rest)):
        return [n.removeprefix("refs/").removeprefix("remotes/").partition("/")[2]
                for n in names]
    # git guesses the remote's branch only for a lone name that no local branch has.
    if len(names) != 1 or not operators_branch(names[0]) \
            or is_commit(repo, f"refs/heads/{names[0]}"):
        return []
    remote = git(repo, "for-each-ref", "--count=1", f"refs/remotes/*/{names[0]}")
    return names if remote.stdout.strip() else []


def rebased(rest: list[str]) -> list[str]:
    """The branch a rebase names to be rebased, which need not be checked out."""
    words = without_values(rest, {"--onto", "-x", "--exec", "-s", "--strategy", "-X",
                                  "--strategy-option"})
    return positionals(words)[0 if "--root" in words else 1:]


def push_writes_operators(rest: list[str], repo: Path) -> bool:
    """True where a push writes or deletes a tag, a release branch or wip/* there."""
    if {"--tags", "--follow-tags"} & set(rest):
        return True
    words = without_values(rest, {"-o", "--push-option", "--receive-pack", "--exec"})
    specs = positionals(words)[1:]
    if "tag" in specs:
        return True
    if not specs:
        return operators_branch(current_branch(repo))
    for spec in specs:
        src, colon, dst = spec.lstrip("+").partition(":")
        if not colon:
            dst = current_branch(repo) if src in ("HEAD", "@") else src
        if not dst:
            continue
        if operators(dst):
            return True
        if dst.startswith("refs/"):
            continue
        # git completes a short destination to a tag where one of that name is
        # there, or where what is pushed is a tag.
        if src.startswith(("refs/tags/", "tags/")) or any(
                is_commit(repo, f"refs/tags/{n}") for n in (src, dst) if n):
            return True
    return False


def operator_writes(repo: Path, verb: str, rest: list[str]) -> bool:
    """True where a command creates, moves, deletes or pushes a ref of the operator's.
    main is seen here only as a branch named or checked out; what writes its ref is
    refused in every session."""
    if verb == "push":
        return push_writes_operators(rest, repo)
    if verb == "tag":
        return writes_a_tag(rest)
    if verb == "branch":
        return any(map(operators_branch, branch_changed(rest, repo)))
    if verb == "stash":
        return rest[:1] == ["branch"] and any(map(operators_branch, rest[1:2]))
    if verb in ("update-ref", "symbolic-ref"):
        names = positionals(without_values(rest, {"-m"}))
        if verb == "update-ref":
            names = names[:1]
        elif not moves_a_ref(verb, rest):
            return False
        return any(n.startswith("refs/") and operators(n) for n in names) or (
            "HEAD" in names and operators_branch(current_branch(repo)))
    # git takes an abbreviation of a long option, here down to --prune-t.
    if verb == "fetch" and any(
            len(a) >= len("--prune-t") and "--prune-tags".startswith(a)
            or re.fullmatch(r"-[a-z46]*P[a-zP]*", a) for a in rest):
        return True
    if verb in ("fetch", "pull") and any(map(operators, fetched_refs(rest))):
        return True
    named = named_by(CREATE_RE, verb, rest) + made_by_name(verb, rest, repo)
    if verb == "rebase":
        named += rebased(rest)
    return any(map(operators_branch, named)) or (
        verb in MAIN_BLOCKED and operators_branch(current_branch(repo)))


def without_redirects(tokens: list[str]) -> list[str]:
    """`2>&1` or `> file` is the shell's, not a name git is given."""
    out, skip = [], False
    for token in tokens:
        if skip:
            skip = False
        elif m := REDIRECT_RE.fullmatch(token):
            skip = not m[1]
        else:
            out.append(token)
    return out


def line_words(command: str) -> list[tuple[list[str], bool]]:
    """(words, well quoted) of every command, split at every newline and operator."""
    out = []
    for line in command.splitlines():
        for part in SPLIT_RE.split(line.strip()):
            try:
                out.append((shlex.split(part), True))
            except ValueError:
                out.append((part.split(), False))
    return out


def quoted_words(command: str) -> list[list[str]] | None:
    """The words of every command as the shell's quoting ends it: a `;` or a line
    break inside a message ends none. None where the quoting cannot be read."""
    lex = shlex.shlex(command.replace("\\\n", ""), posix=True, punctuation_chars=";&|\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    out: list[list[str]] = [[]]
    try:
        for word in lex:
            if set(word) <= set(";&|\n") and word != "&":  # a lone & is of 2>&1
                out.append([])
            else:
                out[-1].append(word)
    except ValueError:
        return None
    return out


def git_calls(commands: list[list[str]], cwd: Path) -> list[tuple[Path, list[str], list[str]]]:
    """(cwd, names set in its environment, arguments) of every git invocation; a
    `cd` command moves later cwds."""
    out = []
    prev = cwd
    exported: list[str] = []
    for words in commands:
        tokens, assigned = list(words), []
        if tokens and tokens[0] == "env":
            tokens.pop(0)
            while tokens and (tokens[0].startswith("-") or "=" in tokens[0]):
                if tokens[0] in ("-u", "--unset", "-C", "--chdir"):
                    del tokens[0]
                assigned += tokens[:1]
                del tokens[:1]
        while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
            assigned.append(tokens.pop(0))
        if tokens and tokens[0] == "export":
            exported += tokens[1:]
        elif tokens and tokens[0] == "cd":
            arg = tokens[1] if len(tokens) > 1 else "."
            target = prev if arg == "-" else (cwd / Path(arg).expanduser()).resolve()
            if target.is_dir():  # else keep the cwd: never lose the attribution
                prev, cwd = cwd, target
        elif tokens and os.path.basename(tokens[0]) == "git":
            names = [a.partition("=")[0] for a in exported + assigned]
            out.append((cwd, names, without_redirects(tokens[1:])))
    return out


def parse(args: list[str], cwd: Path) -> tuple[Path, str, list[str]]:
    """(repo dir, verb, verb args) of one git invocation."""
    repo = cwd
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in GLOBAL_WITH_VALUE and i + 1 < len(args):
            if args[i] == "-C":
                repo = (repo / Path(args[i + 1]).expanduser()).resolve()
            i += 2
        elif args[i].startswith("-C") and len(args[i]) > 2:
            repo = (repo / Path(args[i][2:]).expanduser()).resolve()
            i += 1
        else:
            i += 1
    if i >= len(args):
        return repo, "", []
    return repo, args[i], args[i + 1:]


def skipping_option(verb: str, rest: list[str]) -> str:
    """The word among a command's options that skips its hooks; empty if none."""
    short = SHORT_NO_VERIFY.get(verb)
    words = iter(rest)
    for word in words:
        if word == "--":
            break
        if word.startswith("--"):
            # git takes an abbreviation of a long option where it is unambiguous.
            if len(word) >= len("--no-v") and "--no-verify".startswith(word):
                return word
            if word in ("--message", "--file"):
                next(words, None)  # a message that begins with a dash is no option
        elif word.startswith("-") and short:
            takes_value, takes_rest = short
            for k, flag in enumerate(word[1:], 1):
                if flag == "n":
                    return word
                if flag in takes_value and k == len(word) - 1:
                    next(words, None)
                if flag in takes_value + takes_rest:
                    break
    return ""


def config_overrides(options: list[str]) -> list[str]:
    """The settings among git's global options that set the hooks path, themselves
    or through a file they include."""
    found = []
    for i, word in enumerate(options):
        flag, _, value = word.partition("=")
        if word in ("-c", "--config-env"):
            flag, value = word, "".join(options[i + 1:i + 2])
        if flag == "-c":
            key = value.partition("=")[0].lower()
        elif flag == "--config-env":
            key = value.rpartition("=")[0].lower()
        else:
            continue
        if key in ("core.hookspath", "include.path") or (
                key.startswith("includeif.") and key.endswith(".path")):
            found.append(f"{flag} {value}")
    return found


def writes_hooks_path(rest: list[str]) -> bool:
    """True where `git config` sets or removes core.hooksPath; reading it passes."""
    for i, word in enumerate(rest):
        if word.lower() == "core.hookspath":
            return bool(CONFIG_WRITES & set(rest)) or len(positionals(rest[i:])) > 1
    return False


def hook_reasons(assigned: list[str], args: list[str]) -> list[str]:
    """Why one git invocation would run without the hooks. Asks git nothing."""
    _, verb, rest = parse(args, Path("."))
    ways = ["--no-verify"] if "--no-verify" in args else []
    if verb in HOOKED:
        word = skipping_option(verb, rest)
        if word and word != "--no-verify":
            ways.append(f"git {verb} {word}")
        ways += config_overrides(args[:len(args) - len(rest) - 1])
        ways += [f"{name} set for git {verb}" for name in assigned
                 if name.startswith("GIT_CONFIG")]
    elif verb == "config" and writes_hooks_path(rest):
        ways.append("git config core.hooksPath")
    why = "skips the hooks; the hooks are the contract, fix what they report"
    return [f"{way}: {why}" for way in ways]


def segment_reasons(seg_cwd: Path, args: list[str], city: bool) -> list[str]:
    reasons = []
    repo, verb, rest = parse(args, seg_cwd)
    if city and operator_writes(repo, verb, rest):
        reasons.append(f"git {verb}: main, tags, release branches and wip/* are the "
                       "operator's; no agent creates, moves, deletes or pushes one")
    if verb == "push":
        if not city:
            reasons.append("git push: only a Gas City session pushes; outside one the "
                           "operator does")
        elif push_writes_main(rest, repo):
            reasons.append("git push onto main: main is the operator's; push a branch "
                           "of your own")
    if verb == "worktree" and rest and rest[0] in WORKTREE_BLOCKED and not city:
        reasons.append(f"git worktree {rest[0]}: only a Gas City session changes "
                       "worktrees; outside one the operator does")
    if verb == "branch" and BRANCH_MOVES & branch_flags(rest):
        if is_root_checkout(repo):
            reasons.append(f"git branch {rest[0]} in the root checkout: no branch is "
                           "moved, deleted or renamed from there")
    if verb in ("update-ref", "symbolic-ref") and (
            "refs/heads/main" in rest
            or ("HEAD" in rest and current_branch(repo) == "main")):
        reasons.append(f"git {verb} on main: main moves only by the operator's merge")
    if verb == "update-ref" and "--stdin" in rest:
        reasons.append("git update-ref --stdin: the guard cannot see which refs it "
                       "moves; name the ref on the command line")
    if verb == "branch" and "main" in branch_written(rest, repo):
        reasons.append("git branch on main: main moves only by the operator's merge")
    if "main" in named_by(FORCE_CREATE_RE, verb, rest):
        reasons.append(f"git {verb} resets main: main moves only by the operator's merge")
    if verb in ("fetch", "pull") and any(map(takes_in_main, fetched_branches(rest))):
        reasons.append(f"git {verb} onto main: main moves only by the operator's merge")
    if verb in ROOT_ONLY_VERBS and is_root_checkout(repo):
        reasons.append(f"git {verb} in the root checkout: it stays on {INTEGRATION}; "
                       "work in a worktree on a branch of your own")
    elif moves_a_ref(verb, rest) and is_root_checkout(repo):
        reasons.append(f"git {verb} in the root checkout: no branch is moved from there")
    # Only the verbs that move a branch ask which one is checked out: git status and
    # the like never wait on git here.
    elif (verb in MAIN_BLOCKED or verb in ("switch", "checkout")) \
            and current_branch(repo) == "main":
        if verb in MAIN_BLOCKED:
            reasons.append(f"git {verb} on main: main moves only when the operator "
                           f"takes {INTEGRATION} into it; work on a branch of your own")
        elif switches_branch(verb, rest, repo):
            reasons.append(f"git {verb} from main: this checkout stays on main")
    return reasons


def check(command: str, cwd: Path, city: bool = False) -> list[str]:
    reasons = []
    lines = line_words(command)
    for seg_cwd, _, args in git_calls([words for words, _ in lines], cwd):
        try:
            reasons += segment_reasons(seg_cwd, args, city)
        except NoAnswer as e:
            # Stop at the first: one dead git must not cost a timeout per segment.
            reasons.append(f"could not ask git ({e}); refused because the guard "
                           "cannot tell whether this is allowed, run it again")
            break
    # The hooks are judged on whole commands too: split at a `;` inside a message,
    # the flags behind it are lost, and a half-quoted piece reads text as flags.
    whole = quoted_words(command)
    pieces = [words for words, quoted in lines if quoted or whole is None]
    for commands in (whole or [], pieces):
        for _, assigned, args in git_calls(commands, cwd):
            reasons += hook_reasons(assigned, args)
    return list(dict.fromkeys(reasons))


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    command = data.get("tool_input", {}).get("command", "")
    if not command or "git" not in command:
        return 0
    cwd = Path(data.get("cwd") or os.getcwd())
    reasons = check(command, cwd, city=bool(os.environ.get("GC_SESSION_ID")))
    if not reasons:
        return 0
    sys.stderr.write("Blocked:\n" + "\n".join(f"  {r}" for r in reasons) + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())

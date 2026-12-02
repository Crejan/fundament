"""Whose store a controller opens under a site's key.

The key (`SiteView.key`) is the site's name and base domain. Two repositories may still hold a
site of one key, so the settings file names the repository the store belongs to, by its root
commit: the same in every clone and worktree of a repository, another in any other.

    [site]
    repository = "<root commit>"

`init-store` records it; for a store made elsewhere the operator appends it. A guard against a
mix-up, not a boundary: whoever writes the settings file writes the line. Nothing here moves or
removes a store; every refusal prints the operator's commands. The run state and the converge
settings go by the same key and ask the same record (`belongs`).
"""

from __future__ import annotations

import os
import shlex
from collections.abc import Mapping
from pathlib import Path

from .errors import OperatorStep, StoreDenied
from .provider import Provider, outside_sandbox
from .settings import OWNER, OWNER_KEY, load_settings, recorded_owner, settings_path
from .site import SiteView

Moves = list[tuple[Path, Path]]


def root_commit(directory: str | os.PathLike) -> str:
    """The root commit of the repository holding `directory`, by first parents: a history
    merged in later does not change it. StoreDenied where git names none."""
    from .gitcrypt import _Git

    git = _Git(Path(directory))
    # A partial clone must not fetch, a graft must not move the root.
    plain = {"GIT_NO_LAZY_FETCH": "1", "GIT_GRAFT_FILE": os.devnull}
    shallow = git.run("rev-parse", "--is-shallow-repository", check=False, env=plain)
    if shallow.stdout.strip() == "true":
        raise StoreDenied(f"{directory}: a shallow clone does not hold its repository's root "
                          f"commit; run git -C {shlex.quote(str(directory))} fetch --unshallow")
    found = git.run("rev-list", "--max-parents=0", "--first-parent", "HEAD", check=False,
                    env=plain)
    root = found.stdout.strip()
    if found.returncode != 0 or not root:
        raise StoreDenied(f"{directory}: git names no root commit ({found.stderr.strip()}); a "
                          "site's store belongs to the repository the site is committed in")
    return root


def record(view: SiteView) -> None:
    """init-store's: the repository appended to the settings file, made where there is none."""
    file = settings_path(view.key)
    if recorded_owner(file) is not None:
        return  # this repository's: opening the store compared it
    root = root_commit(view.site_dir)
    file.parent.mkdir(parents=True, exist_ok=True)
    if problem := outside_sandbox(file):
        raise StoreDenied(f"settings file {problem}")
    fd = os.open(file, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(f'\n[{OWNER}]\n{OWNER_KEY} = "{root}"\n')


def _line(file: Path, root: str) -> str:
    """The same by the operator's hand."""
    name = shlex.quote(str(file))
    return (f"printf '\\n[{OWNER}]\\n{OWNER_KEY} = \"%s\"\\n' {root} >> {name} "
            f"&& chmod 600 {name}")


def _unmoved(pairs: Moves) -> Moves:
    return [(old, new) for old, new in pairs if os.path.lexists(old) and not os.path.lexists(new)]


def _bare(view: SiteView, providers: Mapping[str, Provider], env: Mapping[str, str]) -> Moves:
    """(old, new) of what still lies under the bare site name. A checkout the settings or the
    environment name lies where they say and does not move."""
    new = settings_path(view.key)
    old = new.with_name(f"{view.name}.toml")
    pairs = []
    gitcrypt = providers.get("git-crypt")
    if gitcrypt is not None:
        named = gitcrypt.settings["checkout"]
        if _unmoved([(old, new)]):
            settings = load_settings(view.key, path=old, env=env)
            named = settings.get("git-crypt", {}).get("checkout")
        if not named:
            pairs.append((new.with_name(view.name), new.with_name(view.key)))
    return _unmoved([*pairs, (old, new)])


def belongs(key: str, file: Path, checkout: Path) -> bool:
    """Whether `file`, the settings of what goes by `key`, records the repository holding
    `checkout`; False where it records none, StoreDenied where it records another."""
    recorded = recorded_owner(file)
    if recorded is None:
        return False
    root = root_commit(checkout)
    if root != recorded:
        raise StoreDenied(
            f"store {key}: it belongs to the repository with root commit {recorded} "
            f"({file}, [{OWNER}] {OWNER_KEY}), and {checkout} lies in the repository with "
            f"root commit {root}. Two sites never share a store: give this site a name or a "
            "base domain of its own (site.yml). Only where the line is wrong about the "
            f"store, correct it in {file}")
    return True


def require(view: SiteView, file: Path, providers: Mapping[str, Provider], checkout: Path,
            env: Mapping[str, str]) -> None:
    """StoreDenied unless the store under the view's key belongs to the repository holding
    `checkout`, the site directory there; a store not made yet belongs to none and passes."""
    if belongs(view.key, file, checkout):
        return
    bare = _bare(view, providers, env) if file == settings_path(view.key) else []
    if not bare and not any(p.present() for p in providers.values()):
        return
    moves = list(bare)
    if "git-crypt" in providers:  # the exported key, where the operator keeps it beside them
        moves += _unmoved([(file.with_name(f"{view.name}.key"),
                            file.with_name(f"{view.key}.key"))])
    commands = [f"mv {shlex.quote(str(old))} {shlex.quote(str(new))}" for old, new in moves]
    # Last: until the line is there, a half-done move is refused with what is left of it.
    commands.append(_line(file, root_commit(checkout)))
    if bare:
        lines = [f"store {view.key}: a store goes by the site's name and base domain, and one "
                 f"lies under the bare name: {', '.join(str(old) for old, _new in bare)}; "
                 f"nothing was moved. If it is the store of {checkout}, run:"]
    else:
        lines = [f"store {view.key}: {file} does not record the repository the store belongs "
                 f"to. If it is the store of {checkout}, run:"]
    lines += [f"  {command}" for command in commands]
    if bare:
        lines.append(f"If it is another site's (a site {view.name} of another repository, or a "
                     "checkout another settings file names), run that site's commands first, or "
                     "here the last command alone.")
        lines.append(f"fundament controller check --site {shlex.quote(str(checkout))} "
                     "prints these with those of the run state, and none while a run or a "
                     "session may be open.")
        if "keychain" in providers:
            lines.append(f"The keychain service is fundament/{view.key}; items under "
                         f"fundament/{view.name} are not read and not moved.")
    raise OperatorStep(lines)

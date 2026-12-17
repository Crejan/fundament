"""`fundament controller rename-site`: the store and what goes by the site's key moved after a
change of its base domain (doc/adr/a-change-of-base-domain-moves-the-store-by-one-product-
command.md).

The old key is found by the root commit the old settings record, the new one is the load's.
The store's settings and checkout (or keychain service), the converge's settings and the run
state of the site and its parts are copied into staging directories of the command's own,
the store is opened under the new key by the code a run uses and its refs compared with the
old store's, and only then the copies are renamed into place, the store's settings last.
The old items are renamed to `<name>.moved`; nothing is deleted, the removal is printed.

A run broken off before the renames leaves the old store as it was and the next run removes
its staging directories. A break between the renames is a window of moments: the next run
refuses and names what stands, with the commands that undo or finish it.
"""

from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass, replace
from pathlib import Path

from fundament_secrets import SecretError, open_store
from fundament_secrets.keychain import Keychain
from fundament_secrets.owner import moved_from, root_commit
from fundament_secrets.provider import AGENT_SESSION, agent_session
from fundament_secrets.rename import (
    CHECKOUT_ENV,
    MOVED,
    Item,
    accounts,
    clones,
    copy,
    copy_keychain,
    keychains,
    refs,
    remove,
)
from fundament_secrets.settings import recorded_owner, settings_path
from fundament_secrets.site import SiteView, load_view, site_key
from fundament_secrets.store import Store

from .converge import settings
from .converge.errors import Refused, RefusedSteps, Unavailable

# What a base domain is made of; it becomes a path component, so nothing else passes.
DOMAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]*")


def agent_refusal() -> str | None:
    if agent_session():
        return ("fundament controller rename-site is the operator's: it moves the store and "
                f"the run state, and an agent session ({AGENT_SESSION}=1) never runs it")
    return None


def _old_domain(view: SiteView, site_dir: Path, given: str | None) -> str:
    """The base domain the site's store lies under: the one given, or the one found by the
    root commit; Refused where there is none or several."""
    if given is not None:
        if not DOMAIN.fullmatch(given) or given == view.base_domain:
            raise Refused(f"--from-domain {given!r}: not a base domain other than the site's "
                          f"own ({view.base_domain})")
        return given
    found = moved_from(view, site_dir)
    if not found:
        raise Refused(f"no store of this repository lies under another base domain of site "
                      f"{view.name} on this controller: nothing to move (a store under "
                      f"{view.key} is in place already, or none was made; --from-domain "
                      "names a base domain where the settings file records another or no "
                      "repository)")
    if len(found) > 1:
        raise Refused(f"stores of this repository lie under several base domains of site "
                      f"{view.name} ({', '.join(found)}); give the one to move with "
                      "--from-domain")
    return found[0]


def _owned(site_dir: Path, old_key: str) -> Path:
    """The old settings file, held to record this repository and no other."""
    file = settings_path(old_key)
    if not os.path.lexists(file):
        raise Refused(f"{file}: there is no store settings file under the key {old_key}")
    recorded = recorded_owner(file)
    if recorded is None:
        raise Refused(f"{file} records no repository: only the store of this repository is "
                      "moved, so the line the file lacks comes first (fundament secret "
                      "names it)")
    if (root := root_commit(site_dir)) != recorded:
        raise Refused(f"{file} records the repository with root commit {recorded}, and "
                      f"{site_dir} lies in the one with root commit {root}: only this "
                      "repository's store is moved")
    return file


def _stage(item: Item, key: str) -> Path:
    """The staging directory of the command's own that holds the copy of `item`: beside the
    items of its root, named by the new key."""
    root = (settings.caller_home().joinpath(*settings.STATE_ROOT) if item.what == "run state"
            else settings_path(key).parent)
    return root / f".rename-{key}"


def _taken(items: list[Item], key: str) -> list[str]:
    """What stands in the way of the copies, with what to do where an earlier run was broken
    off: the items are in the order they are placed, the store's settings last."""
    taken = [item for item in items if os.path.lexists(item.new)]
    lines = []
    if taken:
        settings_in_place = os.path.lexists(items[-1].new)
        names = ", ".join(str(item.new) for item in taken)
        if settings_in_place:
            left = [item for item in items if os.path.lexists(item.old)
                    and not os.path.lexists(item.aside)]
            lines.append(f"the store under the new key is in place already ({names}): an "
                         "earlier run was broken off, or the key is taken. Nothing is merged "
                         "into a name that is taken. If a run of this command was broken off "
                         "after placing the copies, put the old items aside to finish it:")
            lines += [f"  mv {shlex.quote(str(item.old))} {shlex.quote(str(item.aside))}"
                      for item in left]
            lines += [f"  rmdir {shlex.quote(str(stage))}"
                      for stage in sorted({_stage(item, key) for item in items})
                      if os.path.isdir(stage)]
        else:
            lines.append(f"{names} stand under the new key without its store's settings: an "
                         "earlier run was broken off between its renames, or they are not "
                         "this command's. The old store is as it was. Nothing is merged into "
                         "a name that is taken; where they are the copies of an earlier "
                         "run, remove them and run this again:")
            lines += [f"  rm -r {shlex.quote(str(item.new))}" for item in taken]
    for item in items:
        if os.path.lexists(item.aside):
            lines.append(f"{item.aside} exists, left by an earlier move: remove it, then run "
                         "this again")
    return lines


@dataclass
class Plan:
    view: SiteView
    old_key: str
    old: Store
    items: list[Item]  # in the order they are placed, the store's settings last
    keychain: list[tuple[Keychain, Keychain]]
    refusals: list[str]
    open_runs: list[str]

    @property
    def new_key(self) -> str:
        return self.view.key

    def lines(self) -> list[str]:
        """The plan, one line per step, and the exported key the operator moves."""
        out = [f"site {self.view.name}: key {self.old_key} -> {self.new_key}"]
        out += [f"copy: {item.what}: {item.old} -> {item.new}"
                + (f" (without {', '.join(item.skip)}: dead runs and sessions)" if item.skip
                   else "") for item in self.items]
        out += [f"copy: keychain service: {was.service} -> {will.service}, item by item"
                for was, will in self.keychain]
        out.append("then each old item is renamed to <name>" + MOVED + "; nothing is deleted")
        exported = settings_path(self.old_key).with_suffix(".key")
        if os.path.lexists(exported):
            new = settings_path(self.new_key).with_suffix(".key")
            out.append(f"yours, not moved: the exported key {exported}; run: mv "
                       f"{shlex.quote(str(exported))} {shlex.quote(str(new))}")
        return out


def plan(site_dir: Path, from_domain: str | None) -> Plan:
    """What the move would do and what keeps it from being done; changes nothing."""
    view = load_view(site_dir)
    old_domain = _old_domain(view, site_dir, from_domain)
    old_key = site_key(view.name, old_domain)
    file = _owned(site_dir, old_key)
    env = os.environ
    old = open_store(site_dir, view=replace(view, base_domain=old_domain), env=env)
    # The new key's providers over the old settings: where each would lie, nothing read.
    new = open_store(site_dir, settings_path=file, view=view, env=env)
    items = [Item("store checkout", was.root, will.root)
             for was, will in zip(clones(old), clones(new), strict=True)
             if not was.settings["checkout"] and os.path.lexists(was.root)]
    converge, busy, refusals = settings.rename_items(old_key, view.key)
    items += converge
    items.append(Item("store settings", file, settings_path(view.key)))
    pairs = list(zip(keychains(old), keychains(new), strict=True))
    for _was, will in pairs:
        try:
            if names := accounts(will):
                refusals.append(f"the keychain service {will.service} holds {len(names)} "
                                "item(s) already: nothing is merged into a name that is taken")
        except SecretError as exc:
            refusals.append(f"the keychain service {will.service} cannot be told to be free: "
                            f"{exc}")
    refusals += _taken(items, view.key)
    open_runs = [f"run state {state}: {problem}; nothing moves under a run: wait for it or "
                 "stop it" for state in busy if (problem := settings.in_use(state))]
    return Plan(view, old_key, old, items, pairs, refusals, open_runs)


def move(found: Plan, site_dir: Path) -> list[str]:
    """The copy, the proof and the renames of a plan that no refusal stops; the lines of what
    was done and what is left for the operator to remove."""
    stages = {_stage(item, found.new_key) for item in found.items}
    before = refs(found.old)
    found.old.release()
    for stage in stages:
        remove(stage)  # an earlier run's, the command's own by its full name
    added: list[tuple] = []
    staged: dict[Item, Path] = {}
    try:
        for stage in stages:
            stage.mkdir(mode=0o700, parents=True)
            os.chmod(stage, 0o700)
        for number, item in enumerate(found.items):
            staged[item] = _stage(item, found.new_key) / f"{number}-{item.new.name}"
            copy(item, staged[item])
        for was, will in found.keychain:
            added.append((will, copy_keychain(was, will)))
        _prove(found, site_dir, staged, before)
    except BaseException:
        for will, names in added:
            for name in names:
                will.transport.delete(will.service, name, will.group)
        for stage in stages:
            remove(stage)
        raise
    out = []
    for item in found.items:  # the store's settings last: it is what makes a store exist
        item.new.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.rename(staged[item], item.new)
        out.append(f"placed: {item.what}: {item.new}")
    for item in found.items:
        os.rename(item.old, item.aside)
    for stage in stages:
        os.rmdir(stage)
    out += [f"placed: keychain service {will.service}: {len(names)} item(s), the old ones stay"
            for will, names in added]
    out += [f"put aside: {item.old} -> {item.aside.name}" for item in found.items]
    return out + _left(found)


def _prove(found: Plan, site_dir: Path, staged: dict[Item, Path], before: dict) -> None:
    """The copy opens as the new store, by the code a run uses, and holds what the old held."""
    env = dict(os.environ)
    for item, path in staged.items():
        if item.what == "store checkout":
            env[CHECKOUT_ENV] = str(path)
    copied = staged[found.items[-1]]
    new = open_store(site_dir, settings_path=copied, view=found.view, env=env)
    try:
        after = refs(new)
    finally:
        new.release()
    if after != before:
        raise SecretError(f"the copy of the store under the key {found.new_key} holds other "
                          "refs than the store under " + found.old_key + "; the old store is "
                          "as it was and nothing was moved")


def _left(found: Plan) -> list[str]:
    """What stays, with its removal; `controller check` names it until it is gone."""
    out = ["left, never deleted by the product: the old items, renamed. Where the store "
           f"under {found.new_key} is the one in use, remove them:"]
    out += [f"  rm -r {shlex.quote(str(item.aside))}" for item in found.items]
    for was, _will in found.keychain:
        out.append(f"the keychain items under the service {was.service} stay readable to a "
                   "run of an older commit of the site; delete them in the Passwords app "
                   "(search the service name) once none is run any more")
    return out


def rename(site_dir: Path, from_domain: str | None, *, check: bool) -> list[str]:
    """The plan alone with `check`; else the move. Refused (2) or Unavailable (4) before
    anything changes where the plan has a refusal."""
    found = plan(site_dir, from_domain)
    if check:
        lines = found.lines()
        lines += [f"refused: {line}" for line in (*found.refusals, *found.open_runs)]
        if found.refusals or found.open_runs:
            lines.append("a run of this command would stop at the lines above, "
                         "changing nothing")
        return lines
    if found.refusals:
        raise RefusedSteps(found.refusals)
    if found.open_runs:
        raise Unavailable("; ".join(found.open_runs))
    return found.lines() + move(found, site_dir)

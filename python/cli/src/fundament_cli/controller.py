"""`fundament controller check [--site DIR]` and `fundament controller
import-known-hosts [--site DIR] FILE`: a controller made ready to converge a site.

`check` is read-only: one line per prerequisite, `ok:`, `limit:` or `finding:` with its fix.
It reads no secret value (the automation key by `exists` only) and writes nothing. Each program
is named with where it was found, and is a finding where an account other than this one and root
can change it or a directory on its way (`programs`), PATH's directories too. What only
administrator accounts can change under Homebrew's prefix is `limit:` instead, with one line at
the end that says what that means; it is no finding. The network: one
ls-remote of the store's remote and one of the site's, no connection to a host. The store's
clone and the site checkout are two clones of two remotes; each is reported from its own
configuration, neither derived from the other. Exit 0 ready, 1 findings, 2 refused (usage,
the site path, the site does not load).

`import-known-hosts` merges the carried `known_hosts` of another controller into this one's
(`ssh.import_carried`) under the site's run lock, and prints each merged key's alias and
fingerprint. Exit 0 merged, 2 refused (a line that contradicts one carried here; nothing is
written then), 4 a run holds the lock.

`rename-site [--from-domain OLD] [--check]` moves the store, the converge's settings and the run
state after the site's base domain changed (`rename_site`); it is the operator's, an agent
session is refused before the site loads. `--check` changes nothing and prints the plan and every
refusal. Exit 0 moved, 2 refused, 4 a run is open or the store does not open.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundament_secrets.errors import OperatorStep, SecretError, StoreDenied
from fundament_secrets.rename import MOVED
from fundament_secrets.site import add_site_option

from . import programs, rename_site
from .converge import boundary, release, report, ssh
from .converge.cli import shared_dirs, site_path
from .converge.errors import FAILED, OK, UNAVAILABLE, USAGE, ConvergeError, Refused
from .converge.settings import (
    RunLock,
    RunSettings,
    StateInUse,
    holder,
    load_run_settings,
    moved_aside,
    settings_file,
    socket_dir,
    socket_refusal,
)

PENDING = "pending-delivery"
# The fix of a `tool fundament` finding.
OWN_PATH = ("start with this account's own PATH, its ~/.local/bin first "
            "(doc/operate/new-controller.md#the-accounts-own-path), and run `command -v "
            "fundament`: it names a tool of this account's home; the commands that open the "
            "store, converge or play refuse this one")
# The trust a converge would give a host now, in the report's words (`report.ACCEPTED`).
TRUST = {
    ssh.SLOT: "its imported slot value",
    ssh.HALF: "its committed public half",
    PENDING: "its public half, or the line carried here until its converge installs the slot "
             "key",
    ssh.CARRIED: "the line carried here from an earlier run",
    ssh.FIRST_USE: "first use: no public half, nothing carried here",
    ssh.HASHED: "first use, or a hashed line of the carried file ssh enforces",
}


@dataclass(frozen=True)
class Line:
    what: str
    text: str
    fix: str | None = None  # a finding's, "" where the steps say it; None: ok
    steps: tuple[str, ...] = ()  # an OperatorStep's, a printed line each
    limit: frozenset[str] = frozenset()  # the accounts of the accepted limit, where ok

    def __str__(self) -> str:
        if self.fix is None:
            return f"{'limit' if self.limit else 'ok'}: {self.what}: {self.text}"
        return f"finding: {self.what}: {self.text}" + (f"; fix: {self.fix}" if self.fix else "")


def _refusal(what: str, exc: Exception, fix: str) -> Line:
    if isinstance(exc, OperatorStep):
        first, *steps = exc.lines
        return Line(what, first, "", tuple(steps))
    return Line(what, str(exc), fix)


class NotLoaded(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__(f"{len(problems)} model problem(s)")
        self.problems = problems


def _load(site_dir: Path) -> tuple[Any, str, Path | None]:
    """The site, its checkout's top and the product checkout when run from source."""
    from fundament_model import ModelError, load_site

    try:
        site = load_site(site_dir)
    except ModelError as exc:
        raise NotLoaded(list(exc.problems)) from None
    top = boundary.toplevel(site_dir)
    if top is None:
        raise Refused(f"{site_dir}: git cannot name its checkout")
    return site, top, release.product_checkout()


def import_known_hosts(site_dir: Path, file: Path) -> list[str]:
    """FILE's plain lines of model hosts merged into this controller's carried file, under
    the site's run lock: a converge's merge-back would otherwise overwrite them."""
    site, top, product = _load(site_dir)
    settings = load_run_settings(site.info, site_dir,
                                 outside=(Path(top), *([product] if product else [])))
    text = file.read_text(encoding="utf-8", errors="replace")
    with RunLock(settings.state, holder("controller import-known-hosts")):
        done = ssh.import_carried(settings.state, text, set(site.hosts), file.resolve())
    skipped = ", ".join(f"{n} {why}" for why, n in sorted(done.skipped.items()))
    return [*(f"merged: {alias} {print_}" for alias, print_ in done.merged),
            f"{len(done.merged)} key(s) merged into {settings.state / ssh.KNOWN_HOSTS}, "
            f"{done.present} carried already" + (f"; skipped: {skipped}" if skipped else "")]


def check(site_dir: Path) -> list[Line]:
    """Every prerequisite of a converge of `site_dir` on this controller, in the order a
    converge meets them; after the release, the docs extra the site's `make doc` runs."""
    site, top, product = _load(site_dir)
    try:
        settings, found = _settings(site, site_dir,
                                    (Path(top), *([product] if product else [])))
    except StateInUse as exc:  # no line of the store, whose commands move it under the run
        return [_release(site), Line("converge settings", str(exc), "wait for it or stop it; "
                                     "nothing else is checked until then")]
    store = _open(site_dir)
    types = [] if isinstance(store, SecretError) else store.view.config.types
    lines = [_release(site), *_fundament(), _docs(), *_tools(types), _path(), *found]
    lines += _store(site_dir, store, settings)
    lines += _moved(site_dir, store)
    lines += _site(site_dir, top, product)
    if settings is not None:
        lines += _trust(site, site_dir, settings)
    return lines + _limit(lines)


def _limit(lines: list[Line]) -> list[Line]:
    """What the `limit:` lines above mean, said once."""
    accounts = frozenset().union(*(line.limit for line in lines))
    if not accounts:
        return []
    return [Line("Homebrew's prefix", f"accepted: {', '.join(sorted(accounts))} can change "
                 f"{programs.HOMEBREW}, so a session of such an account that changes it reaches "
                 "the store (doc/operate/new-controller.md)", limit=accounts)]


def _open(site_dir: Path) -> Any:
    """The site's store from the working tree, or why it does not open."""
    from fundament_secrets import open_store

    try:
        return open_store(site_dir)
    except SecretError as exc:
        return exc


def _release(site) -> Line:
    pinned = site.info.release
    if difference := release.pin_difference(pinned):
        return Line("release", difference, f"install the fundament {pinned} release on this "
                    "controller, or move the site's pin")
    return Line("release", f"fundament {release.installed()} is the release the site pins")


def _program(what: str, path: str, shown: str | None = None,
             also: tuple[str, ...] = (), fix: str | None = None) -> Line:
    """The line of a program found at `path`, a finding where another account can change it,
    or one of the files `also` handed to it."""
    shown = shown or path
    limit: set[str] = set()
    problem = next(filter(None, (programs.changeable(p, limit) for p in (path, *also))), None)
    if problem is None:
        return Line(what, shown, limit=frozenset(limit))
    me = programs.account(os.geteuid())
    return Line(what, f"{shown}: {problem}, so an account other than {me} and root chooses "
                "what runs here", fix or f"run one that only {me} and root can change, unless "
                "that account is to be trusted with what a run here opens")


def _fundament() -> list[Line]:
    """The product itself: its command, its interpreter and its code; and what a bare
    `fundament` finds, where that is another. A finding on the first is what the commands that
    open the store, converge or play refuse (`programs.own_tool_refusal`)."""
    command, interpreter, code = programs.running()
    lines = [_program("tool fundament", command, f"{command}, interpreter {interpreter}, "
                      f"code {code}", (interpreter, code), OWN_PATH)]
    other = shutil.which("fundament")
    if other and os.path.realpath(other) != os.path.realpath(command):
        lines.append(_program("tool fundament on PATH", os.path.abspath(other),
                              f"{os.path.abspath(other)}, not the one running", fix=OWN_PATH))
    return lines


def _docs() -> Line:
    """The docs extra, which `fundament doc --serve` needs; no converge does."""
    found = release.zensical()
    return _program("docs", found, f"zensical {found}, for fundament doc --serve") if found \
        else Line("docs", "zensical, the docs extra, is neither beside fundament nor on PATH",
                  "install fundament-cli[docs]: make install in the product checkout does")


def _tools(types: list[str]) -> list[Line]:
    from fundament_secrets.gitcrypt import MIN_GIT, git_version, version_text

    def tool(name: str) -> Line:
        found = shutil.which(name)
        return _program(f"tool {name}", os.path.abspath(found)) if found else Line(
            f"tool {name}", "not found on PATH", "install it (OpenSSH's client, git-crypt) "
            "and put it on PATH")

    lines = [tool(name) for name in ssh.TOOLS]
    # `fundament enrol` verifies a request with it; a converge needs none.
    if shutil.which("ssh-keygen"):
        lines.append(tool("ssh-keygen"))
    lines.append(_rsync())
    found, want, where = git_version(), version_text(MIN_GIT), shutil.which("git")
    text = f"{where}, {version_text(found)}, the store needs {want} or later"
    lines.append(_program("tool git", os.path.abspath(where), text)
                 if where and found is not None and found >= MIN_GIT else
                 Line("tool git", text, f"install git {want} or later"))
    if "git-crypt" in types:
        lines.append(tool("git-crypt"))
    return lines


def _rsync() -> Line:
    """Which rsync `fundament cp` finds, as information: a converge needs none, and cp
    streams a file without it."""
    found = shutil.which("rsync")
    if found is None:
        return Line("tool rsync", "not on PATH: fundament cp streams a file and refuses a "
                    "directory")
    try:
        r = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=10,
                           check=False)
        version = "; ".join(r.stdout.strip().splitlines()[:2]) or "no version line"
    except (OSError, subprocess.TimeoutExpired) as exc:
        version = f"--version failed: {exc}"
    return _program("tool rsync", os.path.abspath(found), f"{found} ({version}), for "
                    "fundament cp")


def _path() -> Line:
    """The directories a bare name is looked up in: the programs above, and the ones a play
    or a store's command starts without a line of their own."""
    entries = dict.fromkeys(os.environ.get("PATH", os.defpath).split(os.pathsep))
    limit: set[str] = set()
    bad = [f"{entry or '.'} ({problem})" for entry in entries
           if (problem := programs.changeable(entry, limit))]
    if not bad:
        but = f", but for those under {programs.HOMEBREW}" if limit else ""
        return Line("PATH", f"only {programs.account(os.geteuid())} and root can change its "
                    f"directories{but}", limit=frozenset(limit))
    return Line("PATH", f"another account can put a program into {', '.join(bad)}",
                "start with a PATH of this account's own bin and the system's "
                "(doc/operate/new-controller.md), without a directory of an account that is "
                "not to be trusted with what a run here opens")


def _named(provider) -> list[Line]:
    """The programs the store's settings, its clone and the account's git configuration name,
    and age with its plugin where the store closes between runs."""
    try:
        if not os.path.isdir(provider.root):
            return []  # the clone's line says so
        named = provider.programs()
        closes = provider.closes_between_runs()
    except SecretError as exc:
        return [Line("store programs", str(exc), "the line names the repair")]
    lines = []
    for what, argv in named:
        found = shutil.which(argv[0])
        if found is None:
            lines.append(Line(what, f"{argv[0]}: not found", "install it, or correct what "
                              "names it"))
            continue
        files = tuple(a for a in argv[1:] if os.path.isabs(a) and os.path.isfile(a))
        lines.append(_program(what, os.path.abspath(found), also=files))
    if closes:
        lines += [_program(f"tool {name}", os.path.abspath(found))
                  for name in ("age", "age-plugin-se") if (found := shutil.which(name))]
    return lines


def _settings(site, site_dir: Path, outside: tuple[Path, ...]
              ) -> tuple[RunSettings | None, list[Line]]:
    file = settings_file(site.info.key)
    try:
        settings = load_run_settings(site.info, site_dir, outside=outside, create=False)
    except Refused as exc:
        return None, [Line("converge settings", str(exc), f"correct {file}")]
    except StoreDenied as exc:
        return None, [_refusal("converge settings", exc, "as the store's line says")]
    lines = [Line("converge settings", f"{settings.file or f'the defaults (no {file})'}: "
                  f"state {settings.state}, output {settings.output}")]
    lines.append(Line("store refresh", "on: a converge brings the store's clone to its "
                      "remote's tip before the secret gate") if settings.store_refresh else
                 Line("store refresh", f"off (store_refresh = false in {file}): a converge "
                      "reads the store's clone as it is"))
    sockets = socket_dir(settings.state / "run" / "check")
    if problem := socket_refusal(sockets):
        lines.append(Line("sockets", problem, "a home directory with a shorter path"))
    else:
        lines.append(Line("sockets", f"the run's socket paths under {sockets.parent} fit "
                          "sun_path"))
    return settings, lines


def _store(site_dir: Path, store: Any, settings: RunSettings | None) -> list[Line]:
    from fundament_secrets.gitcrypt import GitCrypt

    if isinstance(store, SecretError):
        return [_refusal("store", store,
                         f"fundament secret status --site {site_dir} names the cause")]
    lines = []
    for type_, provider in sorted(store.providers.items()):
        # A clone's remote is read once, by its position.
        status = provider.status(remote=not isinstance(provider, GitCrypt))
        if isinstance(provider, GitCrypt):
            try:
                lines.append(_clone(provider, status, settings))
            except SecretError as exc:  # changed under the check, or a setting it refuses
                lines.append(Line("store clone", str(exc),
                                  f"fundament secret status --site {site_dir} names the cause"))
            lines += _named(provider)
        else:
            lines.append(Line(f"store {type_}", f"{status.state} {status.detail}".strip(),
                              None if status.usable else
                              f"fundament secret status --site {site_dir} names the cause"))
    lines += [Line("store path rule", f"{f.ref} {f.problem}", "move the path below a "
                   "secrets/ directory under the home") for f in store.boundary()]
    key = ssh.AUTOMATION_KEY
    try:
        present = store.exists(key)
    except SecretError as exc:
        lines.append(Line("automation key", f"{key}: {exc}", "repair the store first"))
    else:
        lines.append(Line("automation key", f"{key} is in the store (exists; its value is "
                          "not read)") if present else
                     Line("automation key", f"{key} is not in the store",
                          f"fundament secret put --site {site_dir} {key}, adding --from-file and "
                          "the file of the private key your hosts accept; where no host "
                          f"holds one yet, fundament secret init --site {site_dir} {key}"))
    return lines


def _moved(site_dir: Path, store: Any) -> list[Line]:
    """What `rename-site` left under `.moved`, one finding each until the operator removed it;
    the keychain service of an old key, where the store has one and this account can list it."""
    from fundament_secrets.owner import root_commit
    from fundament_secrets.rename import accounts, keychains
    from fundament_secrets.settings import recorded_owner, settings_path
    from fundament_secrets.site import load_view

    view = load_view(site_dir)
    folder = settings_path(view.key).parent
    keys, root = [], None
    for file in sorted(folder.glob(f"{view.name}.*.toml{MOVED}")):
        try:
            root = root or root_commit(site_dir)
            if recorded_owner(file) == root:
                keys.append(file.name[:-len(f".toml{MOVED}")])
        except SecretError:
            continue  # not a store of this repository's to name
    lines = []
    for key in keys:
        lines += [Line("moved store", str(path), f"rm -r {shlex.quote(str(path))}, once the "
                       f"store under {view.key} is the one in use")
                  for path in moved_aside(key)]
        if isinstance(store, SecretError):
            continue
        for provider in keychains(store):
            old = f"fundament/{key}"
            try:
                names = accounts(provider, old)
            except SecretError as exc:
                lines.append(Line("moved store", f"the keychain service {old} cannot be "
                                  f"listed here: {exc}"))
                continue
            if names:
                lines.append(Line("moved store", f"the keychain service {old} holds "
                                  f"{len(names)} item(s), copied to {provider.service}",
                                  "delete them in the Passwords app once no older commit of "
                                  "the site is run"))
    return lines


def _clone(provider, status, settings: RunSettings | None) -> Line:
    """The git-crypt clone from its own configuration: path, remote, upstream, against the
    remote's tip, unlocked, mode."""
    from fundament_secrets.settings import settings_path

    root = provider.root
    if not status.usable:
        fix = {
            "unconfigured": f"clone the store's remote into {root} with git (a clone, not a "
                            f"worktree), git-crypt unlock it with the exported key, chmod 700 "
                            f"it; a clone elsewhere is [git-crypt] checkout in "
                            f"{settings_path(provider.key)}",
            "locked": f"run git-crypt unlock in {root} with the exported key file as its "
                      "argument (the administrators keep it; a copy on this controller lies "
                      f"by convention at {settings_path(provider.key).with_suffix('.key')}), "
                      f"or set unlock in {settings_path(provider.key)} (the store then opens "
                      "itself for each run)",
            "unreachable": f"check the network and the store's remote (git -C {root} remote "
                           "-v)",
        }.get(status.state, "the line names the repair")
        return Line("store clone", f"{root}: {status.state}: {status.detail}", fix)
    url, upstream, where = provider.position()
    mode = stat.S_IMODE(os.stat(root).st_mode)
    text = f"{root}, remote {url}, upstream {upstream}, {where}, unlocked, mode {mode:04o}"
    if where == "fresh":
        return Line("store clone", text)
    if where.startswith("behind"):
        fix = ("the next converge fast-forwards it (store refresh)"
               if settings is None or settings.store_refresh else
               f"git -C {root} pull --ff-only")
    elif where.startswith("ahead"):
        fix = f"the next store write pushes its commits, or git -C {root} push"
    elif where.startswith("diverged"):
        fix = (f"rebase it by hand in {root} (git pull --rebase, then git push); a converge "
               "refuses a clone that diverged from its remote")
    else:
        fix = "check the network and the store's remote"
    return Line("store clone", text, fix)


def _site(site_dir: Path, top: str, product: Path | None) -> list[Line]:
    refusal = boundary.checkout_refusal(site_dir, "site", shared_dirs(site_dir, top))
    lines = [Line("site boundary", f"{top}: on {boundary.BRANCH}, clean") if refusal is None
             else Line("site boundary", refusal, "commit or remove what the line names; a "
                       "converge runs main only")]
    text, fix = boundary.freshness(top)
    lines.append(Line("site checkout", f"{top}, {text}", fix))
    if product is not None:
        refusal = boundary.checkout_refusal(product, "product")
        lines.append(Line("product checkout", f"{product}: on {boundary.BRANCH}, clean")
                     if refusal is None else
                     Line("product checkout", refusal, "run an installed release, or this "
                          "checkout clean on main"))
    return lines


def _trust(site, site_dir: Path, settings: RunSettings) -> list[Line]:
    """The key each ssh host's connections would accept at a converge now, from the
    committed halves and the carried file (`ssh.trust`); no probe, no connection."""
    from fundament_model import host_keys
    from fundament_model.entities import MANAGED
    from fundament_model.inventory import inventory

    inv = inventory(site)
    keys = host_keys(site)
    strict = ssh.play_targets(site, inv.groups.get(MANAGED, ()))
    lines, halves = [], {}
    for host, key in sorted(keys.items()):
        if key.public and host not in strict:
            try:
                halves[host] = ssh.half_lines(site_dir, host, key.ref)
            except Refused as exc:
                lines.append(Line("host trust", str(exc), "commit the host's public half"))
    carried, hashed = ssh.carried_lines(ssh.carried_text(settings.state), set(site.hosts))
    _modes, words = ssh.trust(keys, strict, halves, carried, hashed)
    reached = ssh.ssh_hosts(inv)
    groups: dict[str, list[str]] = {}
    for host, word in sorted(words.items()):
        if host not in reached:
            continue
        if word == ssh.HALF and {ssh.key_of(x) for x in carried.get(host, ())} - \
                {ssh.key_of(x) for x in halves[host]}:
            word = PENDING
        groups.setdefault(word, []).append(host)
    for word, hosts in sorted(groups.items(), key=lambda item: list(TRUST).index(item[0])):
        fix = None
        if word in (ssh.FIRST_USE, ssh.HASHED):
            fix = (f"import the carried file of a controller that reached them (fundament "
                   f"controller import-known-hosts --site {site_dir}, adding the path of a "
                   "copy of that controller's known_hosts, by default "
                   f"~/.local/state/fundament/{site.info.key}/known_hosts in the account that "
                   "runs it); else check each fingerprint out of band after the first run")
        lines.append(Line("host trust", f"{word} ({TRUST[word]}): {', '.join(hosts)}", fix))
    return lines


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament controller", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    ops = p.add_subparsers(dest="op", required=True)
    checking = ops.add_parser("check", help="one line per prerequisite of a converge on this "
                              "controller, with its fix; read-only")
    s = ops.add_parser("import-known-hosts", help="merge another controller's carried "
                       "known_hosts (its <state>/known_hosts) into this one's")
    s.add_argument("file", metavar="FILE", type=Path)
    r = ops.add_parser("rename-site", help="move the store, the converge's settings and the run "
                       "state after the site's base domain changed; the old items are put aside "
                       "as <name>.moved and nothing is deleted")
    r.add_argument("--from-domain", metavar="OLD", default=None,
                   help="the base domain the store lies under (default: found by the root "
                        "commit its settings record)")
    r.add_argument("--check", action="store_true", help="print the plan and every refusal; "
                   "change nothing")
    add_site_option(p, checking, s, r)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        if args.op == "rename-site":
            if why := rename_site.agent_refusal():
                raise Refused(why)
            lines = rename_site.rename(site_path(args.site), args.from_domain, check=args.check)
            code = OK
        elif args.op == "check":
            lines = check(site_path(args.site))
            code = FAILED if any(line.fix is not None for line in lines) else OK
        else:
            lines, code = import_known_hosts(site_path(args.site), args.file), OK
    except NotLoaded as exc:
        for problem in exc.problems:
            print(report.escaped(f"model: {problem}"), file=sys.stderr)
        return USAGE
    except (ConvergeError, SecretError, OSError) as exc:
        for text in report.refusal(exc):
            print(text, file=sys.stderr)
        return (exc.code if isinstance(exc, ConvergeError) else
                UNAVAILABLE if isinstance(exc, StoreDenied) else USAGE)
    for line in lines:
        for text in (str(line), *(line.steps if isinstance(line, Line) else ())):
            print(report.escaped(text))
    return code

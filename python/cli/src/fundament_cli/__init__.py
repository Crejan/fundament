"""The `fundament` command, a site's interface: `fundament [--other-release] <command> [--site
DIR] [args]`, one command per entry point; a command that works on a site takes it as `--site
DIR`. `--other-release` lets the run go on against a fundament that is not the release the
site pins, with a warning.

A package registers a command in the group `fundament.commands` as a callable taking the
remaining argv and returning an exit code. It stays a dispatcher, so a command's package owns
its parser and its exit codes.
"""

from __future__ import annotations

import sys
from importlib.metadata import entry_points

GROUP = "fundament.commands"
USAGE = 2
# The commands that open the store, converge or play, each refused where the tool that runs is
# not this account's own (doc/adr/a-controller-runs-its-own-tool.md), with the verbs it leaves
# open: they read the model alone. `iso` gates itself, its own script being one more way in.
OWN_TOOL = {"adopt": (), "boot": (), "ca": ("client-config",), "controller": ("check",),
            "converge": (), "cp": (), "part": (), "person": (), "play": (), "secret": (),
            "ssh": ()}


def _commands() -> dict[str, object]:
    return {ep.name: ep for ep in entry_points(group=GROUP)}


def _usage(stream) -> None:
    names = sorted(_commands())
    print("usage: fundament [--other-release] <command> [--site DIR] [args]", file=stream)
    print(f"commands: {', '.join(names) or 'none installed'}", file=stream)


def _verb(args: list[str]) -> str:
    """The first word of a command's arguments that is no option, `--site`'s value apart."""
    skip = False
    for word in args:
        if skip:
            skip = False
        elif word == "--site":
            skip = True
        elif not word.startswith("-"):
            return word
    return ""


def own_tool_refusal(argv: list[str]) -> str | None:
    """Why the command in `argv` (its name first) is refused for the tool that runs, or None."""
    open_verbs = OWN_TOOL.get(argv[0])
    if open_verbs is None or argv[1:2] in (["-h"], ["--help"]) or _verb(argv[1:]) in open_verbs:
        return None
    from . import programs

    return programs.own_tool_refusal()


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help"):
        _usage(sys.stdout if argv else sys.stderr)
        return 0 if argv else USAGE
    if argv[0] == "--version":
        from .converge.release import identity

        print(identity())
        return 0
    from .converge import release

    other = argv[0] == release.OTHER_RELEASE
    if other:
        argv = argv[1:]
    command = _commands().get(argv[0]) if argv else None
    if command is None:
        print(f"fundament: unknown command {argv[0] if argv else ''!r}", file=sys.stderr)
        _usage(sys.stderr)
        return USAGE
    if refusal := own_tool_refusal(argv):
        print(f"fundament: {argv[0]}: refused: {refusal}", file=sys.stderr)
        return USAGE
    release.ask_other_release(other)
    try:
        return int(command.load()(argv[1:]) or 0)
    finally:
        # The last line of the run, after its report, so a pasted run ends on it.
        for line in release.warned():
            print(f"warning: {line}", file=sys.stderr, flush=True)
        release.ask_other_release(False)

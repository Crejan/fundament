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


def _commands() -> dict[str, object]:
    return {ep.name: ep for ep in entry_points(group=GROUP)}


def _usage(stream) -> None:
    names = sorted(_commands())
    print("usage: fundament [--other-release] <command> [--site DIR] [args]", file=stream)
    print(f"commands: {', '.join(names) or 'none installed'}", file=stream)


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
    release.ask_other_release(other)
    try:
        return int(command.load()(argv[1:]) or 0)
    finally:
        # The last line of the run, after its report, so a pasted run ends on it.
        for line in release.warned():
            print(f"warning: {line}", file=sys.stderr, flush=True)
        release.ask_other_release(False)

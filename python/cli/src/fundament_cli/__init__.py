"""The `fundament` command, a site's interface: `fundament <command> SITE_DIR [args]`, one
command per entry point; `check`, `secret`, `converge` and `play` take the site directory as
their first positional argument.

A package registers a command in the group `fundament.commands` as a callable taking the
remaining argv and returning an exit code. It stays a dispatcher, so a command's package owns
its parser and its exit codes.
"""

from __future__ import annotations

import sys
from importlib.metadata import PackageNotFoundError, entry_points, version

GROUP = "fundament.commands"
USAGE = 2

try:
    __version__ = version("fundament-cli")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"


def _commands() -> dict[str, object]:
    return {ep.name: ep for ep in entry_points(group=GROUP)}


def _usage(stream) -> None:
    names = sorted(_commands())
    print("usage: fundament <command> SITE_DIR [args]", file=stream)
    print(f"commands: {', '.join(names) or 'none installed'}", file=stream)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or argv[0] in ("-h", "--help"):
        _usage(sys.stdout if argv else sys.stderr)
        return 0 if argv else USAGE
    if argv[0] == "--version":
        print(f"fundament {__version__}")
        return 0
    command = _commands().get(argv[0])
    if command is None:
        print(f"fundament: unknown command {argv[0]!r}", file=sys.stderr)
        _usage(sys.stderr)
        return USAGE
    return int(command.load()(argv[1:]) or 0)

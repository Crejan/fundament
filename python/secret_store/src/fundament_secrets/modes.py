"""The file mode a secret is written with: `get --to-file` and `secret_file` (decision 15).

Nobody but owner and group reads, nobody else writes; setuid, setgid and sticky are refused.
World-readable passes with a warning: a public value delivered through the store is legal.
"""

from __future__ import annotations

from .errors import ModeError


def secret_mode(value: str | int) -> tuple[int, str | None]:
    """The mode as an int and a warning, or ModeError naming the rule. An int is taken as
    is (YAML's 0400 is 256); a string must be octal digits, never a symbolic mode."""
    if isinstance(value, bool):
        raise ModeError(f"mode {value!r}: not an octal mode")
    if isinstance(value, int):
        mode, text = value, f"{value:04o}"
    else:
        text = str(value)
        try:
            mode = int(text, 8)
        except ValueError:
            raise ModeError(f"mode {text!r}: not an octal mode") from None
    if mode < 0 or mode & ~0o7777:
        raise ModeError(f"mode {text!r}: not a file mode")
    if mode & ~0o777:
        raise ModeError(f"mode {text}: setuid, setgid and sticky bits are refused")
    if mode & 0o022:
        raise ModeError(f"mode {text}: group or other write is refused for a secret")
    warning = f"mode {text} lets every local user read the file" if mode & 0o004 else None
    return mode, warning

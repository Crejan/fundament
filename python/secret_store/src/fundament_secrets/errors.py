"""The errors of the secret store. A message names the ref and the rule, never a value."""

from __future__ import annotations

from collections.abc import Iterable


class SecretError(Exception):
    """Every failure of the store; the CLI maps the subclasses to its exit codes."""


class RefError(SecretError):
    """A ref that is not `site/<key>...` or `<namespace>/<entity>/<key>...`."""


class KindError(SecretError):
    """A value that does not meet its kind, or a kind that does not match the slot's."""


class GeneratorError(SecretError):
    """An unknown generator or a parameter it does not take."""


class SecretMissing(SecretError):
    pass


class SecretExists(SecretError):
    """A create-only write onto a ref (or a public file) that is already there."""


class SlotPinned(SecretError):
    """A replace of a pinned slot's value: refused, its rotation procedure named if any."""


class StoreLocked(SecretError):
    """The store holds ciphertext only: the checkout is not unlocked."""


class StoreDenied(SecretError):
    """The platform refused: a missing entitlement, no UI session, an unreadable sentinel."""


class SecretPlanted(StoreDenied):
    """What lies at a ref is not what a commit holds encrypted: it took no key to put it
    there. Never read; the repair is the operator's."""


class OperatorStep(StoreDenied):
    """Refused until the operator ran the commands of the text. `lines`: the text by its lines,
    a command's indented, for a printer that escapes a newline within one."""

    def __init__(self, lines: Iterable[str]) -> None:
        self.lines = tuple(lines)
        super().__init__("\n".join(self.lines))


class StoreUnreachable(SecretError):
    """The remote (or the keychain daemon) did not answer."""


class LimitExceeded(SecretError):
    """A value past the provider's limits; refused, never truncated or routed elsewhere."""


class TransactionConflict(SecretError):
    """The same ref was written concurrently, or the checkout was not clean; nothing changed."""


class NotPushed(SecretError):
    """A push failed. `committed`: this call's value is committed locally and the next
    transaction pushes it first; False: nothing of this call changed (earlier commits block)."""

    def __init__(self, message: str, *, committed: bool) -> None:
        super().__init__(message)
        self.committed = committed


class LockBusy(SecretError):
    """Another transaction holds the store's lock past the wait."""


class ModeError(SecretError):
    """A file mode for a secret that others could write, or that is not a plain mode."""


class SettingsError(SecretError):
    """A controller setting that is missing, unknown or of the wrong type."""


class SiteLoadError(SettingsError):
    """The site's loader refused the site; the message holds its problems, one per line."""

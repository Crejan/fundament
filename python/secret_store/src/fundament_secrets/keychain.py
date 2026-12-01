"""The keychain provider: a shared Apple Passwords group (decision 16).

Service `fundament/<key>` (`SiteView.key`), account the ref. The operations here are the
contract; the transport (`keychain_transport`) is the one module a signed helper would replace.
"""

from __future__ import annotations

import sys

from .errors import (
    RefError,
    SecretError,
    SecretExists,
    SecretMissing,
    StoreDenied,
    StoreUnreachable,
)
from .keychain_transport import DUPLICATE_ITEM, ITEM_NOT_FOUND, NAMES, SUCCESS, Transport
from .provider import REQUIRED, Limits, Provider, Status
from .refs import Ref, parse_stored

# Missing entitlement (an unsigned process) and no UI session (a background run).
DENIED = (-34018, -25308)
UNAVAILABLE = (-25291,)
PROBE = "tools/probe/README.md"
# An account no ref can be: status reads it and expects "not found".
_STATUS_ACCOUNT = "fundament status"


class Keychain(Provider):
    type = "keychain"
    settings_schema = {
        "access_group": (str, ""),
        # No default: the operator's probe run measures the item size limit (PROBE).
        "max_bytes": (int, REQUIRED),
    }

    def __init__(self, site, settings, transport: Transport | None = None, *, key: str) -> None:
        super().__init__(site, settings, key=key)
        self._transport = transport
        self.service = f"fundament/{key}"

    @property
    def transport(self) -> Transport:
        if self._transport is None:
            if sys.platform != "darwin":
                raise StoreDenied("keychain: macOS only")
            from .keychain_transport import SecItem

            self._transport = SecItem()
        return self._transport

    @property
    def group(self) -> str | None:
        return self.settings.get("access_group") or None

    @property
    def limits(self) -> Limits:
        return Limits(self.settings.get("max_bytes"))

    def _fail(self, code: int, what: str) -> SecretError:
        name = NAMES.get(code, "unmapped")
        if code in DENIED:
            return StoreDenied(f"{what}: keychain refused, OSStatus {code} ({name}); "
                               f"see {PROBE} for the entitlement and session it needs")
        if code in UNAVAILABLE:
            return StoreUnreachable(f"{what}: keychain not available, OSStatus {code} ({name})")
        return SecretError(f"{what}: keychain OSStatus {code} ({name})")

    def status(self, *, remote: bool = False) -> Status:
        if (missing := self.unconfigured()) is not None:
            return missing
        try:
            code, _ = self.transport.copy(self.service, _STATUS_ACCOUNT, self.group)
        except StoreDenied as exc:
            return Status("denied", str(exc))
        if code in (SUCCESS, ITEM_NOT_FOUND):
            return Status("usable", self.service)
        state = "denied" if code in DENIED else "unreachable"
        return Status(state, str(self._fail(code, self.service)))

    def get(self, ref: Ref) -> bytes:
        self.require()
        code, data = self.transport.copy(self.service, ref, self.group)
        if code == ITEM_NOT_FOUND:
            raise SecretMissing(f"{ref}: not in the keychain")
        if code != SUCCESS or data is None:
            raise self._fail(code, f"get {ref}")
        return data

    def exists(self, ref: Ref) -> bool:
        self.require()
        code, _ = self.transport.copy(self.service, ref, self.group)
        if code in (SUCCESS, ITEM_NOT_FOUND):
            return code == SUCCESS
        raise self._fail(code, f"exists {ref}")

    def put(self, ref: Ref, data: bytes, *, replace: bool = False) -> bool:
        self.require()
        if replace:
            code, current = self.transport.copy(self.service, ref, self.group)
            if code == SUCCESS and current == data:
                return False
            code = self.transport.update(self.service, ref, data, self.group)
            if code == SUCCESS:
                return True
            if code != ITEM_NOT_FOUND:
                raise self._fail(code, f"replace {ref}")
        code = self.transport.add(self.service, ref, data, self.group)
        if code == DUPLICATE_ITEM:
            raise SecretExists(f"{ref}: exists; create-only")
        if code != SUCCESS:
            raise self._fail(code, f"put {ref}")
        return True

    def list(self, prefix: str = "") -> list[Ref]:
        self.require()
        code, names = self.transport.accounts(self.service, self.group)
        if code == ITEM_NOT_FOUND:
            return []
        if code != SUCCESS:
            raise self._fail(code, "list")
        refs = []
        for name in names:
            try:
                refs.append(parse_stored(name))
            except RefError:
                continue
        return sorted(refs)

    def delete(self, ref: Ref) -> None:
        self.require()
        code = self.transport.delete(self.service, ref, self.group)
        if code == ITEM_NOT_FOUND:
            raise SecretMissing(f"{ref}: not in the keychain")
        if code != SUCCESS:
            raise self._fail(code, f"delete {ref}")

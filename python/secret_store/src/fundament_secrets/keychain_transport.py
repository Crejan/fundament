"""The SecItem transport of the keychain provider: ctypes against Security.framework.

One generic-password item per ref, always in the data-protection keychain and
synchronisable (decision 16: a shared Passwords group in iCloud). Every call returns the
raw OSStatus; the provider maps it. This module is the seam: a signed helper replaces it
and nothing above it changes.
"""

from __future__ import annotations

import ctypes
import ctypes.util
from typing import Protocol

from .errors import SecretError

UTF8 = 0x08000100
SUCCESS = 0
ITEM_NOT_FOUND = -25300
DUPLICATE_ITEM = -25299
NAMES = {
    0: "errSecSuccess",
    -25300: "errSecItemNotFound",
    -25299: "errSecDuplicateItem",
    -34018: "errSecMissingEntitlement",
    -25293: "errSecAuthFailed",
    -25291: "errSecNotAvailable",
    -25308: "errSecInteractionNotAllowed",
    -50: "errSecParam",
    -128: "errSecUserCanceled",
}


class Transport(Protocol):
    def add(self, service: str, account: str, data: bytes, group: str | None) -> int: ...
    def update(self, service: str, account: str, data: bytes, group: str | None) -> int: ...
    def copy(self, service: str, account: str, group: str | None) -> tuple[int, bytes | None]: ...
    def delete(self, service: str, account: str, group: str | None) -> int: ...
    def accounts(self, service: str, group: str | None) -> tuple[int, list[str]]: ...


class SecItem:
    """The handful of CoreFoundation and Security symbols the provider needs."""

    def __init__(self) -> None:
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
        sec = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Security"))
        vp, i32 = ctypes.c_void_p, ctypes.c_int32
        for fn, res, args in (
            (cf.CFStringCreateWithCString, vp, [vp, ctypes.c_char_p, ctypes.c_uint32]),
            (cf.CFStringGetCString, ctypes.c_bool, [vp, ctypes.c_char_p, ctypes.c_long,
                                                    ctypes.c_uint32]),
            (cf.CFDataCreate, vp, [vp, ctypes.c_char_p, ctypes.c_long]),
            (cf.CFDataGetLength, ctypes.c_long, [vp]),
            (cf.CFDataGetBytePtr, vp, [vp]),
            (cf.CFDictionaryCreateMutable, vp, [vp, ctypes.c_long, vp, vp]),
            (cf.CFDictionarySetValue, None, [vp, vp, vp]),
            (cf.CFDictionaryGetValue, vp, [vp, vp]),
            (cf.CFArrayGetCount, ctypes.c_long, [vp]),
            (cf.CFStringGetLength, ctypes.c_long, [vp]),
            (cf.CFStringGetMaximumSizeForEncoding, ctypes.c_long, [ctypes.c_long,
                                                                  ctypes.c_uint32]),
            (cf.CFArrayGetValueAtIndex, vp, [vp, ctypes.c_long]),
            (cf.CFRelease, None, [vp]),
            (sec.SecItemAdd, i32, [vp, ctypes.POINTER(vp)]),
            (sec.SecItemCopyMatching, i32, [vp, ctypes.POINTER(vp)]),
            (sec.SecItemUpdate, i32, [vp, vp]),
            (sec.SecItemDelete, i32, [vp]),
        ):
            fn.restype, fn.argtypes = res, args
        self.cf, self.sec = cf, sec
        self.true = vp.in_dll(cf, "kCFBooleanTrue").value
        self.key_cb = ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks"))
        self.val_cb = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks"))

    def _const(self, name: str) -> int:
        try:
            value = ctypes.c_void_p.in_dll(self.sec, name).value
        except ValueError:
            value = None
        if not value:
            raise SecretError(f"keychain: Security.framework has no {name}")
        return value

    def _dict(self, items: dict[str, object]) -> tuple[int, list[int]]:
        """A CFDictionary of Security keys; str and bytes values become CF objects.

        CF returns NULL when it cannot allocate or encode, and CFDictionarySetValue crashes
        on a NULL: every result is checked, and what was created is released on a failure.
        """
        d = self.cf.CFDictionaryCreateMutable(None, 0, self.key_cb, self.val_cb)
        if not d:
            raise SecretError("keychain: CFDictionaryCreateMutable returned NULL")
        owned: list[int] = []
        try:
            for key, value in items.items():
                if isinstance(value, str):
                    value = self.cf.CFStringCreateWithCString(None, value.encode(), UTF8)
                    made = "CFStringCreateWithCString"
                elif isinstance(value, bytes):
                    value = self.cf.CFDataCreate(None, value, len(value))
                    made = "CFDataCreate"
                else:
                    made = None
                if made is not None:
                    if not value:
                        raise SecretError(f"keychain: {made} returned NULL for {key}")
                    owned.append(value)
                if not value:
                    raise SecretError(f"keychain: no value for {key}")
                self.cf.CFDictionarySetValue(d, self._const(key), value)
        except BaseException:
            self._release(d, owned)
            raise
        return d, owned

    def _release(self, d: int, owned: list[int]) -> None:
        for obj in owned:
            self.cf.CFRelease(obj)
        self.cf.CFRelease(d)

    def _query(self, service: str, account: str | None, group: str | None,
               **extra: object) -> dict[str, object]:
        items: dict[str, object] = {
            "kSecClass": self._const("kSecClassGenericPassword"),
            "kSecAttrService": service,
            "kSecUseDataProtectionKeychain": self.true,
            "kSecAttrSynchronizable": self.true,
        }
        if account is not None:
            items["kSecAttrAccount"] = account
        if group:
            items["kSecAttrAccessGroup"] = group
        items.update(extra)
        return items

    def _string(self, ref: int) -> str:
        """A CFString as str; a failed conversion raises, so no account is silently lost."""
        size = self.cf.CFStringGetMaximumSizeForEncoding(self.cf.CFStringGetLength(ref), UTF8)
        buf = ctypes.create_string_buffer(size + 1)
        if not self.cf.CFStringGetCString(ref, buf, len(buf), UTF8):
            raise SecretError("keychain: could not convert an account name to UTF-8")
        return buf.value.decode()

    def add(self, service, account, data, group):
        d, owned = self._dict(self._query(service, account, group, kSecValueData=data))
        try:
            return self.sec.SecItemAdd(d, None)
        finally:
            self._release(d, owned)

    def update(self, service, account, data, group):
        q, q_owned = self._dict(self._query(service, account, group))
        try:
            u, u_owned = self._dict({"kSecValueData": data})
            try:
                return self.sec.SecItemUpdate(q, u)
            finally:
                self._release(u, u_owned)
        finally:
            self._release(q, q_owned)

    def copy(self, service, account, group):
        d, owned = self._dict(self._query(service, account, group, kSecReturnData=self.true))
        out = ctypes.c_void_p()
        try:
            code = self.sec.SecItemCopyMatching(d, ctypes.byref(out))
        finally:
            self._release(d, owned)
        if code != SUCCESS or not out.value:
            return code, None
        try:
            n = self.cf.CFDataGetLength(out.value)
            if n == 0:
                return code, b""
            ptr = self.cf.CFDataGetBytePtr(out.value)
            if not ptr:
                raise SecretError("keychain: CFDataGetBytePtr returned NULL")
            return code, ctypes.string_at(ptr, n)
        finally:
            self.cf.CFRelease(out.value)

    def delete(self, service, account, group):
        d, owned = self._dict(self._query(service, account, group))
        try:
            return self.sec.SecItemDelete(d)
        finally:
            self._release(d, owned)

    def accounts(self, service, group):
        d, owned = self._dict(self._query(
            service, None, group, kSecReturnAttributes=self.true,
            kSecMatchLimit=self._const("kSecMatchLimitAll")))
        out = ctypes.c_void_p()
        try:
            code = self.sec.SecItemCopyMatching(d, ctypes.byref(out))
        finally:
            self._release(d, owned)
        if code != SUCCESS or not out.value:
            return code, []
        try:
            key = self._const("kSecAttrAccount")
            names = []
            for i in range(self.cf.CFArrayGetCount(out.value)):
                item = self.cf.CFArrayGetValueAtIndex(out.value, i)
                value = self.cf.CFDictionaryGetValue(item, key)
                if value:
                    names.append(self._string(value))
            return code, names
        finally:
            self.cf.CFRelease(out.value)

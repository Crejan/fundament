#!/usr/bin/env python3
"""Keychain probe: which SecItem combination an unsigned process may use.

Stdlib only (ctypes against Security.framework and CoreFoundation). Every
step prints "step: <name> -> OSStatus <code> (<meaning>)"; no secret value
is ever printed, only lengths and a byte-identical yes/no.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import sys

STATUS = {
    0: "errSecSuccess",
    -25300: "errSecItemNotFound",
    -25299: "errSecDuplicateItem",
    -34018: "errSecMissingEntitlement",
    -25293: "errSecAuthFailed",
    -25291: "errSecNotAvailable",
    -25308: "errSecInteractionNotAllowed",
    -50: "errSecParam",
    -128: "errSecUserCanceled",
    -25295: "errSecInvalidKeychain",
    -26276: "errSecInternalComponent",
    -60008: "errAuthorizationInternal",
}

# Variant -> (kSecUseDataProtectionKeychain, kSecAttrSynchronizable).
VARIANTS = {
    "dp-sync": (True, True),
    "dp": (True, False),
    "sync": (False, True),
    "legacy": (False, False),
}

# Fixed and recognisable, so a leftover item is obviously the probe's.
PROBE_VALUE = b"fundament-keychain-probe-value-0123456789"
SIZES = [1 << 10, 16 << 10, 64 << 10, 256 << 10, 1 << 20, 4 << 20]
UTF8 = 0x08000100


def meaning(code: int, sec: Sec | None = None) -> str:
    """The name from the map; for anything else Apple's own message, if it has one."""
    if code in STATUS:
        return STATUS[code]
    return f"unmapped: {sec.message(code)}" if sec else "unmapped"


def report(step: str, code: int, sec: Sec | None = None) -> int:
    print(f"step: {step} -> OSStatus {code} ({meaning(code, sec)})", flush=True)
    return code


class Sec:
    """The handful of CoreFoundation and Security symbols the probe needs."""

    def __init__(self) -> None:
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
        sec = ctypes.cdll.LoadLibrary(ctypes.util.find_library("Security"))
        vp = ctypes.c_void_p
        cf.CFStringCreateWithCString.restype = vp
        cf.CFStringCreateWithCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFDataCreate.restype = vp
        cf.CFDataCreate.argtypes = [vp, ctypes.c_char_p, ctypes.c_long]
        cf.CFDataGetLength.restype = ctypes.c_long
        cf.CFDataGetLength.argtypes = [vp]
        cf.CFDataGetBytePtr.restype = vp
        cf.CFDataGetBytePtr.argtypes = [vp]
        cf.CFDictionaryCreateMutable.restype = vp
        cf.CFDictionaryCreateMutable.argtypes = [vp, ctypes.c_long, vp, vp]
        cf.CFDictionarySetValue.restype = None
        cf.CFDictionarySetValue.argtypes = [vp, vp, vp]
        cf.CFRelease.restype = None
        cf.CFRelease.argtypes = [vp]
        for fn in ("SecItemAdd", "SecItemCopyMatching"):
            getattr(sec, fn).restype = ctypes.c_int32
            getattr(sec, fn).argtypes = [vp, ctypes.POINTER(vp)]
        sec.SecItemDelete.restype = ctypes.c_int32
        sec.SecItemDelete.argtypes = [vp]
        sec.SecCopyErrorMessageString.restype = vp
        sec.SecCopyErrorMessageString.argtypes = [ctypes.c_int32, vp]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [vp, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self.cf, self.sec = cf, sec
        self.true = vp.in_dll(cf, "kCFBooleanTrue").value
        self.false = vp.in_dll(cf, "kCFBooleanFalse").value
        self.key_cb = ctypes.addressof(ctypes.c_char.in_dll(cf, "kCFTypeDictionaryKeyCallBacks"))
        self.val_cb = ctypes.addressof(
            ctypes.c_char.in_dll(cf, "kCFTypeDictionaryValueCallBacks"))

    def message(self, code: int) -> str:
        ref = self.sec.SecCopyErrorMessageString(code, None)
        if not ref:
            return "no message"
        buf = ctypes.create_string_buffer(512)
        ok = self.cf.CFStringGetCString(ref, buf, len(buf), UTF8)
        self.cf.CFRelease(ref)
        return buf.value.decode() if ok else "no message"

    def const(self, name: str) -> int:
        return ctypes.c_void_p.in_dll(self.sec, name).value

    def string(self, text: str) -> int:
        return self.cf.CFStringCreateWithCString(None, text.encode(), UTF8)

    def data(self, raw: bytes) -> int:
        return self.cf.CFDataCreate(None, raw, len(raw))

    def query(self, args: argparse.Namespace, variant: str, **extra: int) -> int:
        use_dp, sync = VARIANTS[variant]
        d = self.cf.CFDictionaryCreateMutable(None, 0, self.key_cb, self.val_cb)
        owned = []

        def put(key: str, value: int) -> None:
            self.cf.CFDictionarySetValue(d, self.const(key), value)

        def put_str(key: str, text: str) -> None:
            s = self.string(text)
            owned.append(s)
            put(key, s)

        put("kSecClass", self.const("kSecClassGenericPassword"))
        put_str("kSecAttrService", args.service)
        put_str("kSecAttrAccount", args.account)
        if use_dp:
            put("kSecUseDataProtectionKeychain", self.true)
        if sync:
            put("kSecAttrSynchronizable", self.true)
        if args.access_group:
            put_str("kSecAttrAccessGroup", args.access_group)
        for key, value in extra.items():
            put(key, value)
        for s in owned:
            self.cf.CFRelease(s)
        return d

    def add(self, args: argparse.Namespace, variant: str, value: bytes) -> int:
        blob = self.data(value)
        q = self.query(args, variant, kSecValueData=blob)
        self.cf.CFRelease(blob)
        code = self.sec.SecItemAdd(q, None)
        self.cf.CFRelease(q)
        return code

    def copy(self, args: argparse.Namespace, variant: str) -> tuple[int, bytes | None]:
        q = self.query(args, variant, kSecReturnData=self.true)
        out = ctypes.c_void_p()
        code = self.sec.SecItemCopyMatching(q, ctypes.byref(out))
        self.cf.CFRelease(q)
        if code != 0 or not out.value:
            return code, None
        n = self.cf.CFDataGetLength(out.value)
        raw = ctypes.string_at(self.cf.CFDataGetBytePtr(out.value), n)
        self.cf.CFRelease(out.value)
        return code, raw

    def delete(self, args: argparse.Namespace, variant: str) -> int:
        q = self.query(args, variant)
        code = self.sec.SecItemDelete(q)
        self.cf.CFRelease(q)
        return code


def cmd_add(sec: Sec, args: argparse.Namespace, variant: str) -> int:
    code = report(f"{variant} SecItemAdd", sec.add(args, variant, PROBE_VALUE), sec)
    if code != 0:
        return 1
    rc, raw = sec.copy(args, variant)
    report(f"{variant} SecItemCopyMatching", rc, sec)
    same = raw == PROBE_VALUE
    print(f"step: {variant} read back -> {len(raw or b'')} bytes, byte-identical "
          f"{'yes' if same else 'no'}", flush=True)
    if not args.keep:
        report(f"{variant} SecItemDelete", sec.delete(args, variant), sec)
    return 0 if rc == 0 and same else 1


def cmd_read(sec: Sec, args: argparse.Namespace, variant: str) -> int:
    rc, raw = sec.copy(args, variant)
    report(f"{variant} SecItemCopyMatching", rc, sec)
    if rc == 0:
        same = raw == PROBE_VALUE
        print(f"step: {variant} read -> {len(raw or b'')} bytes, probe value "
              f"{'yes' if same else 'no'}", flush=True)
    return 0 if rc == 0 else 1


def cmd_delete(sec: Sec, args: argparse.Namespace, variant: str) -> int:
    rc = report(f"{variant} SecItemDelete", sec.delete(args, variant), sec)
    return 0 if rc in (0, -25300) else 1


def cmd_size(sec: Sec, args: argparse.Namespace, variant: str) -> int:
    largest = 0
    for size in SIZES:
        payload = bytes(i % 251 for i in range(size))
        code = report(f"{variant} SecItemAdd {size} bytes", sec.add(args, variant, payload), sec)
        if code != 0:
            break
        rc, raw = sec.copy(args, variant)
        report(f"{variant} SecItemCopyMatching {size} bytes", rc, sec)
        report(f"{variant} SecItemDelete {size} bytes", sec.delete(args, variant), sec)
        if rc != 0 or raw != payload:
            print(f"step: {variant} read back {size} bytes -> byte-identical no", flush=True)
            break
        largest = size
    print(f"step: {variant} largest stored -> {largest} bytes", flush=True)
    return 0 if largest else 1


def cmd_matrix(sec: Sec, args: argparse.Namespace, _variant: str) -> int:
    for variant in VARIANTS:
        cmd_add(sec, args, variant)
    return 0


COMMANDS = {"add": cmd_add, "read": cmd_read, "delete": cmd_delete, "size": cmd_size,
            "matrix": cmd_matrix}


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("command", nargs="?", choices=sorted(COMMANDS))
    p.add_argument("--variant", choices=sorted(VARIANTS), default="dp-sync",
                   help="dp: kSecUseDataProtectionKeychain, sync: kSecAttrSynchronizable")
    p.add_argument("--access-group", default=None, help="kSecAttrAccessGroup (default: none)")
    p.add_argument("--service", default="fundament/probe")
    p.add_argument("--account", default="probe/ref")
    p.add_argument("--keep", action="store_true", help="add: leave the item for a later read")
    p.add_argument("--codes", action="store_true", help="print the status map and exit")
    args = p.parse_args(argv)
    if not args.codes and not args.command:
        p.error("a command is required")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    if args.codes:
        for code, name in sorted(STATUS.items()):
            print(f"{code} {name}")
        return 0
    if sys.platform != "darwin":
        print("keychain probe: macOS only", file=sys.stderr)
        return 2
    return COMMANDS[args.command](Sec(), args, args.variant)


if __name__ == "__main__":
    sys.exit(main())

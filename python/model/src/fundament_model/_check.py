"""Shape checks for parsed YAML: each records a problem and returns a usable value."""

from __future__ import annotations

import re
from typing import Any

from .entities import ICMP_FAMILY, ICMP_TYPES, PLAIN_PROTOS, PROTOS, PortRange

_RANGE = re.compile(r"\d+(-\d+)?")
_LABEL = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"
NAME = re.compile(rf"{_LABEL}")
DOTTED = re.compile(rf"{_LABEL}(\.{_LABEL})*")
# A site's name: what a person's machine keeps the site's keys and settings under, the grammar
# of the approval tools' formats.
SITE_NAME = re.compile(r"[a-z]([a-z0-9-]{0,30}[a-z0-9])?")
SITE_NAME_RULE = ("a lowercase letter, then lowercase letters, digits or -, the last no -, at "
                  "most 32 characters")
# The names that meet a directory of the product's where a release before kept a site's store
# or state under its bare name, and what lies there.
SITE_NAMES_TAKEN = {
    "converge": "~/.config/fundament/secrets/converge holds the converge settings of every "
                "site, and would be taken for this site's store of an earlier release"}
MAC = re.compile(r"([0-9a-f]{2}:){5}[0-9a-f]{2}")
# A cloud provider's region keeps the provider's spelling (upper case, an underscore,
# a dot); the grammar is the driver's, the model only refuses whitespace and an empty value.
REGION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
# A pool's on-host name follows ZFS's grammar: a letter, then letters, digits, `_`,
# `-`, `.` and `:`; never a reserved vdev word, `log`, or a Solaris device name (`c0...`).
ZPOOL = re.compile(r"[A-Za-z][A-Za-z0-9_.:-]*")
_ZPOOL_RESERVED = re.compile(r"(mirror|raidz|draid|spare|c[0-9]).*|log")
ZPOOL_RULE = ("a letter, then letters, digits, _, -, . or :, not a reserved word (mirror, "
              "raidz, draid, spare, log, c<digit>)")


def zpool_name_problem(name: str) -> str | None:
    """Why ZFS would refuse `name` as a pool name; None where it would not."""
    if not ZPOOL.fullmatch(name) or _ZPOOL_RESERVED.fullmatch(name):
        return f"pool name {name!r} is not {ZPOOL_RULE}"
    return None
# An OS definition's key: dots for a release (`NAME` has none), no brace, percent or hash.
OS_KEY = re.compile(r"[a-z0-9][a-z0-9.-]*[a-z0-9]")
# A collection role's fully qualified name, Ansible's charset per segment and exactly three
# segments: a path, a bare name or a `..` never reaches include_role (C2).
ROLE = re.compile(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*")
# Ansible's special tags: valid names, but they change what runs (`always` runs a role under
# every --tags, `never` skips it unless named), so no row and no --tags may carry one.
ANSIBLE_TAGS = ("all", "always", "never", "tagged", "untagged")
# A POSIX portable login (useradd's default rule), at most 32 (shadow-utils' limit): a name
# that reaches ssh, sudoers or chown as one word, never an option, a quote or a line break.
# Always fullmatch: with match, `$` admits a trailing newline.
LOGIN = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
LOGIN_RULE = "a lowercase letter or _, then lowercase letters, digits, _ or -, at most 32"
# The login of an account at an off-site provider: the provider names it, so it may start with a
# digit. It stands in `user@host`, restic's `sftp:` location and the words of its ssh command:
# never a leading dash (an option), a blank, a quote, `@`, `:`, `/`, `%` or a line break.
OFFSITE_LOGIN = re.compile(r"[a-z0-9_][a-z0-9_-]{0,31}")
OFFSITE_LOGIN_RULE = ("a lowercase letter, a digit or _, then lowercase letters, digits, _ or -, "
                      "at most 32; in quotes where it is all digits")


def ref_entity(login: str) -> str:
    """A login as the entity segment of its secret refs (`account/<segment>/password`): a ref
    segment is a slug and a realm's login need not be. The load refuses two logins of one
    segment and a login with none (`load_identity`)."""
    return login.strip("_-").replace("_", "-")

_MISSING = object()


class Check:
    def __init__(self) -> None:
        self.problems: list[str] = []

    def add(self, problem: str) -> None:
        self.problems.append(problem)

    def mapping(self, data: Any, where: str, required: tuple[str, ...] = (),
                optional: tuple[str, ...] = ()) -> bool:
        """True when `data` is a mapping with every required key and no other
        than the optional ones."""
        if not isinstance(data, dict):
            self.add(f"{where}: expected a mapping, got {type(data).__name__}")
            return False
        missing = [k for k in required if k not in data]
        unknown = sorted(str(k) for k in data if k not in required and k not in optional)
        if missing:
            self.add(f"{where}: missing {', '.join(missing)}")
        if unknown:
            allowed = ", ".join((*required, *optional))
            self.add(f"{where}: unknown key(s) {', '.join(unknown)} (allowed: {allowed})")
        return not missing and not unknown

    def _absent(self, key: str, where: str, default: Any) -> Any:
        """An absent or null key: the default, or a problem when it is required."""
        if default is _MISSING:
            self.add(f"{where}: missing {key}")
            return None
        return default

    def text(self, data: dict, key: str, where: str, default: Any = _MISSING,
             pattern: re.Pattern[str] | None = None, choices: Any = None) -> Any:
        value = data.get(key)
        if value is None:
            return self._absent(key, where, default)
        if not isinstance(value, str) or not value:
            self.add(f"{where}: {key} {value!r} is not a non-empty string")
            return None
        if pattern is not None and not pattern.fullmatch(value):
            self.add(f"{where}: {key} {value!r} is not a valid name")
            return None
        if choices is not None and value not in choices:
            self.add(f"{where}: {key} {value!r} is not one of {', '.join(sorted(choices))}")
            return None
        return value

    def login(self, data: dict, key: str, where: str, default: Any = _MISSING) -> Any:
        """A field naming a remote account: a LOGIN, or a problem naming the field."""
        return self._login(data, key, where, default, LOGIN, LOGIN_RULE)

    def offsite_login(self, data: dict, key: str, where: str, default: Any = _MISSING) -> Any:
        """A field naming an account at an off-site provider: an OFFSITE_LOGIN."""
        return self._login(data, key, where, default, OFFSITE_LOGIN, OFFSITE_LOGIN_RULE)

    def _login(self, data: dict, key: str, where: str, default: Any,
               pattern: re.Pattern[str], rule: str) -> Any:
        value = data.get(key)
        if value is None:
            return self._absent(key, where, default)
        if not isinstance(value, str) or not pattern.fullmatch(value):
            self.add(f"{where}: {key} {value!r} is not a login name ({rule})")
            return None
        return value

    def integer(self, data: dict, key: str, where: str, default: Any = _MISSING,
                low: int | None = None, high: int | None = None) -> Any:
        value = data.get(key)
        if value is None:
            return self._absent(key, where, default)
        if isinstance(value, bool) or not isinstance(value, int):
            self.add(f"{where}: {key} {value!r} is not an integer")
            return None
        if (low is not None and value < low) or (high is not None and value > high):
            self.add(f"{where}: {key} {value} is outside {low}..{high}")
            return None
        return value

    def flag(self, data: dict, key: str, where: str, default: bool = False) -> bool:
        value = data.get(key, default)
        if not isinstance(value, bool):
            self.add(f"{where}: {key} {value!r} is not true or false")
            return default
        return value

    def names(self, data: dict, key: str, where: str,
              pattern: re.Pattern[str] | None = None) -> tuple[str, ...]:
        value = data.get(key) or []
        if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
            self.add(f"{where}: {key} is not a list of names")
            return ()
        bad = [v for v in value if pattern is not None and not pattern.fullmatch(v)]
        if bad:
            self.add(f"{where}: {key}: {', '.join(bad)} not valid name(s)")
        dup = sorted({v for v in value if value.count(v) > 1})
        if dup:
            self.add(f"{where}: {key} lists {', '.join(dup)} twice")
        return tuple(dict.fromkeys(v for v in value if v not in bad))

    def endpoint(self, spec: dict, where: str) -> tuple[str, PortRange | None] | None:
        """(proto, ports) of an endpoint: a port or an `a-b` range for tcp and
        udp, none for ICMP or a plain IP protocol (esp)."""
        proto = self.text(spec, "proto", where, choices=PROTOS)
        if proto is None:
            return None
        port = spec.get("port")
        if proto in ICMP_FAMILY or proto in PLAIN_PROTOS:
            if port is not None:
                self.add(f"{where}: {proto} has no port")
                return None
            return proto, None
        if isinstance(port, int) and not isinstance(port, bool):
            first = last = port
        elif isinstance(port, str) and _RANGE.fullmatch(port):
            first, _, last = port.partition("-")
            first, last = int(first), int(last or first)
        else:
            self.add(f"{where}: port {port!r} is not a port or a range like 60000-60010")
            return None
        if not 1 <= first <= last <= 65535:
            self.add(f"{where}: port {port} is outside 1..65535 or runs backwards")
            return None
        return proto, PortRange(first, last)

    def icmp_types(self, spec: dict, proto: str, where: str) -> tuple[str, ...]:
        """An ICMP endpoint's message types; none on a port endpoint."""
        if "icmp_types" not in spec:
            return ()
        if proto not in ICMP_FAMILY:
            self.add(f"{where}: icmp_types belong to an icmp or icmpv6 endpoint")
            return ()
        types = self.names(spec, "icmp_types", where)
        bad = [t for t in types if t not in ICMP_TYPES]
        if bad:
            self.add(f"{where}: icmp_types {', '.join(bad)} not one of "
                     f"{', '.join(sorted(ICMP_TYPES))}")
        return tuple(t for t in types if t not in bad)

    def mac(self, value: Any, where: str) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool):
            # YAML 1.1 reads an unquoted 12:34:56:... as a base-60 integer.
            self.add(f"{where}: MAC {value!r} was read as a number; quote it")
            return None
        text = str(value).strip().lower()
        if not MAC.fullmatch(text):
            self.add(f"{where}: {value!r} is not a MAC address")
            return None
        return text

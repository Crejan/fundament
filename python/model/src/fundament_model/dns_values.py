"""When two spellings of a public record are one record. The load's check of dns-records.yml and
both providers' plan filters compare with this, so a run refuses what the load refuses."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

# Types whose values stand side by side at one name: only these are withdrawn value by value.
MULTI_VALUE_TYPES = ("TXT", "MX", "CAA", "SRV", "NS")
# Types whose value is a host name, where case and a trailing dot are not data.
HOSTNAME_TYPES = ("CNAME", "MX", "NS", "SRV", "PTR", "ALIAS")
# The words of a value that states its priority itself: `10 mx`, `0 5 5060 sip`.
_WORDS_WITH_PRIO = {"MX": 2, "SRV": 4}


def short(value: Any, limit: int = 40) -> str:
    """A value short enough for one report line: a long one keeps its first and last characters
    and its length, enough to tell two apart."""
    text = str(value if value is not None else "")
    if len(text) <= limit:
        return text
    return f"{text[:16]}...{text[-16:]} ({len(text)} chars)"


def record_fqdn(name: Any, zone: str) -> str:
    """Zone-file naming: `@`, the bare zone, a relative label and a full name all resolve."""
    n = str(name if name is not None else "").strip().rstrip(".")
    if n in ("", "@", zone):
        return zone
    if n.endswith("." + zone):
        return n
    return f"{n}.{zone}"


def split_prio(rtype: str, content: str) -> tuple[int | None, str]:
    """(the priority the value states in front, the rest); (None, content) where it states none."""
    words = content.split()
    if words and len(words) == _WORDS_WITH_PRIO.get(rtype) and words[0].isdigit():
        return int(words[0]), " ".join(words[1:])
    return None, content


def _unquoted(text: str) -> str:
    return text[1:-1] if len(text) > 1 and text[0] == text[-1] == '"' else text


def value_key(rtype: str, content: Any, prio: Any = None,
              unquote: Callable[[str], str] = _unquoted) -> tuple[int | None, str]:
    """(priority, value) in the form two sides compare in. A priority in front of the value wins
    over `prio`. `unquote` reads a TXT value's quoted form; a provider that returns one as
    several strings passes its own."""
    stated, text = split_prio(rtype, str(content if content is not None else "").strip())
    if rtype == "TXT":
        text = unquote(text)
    if rtype in HOSTNAME_TYPES:
        text = text.rstrip(".").lower()
    if stated is None and prio not in (None, ""):
        stated = int(prio)
    return stated, text


def withdraws(rtype: str, withdrawn: Any, content: Any, prio: Any = None,
              unquote: Callable[[str], str] = _unquoted) -> bool:
    """Whether a `remove` value names this one. A withdrawn MX or SRV value without a priority
    names it at every priority."""
    wanted_prio, wanted = value_key(rtype, withdrawn, unquote=unquote)
    found_prio, found = value_key(rtype, content, prio, unquote)
    return wanted == found and wanted_prio in (None, found_prio)

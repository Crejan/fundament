"""Refs: the one name of a secret, never a file name or a path.

`site/<key>(/<key>)*` or `<namespace>/<entity>/<key>(/<key>)*`; every segment is the
model's slug (lower case, digits, inner hyphens), so a ref cannot hold `..`, a hidden
file or an extension, and maps onto a file path or a keychain account unchanged.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .errors import RefError

NAMESPACES = ("host", "service", "account", "person")
SITE = "site"
# A part of a site keeps its refs in the site's store behind `parts/<part>/`, and its public
# halves under `public/parts/<part>/`; a part's file is `parts/<part>.yml` of the site.
PARTS = "parts"
# Long enough for any derived key, short enough for every file system and keychain account.
MAX_SEGMENT = 200
_SEGMENT = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?")


class Ref(str):
    """A validated ref; construct through `parse_ref`."""

    __slots__ = ()

    @property
    def parts(self) -> tuple[str, ...]:
        return tuple(self.split("/"))

    @property
    def namespace(self) -> str:
        return self.parts[0]

    @property
    def entity(self) -> str | None:
        return None if self.namespace == SITE else self.parts[1]

    @property
    def key(self) -> str:
        return "/".join(self.parts[1:] if self.namespace == SITE else self.parts[2:])


def _segments(text: Any, what: str) -> list[str]:
    if not isinstance(text, str) or not text:
        raise RefError(f"{what} {text!r}: not a non-empty string")
    parts = text.split("/")
    for part in parts:
        if len(part) > MAX_SEGMENT:
            raise RefError(f"{what} {text!r}: a segment is longer than {MAX_SEGMENT}")
        if not _SEGMENT.fullmatch(part):
            raise RefError(f"{what} {text!r}: segment {part!r} is not a slug "
                           "(lower case, digits, inner hyphens)")
    return parts


def parse_ref(text: Any) -> Ref:
    parts = _segments(text, "ref")
    if parts[0] == SITE:
        if len(parts) < 2:
            raise RefError(f"ref {text!r}: site/<key> needs a key")
    elif parts[0] in NAMESPACES:
        if len(parts) < 3:
            raise RefError(f"ref {text!r}: {parts[0]}/<entity>/<key> needs an entity and a key")
    else:
        raise RefError(f"ref {text!r}: namespace {parts[0]!r} is not one of "
                       f"{', '.join((SITE, *NAMESPACES))}")
    return Ref(text)


def parse_stored(text: Any) -> Ref:
    """A name as a provider holds it: a site's ref, or a part's behind `parts/<part>/`. A
    provider recognises both, so what it checks of a stored value it checks of a part's too.
    A site's store leaves the parts' names out (`Store`), a part's is handed its own alone
    (`provider.Scoped`)."""
    parts = _segments(text, "ref")
    if parts[0] != PARTS:
        return parse_ref(text)
    if len(parts) < 3:
        raise RefError(f"ref {text!r}: {PARTS}/<part>/<ref> needs a part and a ref")
    parse_ref("/".join(parts[2:]))
    return Ref(text)


def parse_prefix(text: Any) -> str:
    """A ref prefix on whole segments (`host`, `host/h1`, `site/licences`), for routes and list."""
    parts = _segments(text, "prefix")
    if parts[0] not in (SITE, *NAMESPACES):
        raise RefError(f"prefix {text!r}: namespace {parts[0]!r} is not one of "
                       f"{', '.join((SITE, *NAMESPACES))}")
    return text


def under(ref: str, prefix: str) -> bool:
    """`ref` lies under `prefix` on whole segments; the empty prefix holds every ref."""
    return not prefix or ref == prefix or ref.startswith(prefix + "/")


def entity_check(view: Any) -> Callable[[Ref], str | None]:
    """The model's entity rule as a validator: a problem line, or None when the ref is fine.

    `view.entities` maps a namespace to the entity names the model knows, or to None when
    the model does not model that namespace yet (accepted; `check` notes it).
    """
    entities = view.entities

    def check(ref: Ref) -> str | None:
        if ref.namespace == SITE:
            return None
        known = entities.get(ref.namespace)
        if known is None or ref.entity in known:
            return None
        return f"{ref}: {ref.namespace} {ref.entity!r} is not in the model"

    return check

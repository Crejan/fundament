"""The site's store binding: a primary provider type and routes by ref prefix.

A ref's provider is a function of the ref alone (longest prefix on whole segments, else
the primary): no search, no ref in two places. A value past a provider's limits is
refused, never sent elsewhere; a route is how the site sends a prefix to a second type.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .errors import RefError
from .refs import parse_prefix, under

_TYPE = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?")


@dataclass(frozen=True)
class Route:
    prefix: str
    type: str


@dataclass(frozen=True)
class StoreConfig:
    type: str
    routes: tuple[Route, ...] = ()

    @property
    def types(self) -> list[str]:
        return list(dict.fromkeys([self.type, *(r.type for r in self.routes)]))

    def provider_for(self, ref: str) -> str:
        matches = [r for r in self.routes if under(ref, r.prefix)]
        if not matches:
            return self.type
        return max(matches, key=lambda r: len(r.prefix)).type


def parse_config(data: Any, where: str, problems: list[str]) -> StoreConfig | None:
    """`{type, routes?}` with routes a mapping of ref prefix to provider type, collect-all."""
    if not isinstance(data, dict):
        problems.append(f"{where}: secrets is a mapping {{type, routes?}}")
        return None
    before = len(problems)
    unknown = sorted(str(k) for k in data if k not in ("type", "routes"))
    if unknown:
        problems.append(f"{where}: secrets: unknown key(s) {', '.join(unknown)} "
                        "(allowed: type, routes)")
    type_ = data.get("type")
    if not isinstance(type_, str) or not _TYPE.fullmatch(type_):
        problems.append(f"{where}: secrets.type {type_!r} is not a provider type name")
    routes_data = data.get("routes") or {}
    routes: list[Route] = []
    if not isinstance(routes_data, dict):
        problems.append(f"{where}: secrets.routes is a mapping of ref prefix to provider type")
        routes_data = {}
    for prefix, target in routes_data.items():
        try:
            parse_prefix(prefix)
        except RefError as exc:
            problems.append(f"{where}: secrets.routes: {exc}")
            continue
        if not isinstance(target, str) or not _TYPE.fullmatch(target):
            problems.append(f"{where}: secrets.routes {prefix}: {target!r} is not a type name")
        elif target == type_:
            problems.append(f"{where}: secrets.routes {prefix}: routes to the primary type")
        else:
            routes.append(Route(prefix, target))
    if len(problems) > before:
        return None
    return StoreConfig(type_, tuple(routes))

"""Secret slots: what a catalogue entry declares, from which the query layer derives refs.

`parse_slot` follows the model's collect-all style: it appends problem lines and returns
None, so one model load reports every bad slot at once.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .errors import GeneratorError, RefError
from .kinds import KINDS
from .refs import SITE, Ref, parse_ref

GATES = ("stop", "generate", "mint")
_KEYS = ("key", "kind", "gate", "required", "generator", "params", "replace", "pinned")


@dataclass(frozen=True)
class Slot:
    key: str
    kind: str
    gate: str
    required: bool
    generator: str | None = None
    params: Mapping[str, Any] = field(default_factory=dict, hash=False)
    # A play's `secret_put` may overwrite a present value only where the slot says so:
    # a target that re-mints (a rotated keytab) has already voided the old value.
    replace: bool = False
    # `put --replace` is refused: hosts trust the stored value's public half, so a swap in
    # one step locks out whoever logs in with it (the automation key, decision 53).
    pinned: bool = False


@dataclass(frozen=True)
class DerivedSlot:
    ref: Ref
    slot: Slot


def parse_slot(data: Any, where: str, problems: list[str]) -> Slot | None:
    if not isinstance(data, dict):
        problems.append(f"{where}: a slot is a mapping {{key, kind, gate, required?, "
                        "generator?, params?, replace?, pinned?}}")
        return None
    before = len(problems)
    unknown = sorted(str(k) for k in data if k not in _KEYS)
    if unknown:
        problems.append(f"{where}: unknown key(s) {', '.join(unknown)} "
                        f"(allowed: {', '.join(_KEYS)})")
    for name in ("key", "kind", "gate"):
        if name not in data:
            problems.append(f"{where}: missing {name}")
    key, kind, gate = data.get("key"), data.get("kind"), data.get("gate")
    if key is not None:
        try:
            parse_ref(f"{SITE}/{key}")
        except RefError:
            problems.append(f"{where}: key {key!r} is not slugs joined by /")
    if kind is not None and kind not in KINDS:
        problems.append(f"{where}: kind {kind!r} is not one of {', '.join(KINDS)}")
    if gate is not None and gate not in GATES:
        problems.append(f"{where}: gate {gate!r} is not one of {', '.join(GATES)}")
    required = data.get("required", True)
    if not isinstance(required, bool):
        problems.append(f"{where}: required {required!r} is not a boolean")
    replace = data.get("replace", False)
    if not isinstance(replace, bool):
        problems.append(f"{where}: replace {replace!r} is not a boolean")
    elif replace and gate != "mint":
        problems.append(f"{where}: replace applies to a mint slot only (a play writes "
                        "nothing else)")
    pinned = data.get("pinned", False)
    if not isinstance(pinned, bool):
        problems.append(f"{where}: pinned {pinned!r} is not a boolean")
    generator, params = data.get("generator"), data.get("params", {})
    if not isinstance(params, dict):
        problems.append(f"{where}: params is a mapping")
        params = {}
    if gate == "mint" and generator is not None:
        problems.append(f"{where}: a mint slot is written by its target; no generator")
    if gate == "generate":
        if generator is None:
            problems.append(f"{where}: a generate slot names its generator")
        else:
            _check_generator(generator, kind, params, where, problems)
    elif generator is not None and gate != "mint":
        _check_generator(generator, kind, params, where, problems)
    if len(problems) > before:
        return None
    return Slot(key=key, kind=kind, gate=gate, required=required, generator=generator,
                params=dict(params), replace=replace, pinned=pinned)


def _check_generator(name: Any, kind: Any, params: dict, where: str,
                     problems: list[str]) -> None:
    from .generators import generator

    try:
        gen = generator(name)
        gen.check(params)
    except GeneratorError as exc:
        problems.append(f"{where}: {exc}")
        return
    if kind is not None and gen.kind != kind:
        problems.append(f"{where}: generator {name} stores {gen.kind}, the slot is {kind}")


def slot_ref(ns: str, entity: str | None, slot: Slot) -> Ref:
    """The ref a slot derives on an entity; `site` slots have no entity."""
    if ns == SITE:
        return parse_ref(f"{SITE}/{slot.key}")
    return parse_ref(f"{ns}/{entity}/{slot.key}")

"""The product reference: every role's inputs from its `meta/argument_specs.yml` and the
profiles that run it, every playbook's plays, the catalogue (`catalogue`), and the drift of
the hand-written "What a site provides" tables.

Read from the release's own collections, so the reference is the release a site converges
with. The drift reads the release's `doc/` (`release.doc_root()`: the wheel carries it, a
source checkout has it); where none is at hand the drift is not checked and the page says so.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment

from fundament_model import entities, product_catalogue
from fundament_model.entities import Catalogue

from . import catalogue

NAMESPACE = "fundament"
PROVIDES = "## What a site provides"
_TOKEN = re.compile(r"`([a-z][a-z0-9_]*)`")


def _text(value: Any) -> str:
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return "" if value is None else str(value)


def _cell(value: Any) -> str:
    """A value as a table cell: one line, no bar."""
    return " ".join(_text(value).split()).replace("|", "\\|")


def roles(collections: Path) -> list[dict[str, Any]]:
    """Every role of the product's namespace with its entry points' options and the profile
    rows that run it, sorted."""
    run_by = _run_by(product_catalogue())
    out = []
    for spec in sorted((collections / "ansible_collections" / NAMESPACE).glob(
            "*/roles/*/meta/argument_specs.yml")):
        role_dir = spec.parent.parent
        collection = role_dir.parent.parent.name
        data = yaml.safe_load(spec.read_text()) or {}
        entries = []
        for entry, body in sorted((data.get("argument_specs") or {}).items()):
            body = body or {}
            options = []
            for name, opt in sorted((body.get("options") or {}).items()):
                opt = opt or {}
                kind = opt.get("type", "str")
                if kind == "list" and opt.get("elements"):
                    kind = f"list of {opt['elements']}"
                options.append({
                    "name": name, "type": kind, "required": bool(opt.get("required")),
                    "default": _cell(yaml.safe_dump(opt["default"], default_flow_style=True,
                                                    width=10**6).strip()
                                     .removesuffix("...").strip())
                    if "default" in opt else "",
                    "choices": _cell(", ".join(str(c) for c in opt.get("choices") or ())),
                    "description": _cell(opt.get("description"))})
            entries.append({"name": entry, "short": _cell(body.get("short_description")),
                            "description": _text(body.get("description")),
                            "options": options})
        fqcn = f"{NAMESPACE}.{collection}.{role_dir.name}"
        out.append({"collection": collection, "name": role_dir.name, "fqcn": fqcn,
                    "entries": entries, "run_by": run_by.get(fqcn, [])})
    return out


def _run_by(cat: Catalogue) -> dict[str, list[dict[str, Any]]]:
    """Role -> the profile rows that run it, each with the classes that name the profile."""
    selectors: dict[str, list[str]] = {}
    for name, cls in cat.classes.items():
        for profile in dict.fromkeys((*cls.profiles, *(
                p for ps in cls.os_profiles.values() for p in ps))):
            selectors.setdefault(profile, []).append(name)
    out: dict[str, list[dict[str, Any]]] = {}
    for profile, rows in cat.profiles.items():
        for r in rows:
            out.setdefault(r.role, []).append({
                "profile": f"[{profile}](../../catalogue/profiles.md#{profile})",
                "phase": r.phase, "when": r.when or "", "action": r.action,
                "classes": ", ".join(selectors.get(profile, ()))})
    return out


def catalogue_pages(env: Environment, cat: Catalogue | None = None) -> dict[str, str]:
    """The catalogue reference, of the product's catalogue unless `cat` names another."""
    return catalogue.pages(env, cat if cat is not None else product_catalogue())


def _leading_comment(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if line.strip() in ("", "---") and not lines:
            continue
        if not line.startswith("#"):
            break
        lines.append(line.lstrip("#").strip())
    return " ".join(lines)


def playbooks(collections: Path) -> list[dict[str, Any]]:
    out = []
    for path in sorted((collections / "ansible_collections" / NAMESPACE).glob(
            "*/playbooks/*.yml")):
        text = path.read_text()
        plays = [p for p in yaml.safe_load(text) or [] if isinstance(p, dict)]
        collection = path.parent.parent.name
        out.append({"collection": collection, "name": path.stem,
                    "fqcn": f"{NAMESPACE}.{collection}.{path.stem}",
                    "summary": _leading_comment(text),
                    "plays": [{"name": _cell(p.get("name", p.get("import_playbook", ""))),
                               "hosts": _cell(p.get("hosts", ""))} for p in plays]})
    return out


def provides_tables(text: str) -> list[tuple[int, str]]:
    """(line number, line) of each table row under a "What a site provides" heading."""
    out, inside = [], False
    for number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            inside = line.strip() == PROVIDES
            continue
        if inside and line.startswith("|"):
            out.append((number, line))
    return out


def _model_words() -> set[str]:
    """The words a row may name beside a role's input: the model schema's fields and the
    parameters of the catalogue's alert rule packs."""
    words = {f.name for _, cls in inspect.getmembers(entities, dataclasses.is_dataclass)
             for f in dataclasses.fields(cls)}
    cat = product_catalogue()
    for entry in (*cat.service_types.values(), *cat.classes.values()):
        if entry.observability is not None:
            words.update(p for pack in entry.observability.rules.values() for p in pack)
    return words


def drift(doc: Path, role_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each input a "What a site provides" row names that nothing declares: a backticked
    word that starts with a role's name and an underscore and is no option of any role, no
    field of the model and no rule pack parameter."""
    names = {r["name"] for r in role_list}
    options = {o["name"] for r in role_list for e in r["entries"] for o in e["options"]}
    options |= _model_words()
    out = []
    for page in sorted(doc.rglob("*.md")):
        for number, line in provides_tables(page.read_text()):
            for token in _TOKEN.findall(line):
                if token in options or token in names:
                    continue
                owner = sorted(n for n in names if token.startswith(f"{n}_"))
                if owner:
                    out.append({"page": page.relative_to(doc).as_posix(), "line": number,
                                "input": token, "role": owner[-1]})
    return out

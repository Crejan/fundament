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

from ..converge import play
from . import catalogue

NAMESPACE = "fundament"
PROVIDES = "## What a site provides"
_TOKEN = re.compile(r"`([a-z][a-z0-9_]*)`")
_SECTION = re.compile(r"^## ([a-z][a-z0-9_]*)$", re.M)
_SPAN_OR_LT = re.compile(r"(`+).+?\1|<", re.S)


def _escaped(text: str) -> str:
    """Plain text as Markdown: a `<` outside a code span is an entity, so a placeholder such
    as `<name>` shows instead of being taken for an HTML tag."""
    return _SPAN_OR_LT.sub(lambda m: m.group(0) if m.group(1) else "&lt;", text)


def _text(value: Any) -> str:
    if isinstance(value, list):
        return _escaped(" ".join(str(v) for v in value))
    return "" if value is None else _escaped(str(value))


def _cell(value: Any) -> str:
    """A value as a table cell: one line, no bar."""
    return " ".join(_text(value).split()).replace("|", "\\|")


def roles(collections: Path, cat: Catalogue | None = None) -> list[dict[str, Any]]:
    """Every role of the product's namespace with its entry points' options and the profile
    rows of `cat` (the product's catalogue unless it names another) that run it, sorted."""
    run_by = _run_by(cat if cat is not None else product_catalogue())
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


def contracts(doc: Path | None, at: str) -> dict[str, str]:
    """Role FQCN -> the link, from a role's reference page, to its section on its collection's
    page of the product docs (`## <role>` in `doc/<collection>.md`); `at` is where `doc/` lies
    from the reference's root. Empty where no docs are at hand."""
    out: dict[str, str] = {}
    if doc is None:
        return out
    for page in sorted(doc.glob("*.md")):
        for name in _SECTION.findall(page.read_text()):
            out[f"{NAMESPACE}.{page.stem}.{name}"] = f"../../../{at}{page.name}#{name}"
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


def catalogue_pages(env: Environment, cat: Catalogue | None = None,
                    roles: int | None = None, site_page: bool = False,
                    origin: str | None = None) -> dict[str, str]:
    """The catalogue reference, of the product's catalogue unless `cat` names another;
    `site_page`: its index points at the site catalogue page of the tree; `origin`: the site
    whose rows `cat` holds beside the product's."""
    return catalogue.pages(env, cat if cat is not None else product_catalogue(), roles,
                           site_page, origin)


def _leading_comment(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if line.strip() in ("", "---") and not lines:
            continue
        if not line.startswith("#"):
            break
        lines.append(line.lstrip("#").strip())
    return " ".join(lines)


_ANSIBLE_LINE = re.compile(rf"\bansible-playbook {NAMESPACE}\.([a-z_]+)\.([a-z_]+)")


def _play_form(text: str) -> str:
    """A playbook's usage line in the form the CLI runs it: `fundament play`, where one does."""
    return _ANSIBLE_LINE.sub(lambda m: m.group(0) if m.group(1) == play.RESERVED
                             else f"fundament play <site-dir> {m.group(1)}.{m.group(2)}", text)


_FQCN = re.compile(rf"\b{NAMESPACE}\.([a-z_]+)\.([a-z_]+)\b")
_TARGET_VAR = re.compile(r"^\{\{\s*([a-z_]+)\s*\}\}$")
TYPE_GROUP = "type_"


def playbooks(collections: Path) -> list[dict[str, Any]]:
    """Every playbook with its plays, the product roles and modules it names (`roles`,
    `modules`), the variable a target is passed in (`var`, from `hosts: "{{ var }}"`) and the
    service types whose providers it targets (`types`, from `hosts: type_<type>`)."""
    root = collections / "ansible_collections" / NAMESPACE
    out = []
    for path in sorted(root.glob("*/playbooks/*.yml")):
        text = path.read_text()
        plays = [p for p in yaml.safe_load(text) or [] if isinstance(p, dict)]
        collection = path.parent.parent.name
        hosts = [str(p.get("hosts", "")).strip() for p in plays]
        var = next((m.group(1) for h in hosts if (m := _TARGET_VAR.match(h))), None)
        named = {m.group(0): (m.group(1), m.group(2)) for m in _FQCN.finditer(text)}
        out.append({"collection": collection, "name": path.stem,
                    "fqcn": f"{NAMESPACE}.{collection}.{path.stem}",
                    "summary": _escaped(_play_form(_leading_comment(text))),
                    "roles": sorted(n for n, (c, r) in named.items()
                                    if (root / c / "roles" / r).is_dir()),
                    "modules": sorted(n for n, (c, m) in named.items()
                                      if (root / c / "plugins" / "modules" / f"{m}.py").is_file()),
                    "var": var,
                    "types": sorted({h.removeprefix(TYPE_GROUP) for h in hosts
                                     if h.startswith(TYPE_GROUP)}),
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

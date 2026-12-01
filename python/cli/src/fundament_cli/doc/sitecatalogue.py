"""The site's own catalogue page: what the site's `catalogue/` and site roles add to the
product's, so a reader finds what exists before designing it again.

The site's catalogue is the merged one (`site.catalogue`) less the product's
(`product_catalogue()`): the layers merge product first and refuse a site row named like a
product row, so every entry here is an addition; only a class value a site sets on a product
class can override, and says so with the value beneath. Each entry names the product entry it
builds on and links its reference page.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from jinja2 import Environment

from fundament_model import classes_of, product_catalogue
from fundament_model.entities import Catalogue, Site
from fundament_model.loader import site_roles_root
from fundament_model.profile_table import site_role_list

from . import catalogue
from .links import Linker, anchor

REFERENCE = "reference/catalogue/"
_BASE = {"classes": "classes", "types": "service-types", "profiles": "profiles"}


def role_anchor(role: str) -> str:
    return anchor("role", role)


def _reference(kind: str, name: str) -> str:
    return f"[{name}]({REFERENCE}{_BASE[kind]}.md#{name})"


def _spec(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    body = (yaml.safe_load(path.read_text()) or {}).get("argument_specs") or {}
    return next(iter(body.values()), None) or {}


def _readme(path: Path) -> str:
    """The first paragraph of a README that is not its title."""
    if not path.is_file():
        return ""
    for block in re.split(r"\n\s*\n", path.read_text()):
        text = " ".join(block.split())
        if text and not text.startswith("#"):
            return text
    return ""


def _role_text(root: Path, role: str) -> str:
    namespace, collection, name = role.split(".")
    where = root / "ansible_collections" / namespace / collection / "roles" / name
    spec = _spec(where / "meta" / "argument_specs.yml")
    text = spec.get("short_description") or spec.get("description")
    if isinstance(text, list):
        text = " ".join(text)
    return " ".join(str(text).split()) if text else _readme(where / "README.md")


def _link_names(text: str, kind: str, link: Linker, under: Catalogue) -> str:
    """The names of `text` that are classes or profiles (`kind`), as links: the site's own to
    this page, those beneath it (`under`) to their reference page."""
    rows = under.classes if kind == "class" else under.profiles

    def one(m: re.Match[str]) -> str:
        name = m.group(0)
        if link.target(kind, name):
            return link(kind, name)
        return _reference("classes" if kind == "class" else "profiles", name) \
            if name in rows else name
    return re.sub(r"[A-Za-z0-9][A-Za-z0-9_.-]*", one, text)


def _classes(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    cat, under = site.catalogue, base
    mine = {n: c for n, c in cat.classes.items() if n not in under.classes}
    shown = {c["name"]: c for c in catalogue.classes(cat) if c["name"] in mine}
    out = []
    for name, cls in mine.items():
        implied = [i for i in cls.implies if i in base.classes]
        kinds = {"Implies": "class", "All implied": "class", "Profiles": "profile",
                 "Profiles through implied classes": "profile"}
        facts = [(label, _link_names(text, kinds[label], link, under) if label in kinds
                  else text) for label, text in shown[name]["facts"]]
        roles = list(dict.fromkeys(
            r.role for p in catalogue._class_profiles(cls) for r in cat.profiles.get(p, ())))
        if roles:
            facts.append(("Roles through its profiles", ", ".join(
                link("role", r) if link.target("role", r) else f"`{r}`" for r in roles)))
        carriers = sorted(h for h in site.hosts if name in classes_of(site, h))
        out.append({
            "name": name, "anchor": anchor("class", name),
            "adds": "Adds a class to the product's" + (
                "; implies the product class " + ", ".join(
                    _reference("classes", i) for i in implied) if implied else ""),
            "description": cls.description, "facts": facts,
            "hosts": link.many("host", carriers)})
    return out


def _types(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    cat = site.catalogue
    shown = {t["name"]: t for t in catalogue.service_types(cat)
             if t["name"] not in base.service_types}
    out = []
    for name, t in shown.items():
        services = sorted(s.name for s in site.services.values() if s.type == name)
        out.append({"name": name, "anchor": anchor("type", name),
                    "adds": "Adds a service type to the product's",
                    "description": t["description"], "facts": t["facts"], "params": t["params"],
                    "services": link.many("service", services)})
    return out


def _profiles(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    cat = site.catalogue
    out = []
    for p in catalogue.profiles(cat, "reference"):
        if p["name"] in base.profiles:
            continue
        rows = [{**r, "role": link("role", r["role"].strip("`")) if r["role"].startswith("`")
                 and link.target("role", r["role"].strip("`")) else r["role"]}
                for r in p["rows"]]
        out.append({"name": p["name"], "anchor": anchor("profile", p["name"]),
                    "adds": "Adds a profile to the product's",
                    "description": p["description"],
                    "classes": link.many("class", catalogue._selectors(cat).get(p["name"], [])),
                    "rows": rows})
    return out


def _hardware(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    out = []
    for name, hw in sorted(site.catalogue.hardware.items()):
        if name in base.hardware:
            continue
        users = sorted(h for h, host in site.hosts.items() if host.hardware == name)
        out.append({"name": f'<a id="{anchor("hardware", name)}"></a>{name}',
                    "effect": "adds", "what": catalogue._short(hw.description),
                    "board": f"{hw.manufacturer} {hw.model}", "cpu": hw.cpu or "",
                    "memory": hw.memory or "", "cores": hw.cores or "",
                    "hosts": link.many("host", users)})
    return out


def _values(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    """The site's class values; one on a key the product's class values set too wins over
    the product's, and says which it replaces."""
    cat = site.catalogue
    out = []
    for cls, values in sorted(cat.site_class_params.items()):
        for key, value in sorted(values.items()):
            product = base.class_params.get(cls, {})
            if cls not in base.classes:
                effect = "adds, on the site's own class"
            elif key in product:
                effect = f"overrides the product's value {catalogue._value(product[key])}"
            else:
                effect = "adds, on a product class"
            out.append({"cls": _class(cls, link, base),
                        "key": key, "value": catalogue._value(value), "effect": effect})
    return out


def _class(cls: str, link: Linker, base: Catalogue) -> str:
    return (link("class", cls) if link.target("class", cls)
            else _reference("classes", cls) if cls in base.classes else cls)


def _part_values(part: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    """A part's class values (`values` of its file): the level above the site's, on the
    part's hosts."""
    cat = part.catalogue
    out = []
    for cls, values in sorted(cat.part_class_params.items()):
        for key, value in sorted(values.items()):
            site, product = cat.site_class_params.get(cls, {}), base.class_params.get(cls, {})
            effect = (f"overrides the site's value {catalogue._value(site[key])}" if key in site
                      else f"overrides the product's value {catalogue._value(product[key])}"
                      if key in product else "adds, on the part's hosts")
            out.append({"cls": _class(cls, link, base),
                        "key": key, "value": catalogue._value(value), "effect": effect})
    return out


def _entitlements(site: Site, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    mine = {f"class {n}" for n in site.catalogue.classes if n not in base.classes} | {
        f"service type {n}" for n in site.catalogue.service_types
        if n not in base.service_types}
    return [{**e, "effect": "adds"} for e in catalogue.entitlements(site.catalogue)
            if e["origin"] in mine]


def _roles(site: Site, site_dir: Path, link: Linker, base: Catalogue) -> list[dict[str, Any]]:
    cat = site.catalogue
    root = site_roles_root(site_dir)
    carriers: dict[str, list[str]] = {}
    for host in sorted(site.hosts):
        for entry in site_role_list(site, host):
            carriers.setdefault(entry.role, []).append(host)
    out = []
    for name, spec in sorted(cat.roles.items()):
        if not spec.site:
            continue
        inputs = catalogue._param_rows(spec.params)
        for row in inputs:
            row["set_by"] = ("the profile row's binding" if row["name"] in spec.bound else
                             "a secret slot of the host's class"
                             if row["name"] in spec.secrets else "")
        profiles = [p for p, rows in cat.profiles.items() if any(r.role == name for r in rows)]
        out.append({
            "name": name, "anchor": role_anchor(name),
            "adds": "Adds a site role; it runs on its host through "
                    "[fundament.linux.site_role](reference/roles/linux/site_role.md)",
            "what": _role_text(root, name), "inputs": inputs,
            "profiles": ", ".join(
                link("profile", p) if link.target("profile", p)
                else _reference("profiles", p) for p in profiles),
            "hosts": link.many("host", carriers.get(name, []))})
    return out


def data(site: Site, site_dir: Path, link: Linker) -> dict[str, Any]:
    base = product_catalogue()
    out = {"classes": _classes(site, link, base), "types": _types(site, link, base),
           "profiles": _profiles(site, link, base),
           "hardware": _hardware(site, link, base), "values": _values(site, link, base),
           "entitlements": _entitlements(site, link, base),
           "roles": _roles(site, site_dir, link, base)}
    out["empty"] = not any(out.values())
    return out


def counts(page: dict[str, Any]) -> dict[str, int]:
    return {k: len(v) for k, v in page.items() if k != "empty"}


def page(env: Environment, site: Site, site_dir: Path, link: Linker,
         parts: Iterable[Site] = ()) -> str:
    """The site's catalogue, and the class values each of `parts`, its parts' loads, states."""
    base = product_catalogue()
    return env.get_template("site-catalogue.md.j2").render(
        link=link, parts=[(p.part.name, rows) for p in parts
                          if (rows := _part_values(p, link, base))],
        **data(site, site_dir, link)).rstrip("\n") + "\n"

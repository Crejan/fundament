"""The catalogue reference: every class, service type, profile, predicate, binding, implicit
flow kind, secret slot, entitlement, grant and account the catalogue holds, each with what it
is for. One page per kind under `reference/catalogue/` and an index of them all.

Rendered from a `Catalogue` and the model package's registries (predicates, bindings, flow
kinds, entity slots, rights), so the pages are the release a site converges with.
"""

from __future__ import annotations

import inspect
import re
from typing import Any

import yaml
from jinja2 import Environment

from fundament_model import bindings as binding_module
from fundament_model.derived import ADMITS, DEFAULT_MODES, FIXED_KINDS
from fundament_model.entities import (
    Account,
    Catalogue,
    CatalogueSlot,
    CommandAccount,
    Contribution,
    Entitlement,
    Grant,
    HostClass,
    ParamSpec,
    ServiceType,
)
from fundament_model.entitlements import EFFECTS, GROUP_PREFIX, RIGHTS
from fundament_model.profile_table import PREDICATES
from fundament_model.query import expand_classes
from fundament_model.secret_slots import entity_slots

PREFIX = "reference/catalogue"
NAMESPACE = "fundament."
LONG = 160
# A leading work label (`hosted-dir: `) and a citation of a decision say nothing
# to a reader of the reference.
_LABEL = re.compile(r"^[a-z0-9-]+: (?=[a-z`])")
_CITATION = re.compile(r" \((decision|design note)[^()]*(\([^()]*\))?[^()]*\)")


def _short(text: str | None) -> str:
    """The first sentence of a text, on one line and at most LONG characters."""
    line = " ".join((text or "").split())
    line = _CITATION.sub("", _LABEL.sub("", line))
    first = re.split(r"(?<=\.)\s", line, maxsplit=1)[0]
    if len(first) > LONG:
        first = first[:LONG].rsplit(" ", 1)[0] + " ..."
    return first[:1].upper() + first[1:]


def _names(values: Any) -> str:
    return ", ".join(str(v) for v in values)


def _value(value: Any) -> str:
    if value is None:
        return ""
    return yaml.safe_dump(value, default_flow_style=True, width=10**6).strip() \
        .removesuffix("...").strip()


def role_link(role: str, up: str = "..") -> str:
    """A product role as a link to its reference page, any other role as code."""
    if not role.startswith(NAMESPACE):
        return f"`{role}`"
    _, collection, name = role.split(".")
    return f"[{role}]({up}/roles/{collection}/{name}.md)"


def _slot_rows(slots: tuple[CatalogueSlot, ...], owner: str = "") -> list[dict[str, Any]]:
    out = []
    for s in slots:
        notes = [n for n, on in (("optional", not s.slot.required), ("pinned", s.slot.pinned),
                                 ("replace", s.slot.replace),
                                 ("with a placement", s.placed is True),
                                 ("without a placement", s.placed is False)) if on]
        out.append({"owner": owner, "ns": s.ns, "key": s.slot.key, "kind": s.slot.kind,
                    "gate": s.slot.gate, "generator": s.slot.generator or "",
                    "notes": ", ".join(notes)})
    return out


def _observability(block: Contribution | None) -> str:
    if block is None:
        return ""
    parts = [(what, values) for what, values in (
        ("rules", list(block.rules)), ("dashboards", block.dashboards),
        ("collectors", [c["name"] for c in block.collectors]), ("diag verbs", block.verbs),
        ("units", block.units), ("probes", [p["kind"] for p in block.probes])) if values]
    return "; ".join(f"{what} {_names(values)}" for what, values in parts)


def _blocks(entry: HostClass | ServiceType) -> list[tuple[str, str]]:
    """What a class or a type contributes, as (label, text) where it has any."""
    return [(label, text) for label, text in (
        ("Secret slots", "; ".join(
            f"{r['ns']} {r['key']} ({', '.join(filter(None, (r['kind'], r['gate'], r['notes'])))})"
            for r in _slot_rows(entry.secrets))),
        ("Grants", _names(entry.grants)),
        ("Accounts", _names(entry.accounts)),
        ("Command accounts", _names(entry.command_accounts)),
        ("Entitlements", _names(entry.entitlements)),
        ("Observability", _observability(entry.observability))) if text]


def _profile_text(cls: HostClass) -> str:
    if cls.os_profiles:
        return "; ".join(f"{family}: {_names(names)}"
                         for family, names in cls.os_profiles.items())
    return _names(cls.profiles)


def _class_profiles(cls: HostClass) -> list[str]:
    return [*cls.profiles, *(p for ps in cls.os_profiles.values() for p in ps)]


def _kernel(cls: HostClass) -> str:
    k = cls.kernel
    if k is None:
        return ""
    parts = [f"flavour {k.flavour}" if k.flavour else "",
             f"isolated CPUs {k.isolated_cpus}" if k.isolated_cpus else "",
             f"boot line adds {' '.join(k.add)}" if k.add else "",
             f"boot line drops {' '.join(k.remove)}" if k.remove else ""]
    return "; ".join(p for p in parts if p)


def classes(cat: Catalogue) -> list[dict[str, Any]]:
    out = []
    for name, cls in cat.classes.items():
        closure = [c for c in cat.classes if c in expand_classes(cat, (name,)) and c != name]
        inherited = list(dict.fromkeys(
            p for c in closure if c in cat.classes for p in _class_profiles(cat.classes[c])))
        flags = [f for f, on in (("carries guests", cls.guests),
                                 ("encrypted layout", cls.encrypted),
                                 ("joins the realm", cls.realm),
                                 ("runs without the directory client", cls.directory_client))
                 if on]
        facts = [(label, text) for label, text in (
            ("Kinds", _names(cls.kinds) if cls.kinds else "any"),
            ("Implies", _names(cls.implies)),
            ("All implied", _names(closure) if closure != list(cls.implies) else ""),
            ("Profiles", _profile_text(cls)),
            ("Profiles through implied classes", _names(inherited)),
            ("Presence", cls.presence or ""),
            ("Kernel", _kernel(cls)),
            ("Resolver", cls.resolver or ""),
            ("Shared slots", _names(f"{k} at {v}" for k, v in sorted(cls.shared_slots.items()))),
            ("Flags", _names(flags)),
            ("Class values", _names(k.rpartition(".")[2]
                                    for k in cat.class_params.get(name, {}))),
            *_blocks(cls)) if text]
        out.append({"name": name, "what": _short(cls.description),
                    "description": cls.description, "facts": facts})
    return out


def _param_rows(params: dict[str, ParamSpec]) -> list[dict[str, Any]]:
    out = []
    for name, spec in params.items():
        kind = spec.type
        if spec.fields:
            kind = f"record {{{_names(spec.fields)}}}"
        elif spec.choices:
            kind = f"enum {_names(spec.choices)}"
        out.append({"name": name, "type": kind,
                    "default": "" if spec.required else _value(spec.default),
                    "required": spec.required, "role_only": spec.role_only})
    return out


def _port(ports: Any) -> str:
    if ports is None:
        return ""
    if ports.first == ports.last:
        return f"{ports.first}/"
    return f"{ports.first}-{ports.last}/"


def service_types(cat: Catalogue) -> list[dict[str, Any]]:
    out = []
    for name, st in cat.service_types.items():
        endpoints = [f"{e.name} {_port(e.ports)}{e.proto}" for e in st.endpoints]
        flags = [f for f, on in (
            ("leases (DHCP server)", st.leases), ("serves every person", st.persons),
            ("authenticates its own users", st.own_auth), ("gates OIDC itself", st.oidc_gate),
            ("trusts the proxy's headers", st.trusts_proxy), ("is a proxy", st.proxy),
            ("plain HTTP behind a TLS proxy", st.tls_front), ("offers actions to agents",
                                                            st.agents),
            ("is the directory", st.directory is not None),
            ("reads the realm CA", st.realm_ca is not None),
            ("signs in at the IdP", st.sso is not None),
            ("at the site's own IdP only", bool(st.sso and st.sso["own_idp_only"])),
            ("has a restore", st.restore is not None),
            ("receives a certificate", st.certificate is not None)) if on]
        facts = [(label, text) for label, text in (
            ("Tier", st.tier or "derived"),
            ("Endpoints", _names(endpoints)),
            ("Units", _names(st.units)),
            ("Exports", st.exports or ""),
            ("Private endpoints", _names(st.private_endpoints)),
            ("Monitoring", f"{st.monitoring['exporter']} on {st.monitoring['endpoint']}"
             if st.monitoring else ""),
            ("Flags", _names(flags)),
            ("Deliveries", _names(st.deliveries)),
            ("For its users", st.user_text or ""),
            ("Rights by param", "; ".join(f"`{k}`: {v}" for k, v in st.user_rights.items())),
            *_blocks(st)) if text]
        out.append({"name": name, "what": _short(st.description),
                    "description": st.description, "facts": facts,
                    "params": _param_rows(st.params)})
    return out


def _selectors(cat: Catalogue) -> dict[str, list[str]]:
    """Profile -> the classes that name it, directly or for an OS family."""
    out: dict[str, list[str]] = {}
    for name, cls in cat.classes.items():
        for profile in dict.fromkeys(_class_profiles(cls)):
            out.setdefault(profile, []).append(name)
    return out


def profiles(cat: Catalogue, up: str = "..") -> list[dict[str, Any]]:
    selectors = _selectors(cat)
    order = {phase: n for n, phase in enumerate(cat.phases)}
    out = []
    for name, table in cat.profiles.items():
        rows = sorted(table, key=lambda r: (order.get(r.phase, len(order)), r.position))
        out.append({"name": name, "what": _short(cat.profile_descriptions.get(name)),
                    "description": cat.profile_descriptions.get(name, ""),
                    "classes": _names(selectors.get(name, ())),
                    "rows": [{"role": role_link(r.role, up), "phase": r.phase,
                              "when": r.when or "", "bind": _names(r.bind),
                              "os": _names(r.os),
                              "after": _names(a.rpartition(".")[2] for a in r.after),
                              "action": r.action} for r in rows]})
    return out


def _users(cat: Catalogue) -> dict[str, list[str]]:
    """Predicate or binding -> the roles whose rows name it."""
    out: dict[str, list[str]] = {}
    for rows in cat.profiles.values():
        for r in rows:
            for key in (f"when:{r.when}", *(f"bind:{b}" for b in r.bind)):
                if r.role not in out.setdefault(key, []):
                    out[key].append(r.role)
    return out


def predicates(cat: Catalogue) -> list[dict[str, Any]]:
    users = _users(cat)
    return [{"name": name, "what": _short(getattr(p, "description", "")),
             "roles": _names(r.rsplit(".", 1)[-1] for r in users.get(f"when:{name}", ()))}
            for name, p in sorted(PREDICATES.items())]


def binding_rows(cat: Catalogue) -> list[dict[str, Any]]:
    users = _users(cat)
    out = []
    for fname, fn in inspect.getmembers(binding_module, inspect.isfunction):
        if fname.startswith("bind_"):
            name = fname.removeprefix("bind_")
            out.append({"name": name, "what": _short(inspect.getdoc(fn)),
                        "roles": _names(r.rsplit(".", 1)[-1]
                                        for r in users.get(f"bind:{name}", ()))})
    return out


def kinds() -> list[dict[str, Any]]:
    return [{"name": kind, "what": what,
             "mode": "always auto" if kind in FIXED_KINDS else DEFAULT_MODES[kind],
             "why": FIXED_KINDS.get(kind, "")} for kind, what in ADMITS.items()]


def _when(when: dict[str, Any]) -> str:
    return ", ".join(f"{k} {_value(v)}" for k, v in when.items())


def slots(cat: Catalogue) -> dict[str, list[dict[str, Any]]]:
    entity = []
    for owner, rows in entity_slots().items():
        groups = rows.items() if isinstance(rows, dict) else [("", rows)]
        for sub, group in groups:
            for row in group:
                entity += [{**r, "owner": f"{owner} {sub}".strip(), "when": _when(row.when)}
                           for r in _slot_rows((CatalogueSlot(row.ns, row.slot),))]
    declared = [r for kind, table in (("class", cat.classes), ("type", cat.service_types))
                for name, entry in table.items()
                for r in _slot_rows(entry.secrets, f"{kind} {name}")]
    return {"entity": entity, "declared": declared}


def _origin(origin: str | None) -> str:
    """`service type x` or `class y` as where the entry lands by default."""
    kind, _, name = (origin or "").rpartition(" ")
    if kind == "class":
        return f"hosts of class {name}"
    if kind == "service type":
        return f"providers of type {name}"
    return origin or ""


def _brings(ent: Entitlement) -> str:
    parts = []
    for effect in ent.brings:
        if effect.kind == "right":
            parts.append(f"right {effect.value} ({EFFECTS['right'].role(effect.value)})")
        else:
            parts.append(f"{effect.kind} {effect.value}")
    return "; ".join(parts)


def entitlements(cat: Catalogue) -> list[dict[str, Any]]:
    out = []
    for kind, table in (("service type", cat.service_types), ("class", cat.classes)):
        for name, entry in table.items():
            for ent in entry.entitlements.values():
                origin = f"{kind} {name}"
                out.append({"name": ent.name, "what": _short(ent.description),
                            "user": ent.user_text or "",
                            "group": ent.group or f"{GROUP_PREFIX}{ent.name}",
                            "brings": _brings(ent), "origin": origin,
                            "lands": f"where {ent.at} runs" if ent.at else _origin(origin)})
    return sorted(out, key=lambda r: r["name"])


def rights() -> list[dict[str, Any]]:
    return [{"name": name, "role": role} for name, role in sorted(RIGHTS.items())]


def _contributions(cat: Catalogue, attr: str) -> list[tuple[str, Any]]:
    return [(f"{kind} {name}", item)
            for kind, table in (("service type", cat.service_types), ("class", cat.classes))
            for name, entry in table.items() for item in getattr(entry, attr).values()]


def grants(cat: Catalogue) -> dict[str, list[dict[str, Any]]]:
    shipped: list[tuple[str, Grant]] = _contributions(cat, "grants")
    accounts: list[tuple[str, Account]] = _contributions(cat, "accounts")
    commands: list[tuple[str, CommandAccount]] = _contributions(cat, "command_accounts")
    return {
        "grants": [{"name": g.name, "what": _short(g.description),
                    "who": f"group {g.group}" if g.group else f"account {g.account}",
                    "commands": _names(g.commands), "runas": g.runas,
                    "where": _names(g.hosts) if g.hosts else _origin(origin),
                    "origin": origin} for origin, g in shipped],
        "accounts": [{"name": a.name, "what": _short(a.description), "kind": a.kind,
                      "auth": _names(a.auth), "where": _origin(origin), "origin": origin}
                     for origin, a in accounts],
        "commands": [{"name": a.name, "command": a.command,
                      "callers": f"{a.source.kind} {a.source.name}" if a.source else
                      "the site's (policy.yml command_callers)",
                      "where": _origin(origin) if a.at == "providers" else
                      "hosts that receive a pushed certificate", "grant": a.grant or "",
                      "origin": origin}
                     for origin, a in commands]}


def _render(env: Environment, template: str, **context: Any) -> str:
    return env.get_template(template).render(**context).rstrip("\n") + "\n"


def pages(env: Environment, cat: Catalogue, roles: int | None = None,
          site_page: bool = False, origin: str | None = None) -> dict[str, str]:
    """The catalogue's pages; `roles`, the count of the release's roles the index states beside
    the catalogue's own, from the query the roles index lists; `site_page`, the tree has a site
    catalogue page the index points at; `origin`, the site whose rows `cat` holds too."""
    data = {"classes": classes(cat), "types": service_types(cat), "profiles": profiles(cat),
            "predicates": predicates(cat), "bindings": binding_rows(cat), "kinds": kinds(),
            "slots": slots(cat), "entitlements": entitlements(cat), "rights": rights(),
            "grants": grants(cat), "roles": roles,
            "site_page": site_page, "origin": origin}
    out = {f"{PREFIX}/{page}.md": _render(env, f"catalogue-{page}.md.j2", **data)
           for page in ("classes", "service-types", "profiles", "predicates", "bindings",
                        "flow-kinds", "slots", "entitlements", "grants")}
    out[f"{PREFIX}/index.md"] = _render(env, "catalogue-index.md.j2", **data)
    return out

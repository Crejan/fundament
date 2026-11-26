"""The handbook of a site for the administrator who takes it over: the start page, the
secret slots, the operations and the findings by source.

Everything here comes from the loaded site, the release's playbooks and the site's own
hand-written files; the secret store is never opened and no value is read.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from fundament_model import (
    backend,
    hubs_of,
    persons,
    providers,
    role_list,
    tier_of,
    unreachable_targets,
)
from fundament_model.approvals import approval_findings
from fundament_model.derived import implicit_findings
from fundament_model.entities import TIERS, Site
from fundament_model.entitlements import entitlement_findings
from fundament_model.guests import operator_run
from fundament_model.inventory import carrier_key_findings, refused_inputs
from fundament_model.load_storage import open_nfs_shares
from fundament_model.masquerade import tunnel_nat_surplus, tunnel_nat_unconfigured
from fundament_model.people import converged, full_root
from fundament_model.policy import idle_peer_routes, unadmitted_forwards
from fundament_model.policy_lock import LOCK_FILE, lock_finding, proposed_finding
from fundament_model.profile_table import carried_targets
from fundament_model.secret_site import view
from fundament_model.secret_slots import host_slots, run_slots
from fundament_secrets.generators import generator
from fundament_secrets.slots import GATES
from fundament_secrets.store import PUBLIC_DIR

from . import reference, views

# The hand-written files every site keeps under `<site>/doc/`: what only a human knows.
LAYOUT = (("handover.md", "Contacts, contracts, physical facts, where controller state and "
           "the store key live"),
          ("by-hand.md", "What is done by hand, outside any run"),
          ("decisions.md", "The site's dated decisions"),
          ("secrets-sources.md", "Per slot where its value comes from, no values"))
SOURCES_FILE = "secrets-sources.md"
SITE_PAGES = "site/doc/"

# The product's operations guide, one page per task; linked where the tree carries the
# product's docs, else named.
TASKS = (("index.md", "The change loop and the task map"),
         ("add-host.md", "Add a host"),
         ("add-service.md", "Add a service"),
         ("open-flow.md", "Open a flow"),
         ("add-person.md", "Add a person"),
         ("rotate-secret.md", "Rotate a secret"),
         ("repin.md", "Move the release pin"),
         ("read-findings.md", "Read the findings"),
         ("failed-converge.md", "A failed converge"),
         ("replace-host.md", "Replace a host"),
         ("new-controller.md", "A new controller"),
         ("site-pages.md", "The site's hand-written pages"))
OPERATE = "operate/"
# Where `fundament doc` puts the product's docs in the tree.
PRODUCT = "product/"


class Links:
    """Links to the product's docs in the tree; a page the tree lacks is named, not linked."""

    def __init__(self, available: Iterable[str] | None):
        self.available = frozenset(available or ())

    def __call__(self, page: str, text: str | None = None) -> str:
        label = text or f"`{page}`"
        return f"[{label}]({PRODUCT}{page})" if page.partition("#")[0] in self.available \
            else label

    def task(self, page: str) -> str:
        title = dict(TASKS).get(page, page)
        return self(f"{OPERATE}{page}", title) if f"{OPERATE}{page}" in self.available \
            else f"{title} (`{OPERATE}{page}`)"

    def tasks(self) -> list[str]:
        return [self.task(page) for page, _ in TASKS]


# --- the start page ----------------------------------------------------------------------

# Past this many hosts a cell names the count; the host pages and services.md list them.
HOST_LIST = 6


def host_links(hosts: list[str]) -> str:
    if len(hosts) > HOST_LIST:
        return f"{len(hosts)} hosts"
    return ", ".join(f"[{h}](hosts/{h}.md)" for h in hosts)


def _tier(site: Site, host: str) -> str:
    h = site.hosts[host]
    if h.parked:
        return "parked"
    if h.kind == "appliance":
        return "appliance"
    if not converged(site, host):
        return "play target" if h.login is not None else "not converged"
    return tier_of(site, host) or "not converged"


TIER_ORDER = (*TIERS, "play target", "not converged", "parked")


def host_groups(site: Site) -> list[dict[str, Any]]:
    """The hosts by converge tier, in the converge's order, then by class."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for name in sorted(site.hosts):
        h = site.hosts[name]
        groups.setdefault(_tier(site, name), []).append(
            {"name": name, "kind": h.kind, "classes": ", ".join(sorted(h.classes))})
    return [{"tier": t, "hosts": sorted(groups[t], key=lambda r: (r["classes"], r["name"]))}
            for t in TIER_ORDER if t in groups]


def layout(site_dir: Path) -> list[dict[str, Any]]:
    own = site_dir / "doc"
    return [{"name": name, "what": what, "path": f"{SITE_PAGES}{name}",
             "present": (own / name).is_file()} for name, what in LAYOUT]


def start(site: Site, site_dir: Path) -> dict[str, Any]:
    info = site.info
    found = persons(site)
    root_holders = [p.login for p in found if p.root]
    return {
        "name": info.name, "realm": info.realm, "domain": info.base_domain,
        "backend": backend(site), "release": info.release, "contact": info.contact or "",
        "hosts": host_groups(site),
        "services": [{"name": s.name, "type": s.type,
                      "providers": host_links(providers(site, s.name)) or "-"}
                     for s in sorted(site.services.values(), key=lambda s: s.name)],
        "persons": len(found), "groups": len(site.identity.groups),
        "root": root_holders, "layout": layout(site_dir)}


# --- secrets -------------------------------------------------------------------------------

def sources(site_dir: Path) -> dict[str, str] | None:
    """`secrets-sources.md`: ref -> source, from the first two cells of each table row; None
    where the site has no such file. A header row (`Ref`) and the separator are skipped."""
    path = site_dir / "doc" / SOURCES_FILE
    if not path.is_file():
        return None
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.lstrip().startswith("|") or len(cells) < 2:
            continue
        ref = cells[0].strip("`").strip()
        if not ref or ref.lower() == "ref" or set(ref) <= set("-: "):
            continue
        out[ref] = cells[1]
    return out


def _committed(site_dir: Path) -> set[str] | None:
    """The public halves git tracks in the site's checkout; None outside a checkout."""
    done = subprocess.run(["git", "-C", str(site_dir), "ls-files", "-z", "--", PUBLIC_DIR],
                          capture_output=True, check=False)
    if done.returncode != 0:
        return None
    return {p for p in done.stdout.decode().split("\0") if p}


def secrets(site: Site, site_dir: Path) -> dict[str, Any]:
    """Every slot `fundament secret <site> slots` prints, by gate, with the hosts whose
    run renders it and, for a `stop` slot, the source the site's hand-written file names."""
    slots_view = view(site, site_dir)
    readers: dict[str, list[str]] = {}
    for host in sorted(site.hosts):
        if not site.hosts[host].parked:
            for ref in host_slots(site, host):
                readers.setdefault(ref, []).append(host)
    site_wide = set(run_slots(site, ()))
    pointers: dict[str, list[str]] = {}
    for pointer, owner in sorted(slots_view.shared.items()):
        pointers.setdefault(owner, []).append(pointer)
    stated = sources(site_dir)
    tracked = _committed(site_dir)
    by_gate: dict[str, list[dict[str, Any]]] = {g: [] for g in GATES}
    for derived in slots_view.slots:
        ref, slot = derived.ref, derived.slot
        public = ""
        if slot.generator and generator(slot.generator).pair:
            rel = f"{PUBLIC_DIR}/{ref}.pub"
            if not (site_dir / rel).is_file():
                state = "missing"
            elif tracked is None:
                state = "present"
            else:
                state = "committed" if rel in tracked else "not committed"
            public = f"`{rel}` {state}"
        hosts = readers.get(ref, [])
        reader = host_links(hosts) if hosts \
            else "every converge" if ref in site_wide else ""
        row = {"ref": f"`{ref}`", "kind": slot.kind, "generator": slot.generator or "",
               "required": "yes" if slot.required else "no", "public": public,
               "reader": reader, "shared": ", ".join(f"`{p}`" for p in pointers.get(ref, ()))}
        if slot.gate == "stop":
            source = (stated or {}).get(ref)
            row["source"] = f"[{source}]({SITE_PAGES}{SOURCES_FILE})" if source \
                else "no source stated"
        by_gate[slot.gate].append(row)
    refs = {d.ref for d in slots_view.slots}
    return {"gates": [(g, by_gate[g]) for g in GATES if by_gate[g]],
            "count": len(slots_view.slots),
            "sources": stated is not None,
            "stale": sorted(r for r in (stated or {}) if r not in refs)}


# --- operations ----------------------------------------------------------------------------

APPLIANCE_PLAY = "network.opnsense_converge"
SITE_ROLES_PLAY = "linux.site_roles"
GUEST_PLAY = "virt.guest_state"


def playbook_lines(names: Iterable[str], collections: Path) -> dict[str, str]:
    """`<collection>.<playbook>` -> the first sentence of its leading comment; the names
    are `fundament play --list`'s, whose one comment line often stops mid-sentence."""
    summaries = {f"{p['collection']}.{p['name']}": p["summary"]
                 for p in reference.playbooks(collections)}
    out = {}
    for name in names:
        text = summaries.get(name, "")
        end = text.find(". ")
        out[name] = text[:end + 1] if end >= 0 else text
    return out


def _collection(role: str) -> str:
    parts = role.split(".")
    return parts[1] if len(parts) == 3 and parts[0] == "fundament" else ""


def operations(site: Site, site_dir: Path, playbooks: dict[str, str]) -> dict[str, Any]:
    """Per converged host its command and the hubs it refreshes; the plays that reach what
    no converge does; the playbooks of the collections this site runs."""
    name = site_dir.name
    unreached = unreachable_targets(site)
    managed = {h for h in site.hosts if converged(site, h) and not site.hosts[h].parked}

    def hubs(host: str) -> tuple[list[str], list[str]]:
        kept, left = [], []
        for hub in hubs_of(site, host):
            text = f"{hub.host} ({', '.join(hub.reasons)})"
            (kept if hub.host in managed and hub.host not in unreached else left).append(text)
        return kept, left

    rows = []
    for host in sorted(managed, key=lambda h: (TIERS.index(_tier(site, h))
                                               if _tier(site, h) in TIERS else len(TIERS), h)):
        kept, left = hubs(host)
        rows.append({"host": f"[{host}](hosts/{host}.md)", "tier": _tier(site, host),
                     "command": f"`fundament converge {name} --limit {host}`",
                     "hubs": ", ".join(kept), "left": ", ".join(left)})
    appliances = [{"host": h, "disposable": site.hosts[h].disposable}
                  for h in sorted(site.hosts)
                  if any(r.role == views.APPLIANCE_ROLE for r in role_list(site, h))]
    carried = [{"target": t, "carrier": c} for c in sorted(managed)
               for t in carried_targets(site, c)]
    guests = [h for h in sorted(site.hosts) if not site.hosts[h].parked
              and operator_run(site, site.hosts[h])]
    used = {_collection(r.role) for h in site.hosts if not site.hosts[h].parked
            for r in role_list(site, h)}
    plays = [{"play": p, "what": what} for p, what in sorted(playbooks.items())
             if p.split(".")[0] in used]
    lock = lock_finding(site, site_dir)
    proposed = proposed_finding(site, site_dir)
    return {"site": name, "rows": rows, "appliances": appliances, "carried": carried,
            "unreached": [f.line for h, f in unreached.items() if h in managed],
            "guests": guests, "plays": plays, "release": site.info.release,
            "lock_file": LOCK_FILE, "lock": lock, "proposed": proposed,
            "elsewhere": [h for h in sorted(site.hosts) if _tier(site, h)
                          in ("not converged", "parked")]}


# --- findings ------------------------------------------------------------------------------

def _lines(found: Any) -> list[str]:
    if isinstance(found, dict):
        return [line for v in found.values() for line in _lines(v)]
    if hasattr(found, "line"):
        return [found.line]
    return [found] if isinstance(found, str) else [line for f in found for line in _lines(f)]


# (title, the product page that explains it, its lines from the site) per source of a
# finding, in the order `inventory.check_findings` composes them.
FindingSource = tuple[str, str, Callable[[Site, Path], Any]]
SOURCES: tuple[FindingSource, ...] = (
    ("Hosts no connection reaches", "model/inventory.md#unreachable-hosts",
     lambda s, _: unreachable_targets(s)),
    ("Role inputs without a value", "model/inventory.md#refused-inputs",
     lambda s, _: refused_inputs(s)),
    ("Grants of every command", "model/people.md#grants", lambda s, _: full_root(s)),
    ("Open NFS shares", "model/storage.md#transport-security",
     lambda s, _: open_nfs_shares(s)),
    ("Forwards no flow admits", "model/policy.md#nat", lambda s, _: unadmitted_forwards(s)),
    ("Peer routes no flow uses", "model/policy.md#the-appliances-own-inbound-set",
     lambda s, _: idle_peer_routes(s)),
    ("Tunnel source NAT", "model/policy.md#nat",
     lambda s, _: (*tunnel_nat_surplus(s), *tunnel_nat_unconfigured(s))),
    ("Carrier keys", "model/site-roles.md#on-a-play-target",
     lambda s, _: carrier_key_findings(s)),
    ("Policy modes", "model/policy.md#policy-modes", lambda s, _: implicit_findings(s)),
    ("Approval keys", "model/approvals.md#findings", lambda s, _: approval_findings(s)),
    ("Entitlements", "model/groups.md#entitlements", lambda s, _: entitlement_findings(s)),
    ("policy.lock and proposed rows", "model/policy.md#policylock",
     lambda s, d: [f for f in (lock_finding(s, d), proposed_finding(s, d)) if f]),
)
ROLE_SOURCE = ("The site's own roles", "model/site-roles.md#check-before-merging")
RELEASE_SOURCE = ("The release pin", "converge/index.md#the-release-pin")
OTHER = ("Other", "")


def findings(site: Site, site_dir: Path, lines: list[str]) -> list[dict[str, Any]]:
    """`fundament check`'s lines grouped by the function that found them; a line no
    source claims stays under Other."""
    by_line: dict[str, tuple[str, str]] = {}
    for title, page, source in SOURCES:
        for line in _lines(source(site, site_dir)):
            by_line.setdefault(line, (title, page))
    groups: dict[tuple[str, str], list[str]] = {}
    for line in lines:
        kind, _, text = line.partition(": ")
        key = ROLE_SOURCE if kind == "role" else RELEASE_SOURCE if kind == "release" \
            else by_line.get(text, OTHER)
        groups.setdefault(key, []).append(text)
    order = [(t, p) for t, p, _ in SOURCES] + [ROLE_SOURCE, RELEASE_SOURCE, OTHER]
    return [{"title": t, "page": p, "lines": groups[(t, p)]} for t, p in order
            if (t, p) in groups]


def product_pages() -> list[str]:
    """Every product page the handbook links, for a caller that wants them all linked."""
    pages = {f"{OPERATE}{p}" for p, _ in TASKS}
    pages |= {p.partition("#")[0] for _, p, _ in SOURCES}
    pages |= {ROLE_SOURCE[1].partition("#")[0], RELEASE_SOURCE[1].partition("#")[0]}
    return sorted(pages)

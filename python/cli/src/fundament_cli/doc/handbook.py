"""The handbook of a site for the administrator who takes it over: the start page, the
secret slots, the operations and the findings by source.

Everything here comes from the loaded site, the release's playbooks and the site's own
hand-written files; the secret store is never opened and no value is read.
"""

from __future__ import annotations

import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from fundament_model import (
    backend,
    entitlements,
    hubs_of,
    persons,
    providers,
    role_list,
    tier_of,
    unreachable_targets,
)
from fundament_model.entities import TIERS, Site
from fundament_model.guests import operator_run
from fundament_model.inventory import FINDING_SOURCES, finding_lines
from fundament_model.people import converged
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
         ("build-site.md", "Build or change a site: which existing thing to use"),
         ("site-pages.md", "The site's hand-written pages"))
OPERATE = "operate/"
# The catalogue reference, in every tree: what the build-site guide looks things up in.
CATALOGUE = "reference/catalogue/index.md"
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
        """The task pages after the entry, `index.md`."""
        return [self.task(page) + (f"; look in [the catalogue]({CATALOGUE}) first"
                                   if page == "build-site.md" else "")
                for page, _ in TASKS[1:]]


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


def _effect(effect: Any) -> str:
    if effect.kind == "limits":
        return "limits " + ", ".join(f"{k} {v}" for k, v in effect.value.stated().items())
    return f"{effect.kind} {effect.value}"


def _entitlement(ent: Any) -> str:
    """`name` (group): what it brings, in a few words."""
    text = f"{ent.name} ({ent.group})" if ent.group else ent.name
    return f"{text}: {'; '.join(map(_effect, ent.brings))}" if ent.brings else text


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
        "entitlements": [_entitlement(e) for e in entitlements(site).values()],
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

FINDINGS_PAGE = "model/findings.md"
PRINTS = f"{FINDINGS_PAGE}#what-fundament-check-prints"
# Per source of `inventory.FINDING_SOURCES`, by function name: the kinds of line it yields,
# each (title, anchor on the findings page, a phrase its lines carry). A source of two kinds
# lists the one told by a phrase first; the last kind takes the rest. A contract test holds
# the sources, and the anchors, in step with the model and the page.
Kind = tuple[str, str, str | None]
SOURCES: dict[str, tuple[Kind, ...]] = {
    "unreachable_targets": (("Hosts no connection reaches", "unreachable-host", None),),
    "refused_inputs": (("Role inputs without a value", "refused-input", None),),
    "full_root": (("Grants of every command", "full-root-grant", None),),
    "open_nfs_shares": (("Unauthenticated NFS shares", "open-nfs-share", None),),
    "unadmitted_forwards": (("Forwards no flow admits", "unadmitted-forward", None),),
    "idle_peer_routes": (("Peer routes no flow uses", "idle-peer-route", None),),
    "tunnel_nat_surplus": (("Tunnel source NAT admits more", "tunnel-nat-surplus", None),),
    "carrier_key_findings": (("Carriers without their key's public half",
                              "carrier-key-missing", None),),
    "implicit_findings": (("Policy modes", "policy-mode", None),),
    "approval_findings": (("Agents' hosts without their host key's half",
                           "approval-host-key-missing", None),),
    "tunnel_nat_unconfigured": (("Tunnel source NAT nothing configures",
                                 "tunnel-nat-unconfigured", None),),
    "entitlement_findings": (
        ("Limits on an unprivileged container", "limits-unprivileged-container",
         "brings limits to an"),
        ("Rights or limits that admit nobody", "entitlement-admits-nobody", None)),
    "firewall_findings": (
        ("No role writes the firewall", "no-firewall-role", "no role writes its firewall"),
        ("Firewall set off", "firewall-off", None)),
    "class_port_surplus": (("Class port surplus", "class-port-surplus", None),),
}


def _kind(source: str, line: str) -> Kind:
    kinds = SOURCES[source]
    return next((k for k in kinds if k[2] and k[2] in line), kinds[-1])


# The lines `fundament check` prints beside the load's findings: (title, concept page).
LOCK_SOURCE = ("policy.lock and proposed rows", "model/policy.md#policylock")
ROLE_SOURCE = ("The site's own roles", "model/site-roles.md#check-before-merging")
RELEASE_SOURCE = ("The release pin", "converge/index.md#the-release-pin")
OTHER = ("Other", "")


def findings(site: Site, site_dir: Path, lines: list[str]) -> list[dict[str, Any]]:
    """`fundament check`'s lines grouped by the kind of line their source yields, each with
    its anchor on the findings page; a line no source claims stays under Other."""
    by_line: dict[str, str] = {}
    for source in FINDING_SOURCES:
        for line in finding_lines(source(site)):
            by_line.setdefault(line, _kind(source.__name__, line)[1])
    for line in (lock_finding(site, site_dir), proposed_finding(site, site_dir)):
        if line:
            by_line.setdefault(line, "lock")
    groups: dict[str, list[str]] = {}
    for line in lines:
        kind, _, text = line.partition(": ")
        key = kind if kind in ("role", "release") else by_line.get(text, "other")
        groups.setdefault(key, []).append(text)
    order = [(anchor, title, f"{FINDINGS_PAGE}#finding-{anchor}", "")
             for kinds in SOURCES.values() for title, anchor, _ in kinds]
    order += [(key, title, PRINTS if key != "other" else "", more)
              for key, (title, more) in (("lock", LOCK_SOURCE), ("role", ROLE_SOURCE),
                                         ("release", RELEASE_SOURCE), ("other", OTHER))]
    return [{"title": title, "page": page, "more": more, "lines": groups[key]}
            for key, title, page, more in order if key in groups]


def product_pages() -> list[str]:
    """Every product page the handbook links, for a caller that wants them all linked."""
    pages = {f"{OPERATE}{p}" for p, _ in TASKS} | {FINDINGS_PAGE}
    pages |= {s[1].partition("#")[0] for s in (LOCK_SOURCE, ROLE_SOURCE, RELEASE_SOURCE)}
    return sorted(pages)

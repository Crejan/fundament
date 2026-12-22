"""The handbook of a site for the administrator who takes it over: the start page, the
secret slots, the operations and the findings by source.

Everything here comes from the loaded site, the release's playbooks and the site's own
hand-written files; the secret store is never opened and no value is read.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from typing import Any

from fundament_model import (
    backend,
    controller_refs,
    entitlements,
    hubs_of,
    persons,
    providers,
    role_list,
    tier_of,
    unreachable_targets,
)
from fundament_model.ca import signer
from fundament_model.entities import TIERS, Site
from fundament_model.guests import operator_run
from fundament_model.hosted import hosted_ldap
from fundament_model.inventory import FINDING_SOURCES, finding_lines
from fundament_model.notes import LINK
from fundament_model.people import converged
from fundament_model.policy_lock import LOCK_FILE, lock_finding, proposed_finding
from fundament_model.profile_table import PREDICATES, carried_targets, input_roles
from fundament_model.secret_site import view
from fundament_model.secret_slots import host_slots, installed_hosts, run_slots
from fundament_model.vpn import certificate_segments
from fundament_model.vulns import FILE as VULNS_FILE
from fundament_model.vulns import active as active_acknowledgements
from fundament_secrets.generators import generator
from fundament_secrets.slots import GATES
from fundament_secrets.store import PUBLIC_DIR

from .. import acknowledged
from ..layout import DIR, SOURCES_FILE, layout, sources
from ..layout import PAGE as LAYOUT_PAGE
from . import reference, views
from .links import SITE_TREE, Linker, site_markdown

SITE_PAGES = f"{SITE_TREE}doc/"

# The product's operations guide: its entry, then each page of the task map
# (`operate/index.md`, Tasks) in its order, named as the row that links the page whole. A test
# holds the two in step. Linked where the tree carries the product's docs, else named.
TASKS = (("index.md", "The change loop and the task map"),
         ("add-host.md", "Add a host of an existing class"),
         ("add-service.md", "Add a service to a host"),
         ("open-flow.md", "Open a flow"),
         ("switch-node-firewall.md", "Switch on a node's firewall"),
         ("take-node-to-venue.md", "Take a node to a venue"),
         ("add-person.md", "Add a person"),
         ("offboard-person.md", "Offboard a person"),
         ("host-without-directory-client.md",
          "Run a host without the directory client; give or take root there"),
         ("revoke-host-certificate.md", "Revoke a host's certificate"),
         ("rotate-secret.md", "Rotate a secret"),
         ("rotate-shared-ldap-client.md", "Rotate a shared directory client"),
         ("change-base-domain.md",
          "Change a site's base domain (operator; moves the store on each controller)"),
         ("repin.md", "Move the release pin"),
         ("read-findings.md", "Read a finding"),
         ("site-overview.md", "See which hosts are in sync"),
         ("accept-vulnerability.md", "Accept a known vulnerability"),
         ("failed-converge.md", "A converge failed"),
         ("replace-host.md", "Replace or reinstall a host"),
         ("new-controller.md", "Set up a controller"),
         ("install-release.md", "Install the pinned release"),
         ("first-install.md", "First install of a site"),
         ("appliance-takeover.md", "Take over a hand-made appliance"),
         ("appliance-firmware.md", "Keep the appliance's firmware current"),
         ("review-mesh.md", "Review the mesh account"),
         ("converge-mesh.md", "Converge the mesh account"),
         ("restore.md", "Restore from a backup"),
         ("build-site.md", "Build or change a site's structure"),
         ("describe-part.md", "Describe a part of a site that travels"),
         ("build-part.md", "Build a part of a site at home"),
         ("pack-part.md", "Pack a part of a site before departure"),
         ("site-pages.md", "Write the site's own pages"),
         ("publish-user-guide.md", "Publish the user guide of a site"))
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


def host_links(hosts: list[str], link: Linker) -> str:
    if len(hosts) > HOST_LIST:
        return f"{len(hosts)} hosts"
    return link.many("host", hosts)


def _tier(site: Site, host: str) -> str:
    h = site.hosts[host]
    if h.parked:
        return "parked"
    if h.planned:
        return "planned"
    if h.kind == "appliance":
        return "appliance"
    if not converged(site, host):
        return "play target" if h.login is not None else "not converged"
    return tier_of(site, host) or "not converged"


TIER_ORDER = (*TIERS, "play target", "not converged", "parked", "planned")
# One line per heading of the start page's host groups (roles.md, Tiers).
TIER_WORDS = {
    "appliance": "hosts of kind appliance, the network's firewall and router.",
    "hypervisor": "hosts that carry guests (containers and virtual machines); the derived "
                  "reboot order leaves them out.",
    "identity": "hosts that provide the directory or sign-in services.",
    "storage": "hosts that provide file shares and other storage services.",
    "shared": "hosts that provide a service to others and belong to no other tier.",
    "client": "hosts that provide only their own agents (ssh, metrics, log source).",
    "hub": "hosts whose data includes other hosts (metrics, logs, alerts, dashboards); a "
           "run on a host refreshes them.",
    "play target": "hosts no converge runs; a play reaches them with their own login.",
    "not converged": "hosts no run reaches: devices, or hosts without the class `managed`.",
    "parked": "hosts kept in the model that no converge reaches.",
    "planned": "hosts in the model and its derived sets that are not installed yet; no run "
               "reaches them."}


def host_groups(site: Site) -> list[dict[str, Any]]:
    """The hosts by converge tier, in the converge's order, then by class."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for name in sorted(site.hosts):
        h = site.hosts[name]
        groups.setdefault(_tier(site, name), []).append(
            {"name": name, "kind": h.kind, "classes": ", ".join(sorted(h.classes))})
    return [{"tier": t, "what": TIER_WORDS[t],
             "hosts": sorted(groups[t], key=lambda r: (r["classes"], r["name"]))}
            for t in TIER_ORDER if t in groups]


def _entitlement(ent: Any) -> str:
    """`name` (group): what it brings, in a few words."""
    text = f"{ent.name} ({ent.group})" if ent.group else ent.name
    return f"{text}: {'; '.join(map(views.effect_text, ent.brings))}" if ent.brings else text


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


_NOT_PROSE = ("#", "-", "*", "|", "```", ">", "<")
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def description(site_dir: Path) -> str:
    """The first prose paragraph of the site's README, links reduced to their words: what the
    site is, for the start page; empty where the site has no README or no prose in it."""
    path = site_dir / "README.md"
    if not path.is_file():
        return ""
    for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
        text = block.strip()
        if text and not text.startswith(_NOT_PROSE) and not text[0].isdigit():
            return _MARKDOWN_LINK.sub(r"\1", " ".join(text.split()))
    return ""


def _setting(value: Any) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict):
        return ", ".join(map(str, value))
    if isinstance(value, list | tuple):
        return ", ".join(map(str, value))
    return str(value)


def external_providers(site: Site) -> list[dict[str, str]]:
    """The providers `site.yml` names, each with its settings as `key value` pairs; the host
    keys a provider pins are a count, not text."""
    rows = []
    for name, entry in sorted(site.info.providers.items()):
        settings = [f"{k} {len(v)} pinned" if k == "known_hosts" else f"{k} {_setting(v)}"
                    for k, v in entry.items() if k != "type" and v not in (None, "", [], {})]
        rows.append({"name": name, "type": entry.get("type", ""),
                     "settings": "; ".join(settings)})
    return rows


def storage_count(site: Site) -> str:
    """What storage.md holds, in words; empty where the page has nothing."""
    st = site.storage
    parts = [plural(n, noun) for n, noun in ((len(st.pools), "pool"), (len(st.datasets), "dataset"),
                                             (len(st.shares), "share"),
                                             (len(site.backups.entries), "backup"))
             if n]
    return ", ".join(parts)


def start(site: Site, site_dir: Path, link: Linker) -> dict[str, Any]:
    info = site.info
    found = persons(site)
    root_holders = [p.login for p in found if p.root]
    return {
        "name": info.name, "dir": site_dir.name, "description": description(site_dir),
        "realm": info.realm, "domain": info.base_domain,
        "backend": backend(site), "release": info.release, "contact": info.contact or "",
        "hosts": host_groups(site),
        "services": [{"name": link("service", s.name), "type": s.type,
                      "providers": host_links(providers(site, s.name), link) or "-"}
                     for s in sorted(site.services.values(), key=lambda s: s.name)],
        "persons": len(found), "groups": len(site.identity.groups),
        "entitlements": [_entitlement(e) for e in entitlements(site).values()],
        "root": root_holders, "hand_keyed": views.hand_keyed(site), "layout": layout(site_dir)}


# --- secrets -------------------------------------------------------------------------------

# What the gate of a slot does when a run finds no value for it (phase 0).
GATE_WORDS = {"stop": "the run stops: the value comes from outside, by hand.",
              "generate": "the store makes the value.",
              "mint": "the play that creates the secret on its target writes it."}


def _committed(site_dir: Path) -> set[str] | None:
    """The public halves git tracks in the site's checkout; None outside a checkout."""
    done = subprocess.run(["git", "-C", str(site_dir), "ls-files", "-z", "--", PUBLIC_DIR],
                          capture_output=True, check=False)
    if done.returncode != 0:
        return None
    return {p for p in done.stdout.decode().split("\0") if p}


def secrets(site: Site, site_dir: Path, link: Linker) -> dict[str, Any]:
    """Every slot `fundament secret slots` prints, by gate, with the hosts whose
    run renders it and the controller plays that read it, and the source the site's
    hand-written file names: for a `stop` slot, or for any other the site imported instead."""
    slots_view = view(site, site_dir)
    readers: dict[str, list[str]] = {}
    for host in sorted(site.hosts):
        if not site.hosts[host].parked:
            for ref in host_slots(site, host):
                readers.setdefault(ref, []).append(host)
    plays: dict[str, list[str]] = {}
    for play, refs in sorted(controller_refs(site).items()):
        for ref in refs:
            plays.setdefault(ref, []).append(f"`{play}`")
    site_wide = set(run_slots(site, installed_hosts(site)))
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
        named = ([host_links(hosts, link)] if hosts else []) + plays.get(ref, [])
        reader = ", ".join(named) or ("every converge" if ref in site_wide else "")
        row = {"ref": f"`{ref}`", "kind": slot.kind, "generator": slot.generator or "",
               "required": "yes" if slot.required else "no", "public": public,
               "reader": reader, "shared": ", ".join(f"`{p}`" for p in pointers.get(ref, ()))}
        source = (stated or {}).get(ref)
        if source:
            # The row's links are written from `doc/`; a link cannot sit inside link text.
            text = link.note(source, DIR)
            row["source"] = (text if LINK.search(source)
                             else f"[{text}]({SITE_PAGES}{SOURCES_FILE})")
            if slot.gate != "stop":
                row["source"] += "; generated by the product, source stated by the site"
        elif slot.gate == "stop":
            row["source"] = "no source stated"
        by_gate[slot.gate].append(row)
    refs = {d.ref for d in slots_view.slots}
    return {"gates": [(g, GATE_WORDS[g], by_gate[g]) for g in GATES if by_gate[g]],
            "count": len(slots_view.slots),
            "sources": stated is not None,
            "stale": sorted(r for r in (stated or {}) if r not in refs)}


# --- operations ----------------------------------------------------------------------------

APPLIANCE_PLAY = "network.opnsense_converge"
SITE_ROLES_PLAY = "linux.site_roles"
GUEST_PLAY = "virt.guest_state"
# Started by `fundament part pack --site SITE/<part>` alone; the task list names its page.
PACK_PLAY = "storage.pack_part"


def playbook_lines(names: Iterable[str], collections: Path) -> dict[str, dict[str, Any]]:
    """`<collection>.<playbook>` -> the first sentence of its leading comment (`what`), the
    product roles it runs, the variable a target is passed in, the service types it targets;
    the names are `fundament play --list`'s, whose one comment line often stops mid-sentence."""
    found = {f"{p['collection']}.{p['name']}": p for p in reference.playbooks(collections)}
    out = {}
    for name in names:
        p = found.get(name, {})
        text = p.get("summary", "")
        end = text.find(". ")
        out[name] = {"what": text[:end + 1] if end >= 0 else text,
                     "roles": p.get("roles", []), "modules": p.get("modules", []),
                     "var": p.get("var"), "types": p.get("types", [])}
    return out


def _collection(role: str) -> str:
    parts = role.split(".")
    return parts[1] if len(parts) == 3 and parts[0] == "fundament" else ""


# What a playbook does, by the words of its name; the rest is lifecycle.
PLAY_KINDS = (("build or install", {"build", "install", "enroll", "setup", "provision"}),
              ("converge", {"converge"}))
LIFECYCLE = "lifecycle"


def play_kind(play: str) -> str:
    if play == SITE_ROLES_PLAY:
        return "converge"
    words = set(play.partition(".")[2].split("_"))
    return next((kind for kind, marks in PLAY_KINDS if words & marks), LIFECYCLE)


def _profile_roles(site: Site) -> set[str]:
    return {row.role for rows in site.catalogue.profiles.values() for row in rows}


def runs_on(site: Site, play: dict[str, Any], host: str) -> bool:
    """The host carries every profile role the playbook names (an action row's too)."""
    named = set(play["roles"]) & _profile_roles(site)
    return bool(named) and named <= {r.role for r in input_roles(site, host)}


# Controller modules that act on a part of the model only some sites have, by the profile
# predicate that holds on a host of such a site: a hosted directory, a mesh with a driver.
MODULE_NEEDS = {"fundament.identity.workspace_person": "ldap_client",
                "fundament.network.netbird_info": "mesh_peer"}
# Controller modules that act on what every site has: the site CA.
EVERY_SITE = frozenset({"fundament.core.site_ca_sign"})
def _memberships_asked(site: Site) -> bool:
    """A holder the play can ask: the site's directory, or a hosted one whose provider states
    the admin it is read as. persons.yml is no holder."""
    hosted = hosted_ldap(site)
    return backend(site) == "directory" or bool(hosted and hosted.admin_email)


# Plays with a branch for every kind of directory, so no module of theirs tells where they
# apply. The controller signs a person's VPN certificate where certificates are taken and no
# online signer issues them.
SITE_NEEDS: dict[str, Callable[[Site], bool]] = {
    "network.vpn_client_cert": lambda site: bool(certificate_segments(site))
    and signer(site) is None,
    "network.vpn_groups": _memberships_asked,
}


def site_plays(site: Site, playbooks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The playbooks that apply to the site: one with a rule of its own (`SITE_NEEDS`) by that
    rule; else one whose module acts on a part of the model the
    site has (`MODULE_NEEDS`) or every site has (`EVERY_SITE`), one that targets the providers
    of a service type the site has, one whose profile roles some host carries all of, the
    guest play where a guest's run is the operator's, and one that names no profile role and
    targets no type, of a collection the site runs. Never the pack of a part: its command
    starts it."""
    live = [h for h in sorted(site.hosts) if site.hosts[h].reached]
    types = {s.type for s in site.services.values() if providers(site, s.name)}
    used = {_collection(r.role) for h in live for r in input_roles(site, h)}
    profile_roles = _profile_roles(site)
    has = {need for need in MODULE_NEEDS.values()
           if any(PREDICATES[need](site, h) for h in live)}

    def applies(play: str, p: dict[str, Any]) -> bool:
        if play == PACK_PLAY:
            return False
        if play in SITE_NEEDS:
            return SITE_NEEDS[play](site)
        # A play with a branch for each kind of site (identity.onboard): where its module's
        # part is missing, the profile roles it names decide.
        if needs := {MODULE_NEEDS[m] for m in p["modules"] if m in MODULE_NEEDS}:
            return needs <= has or (bool(set(p["roles"]) & profile_roles)
                                    and any(runs_on(site, p, h) for h in live))
        if EVERY_SITE & set(p["modules"]):
            return True
        if p["types"]:
            return bool(set(p["types"]) & types)
        if set(p["roles"]) & profile_roles:
            return any(runs_on(site, p, h) for h in live)
        if play == GUEST_PLAY:
            return any(operator_run(site, site.hosts[h]) for h in live)
        return play.split(".")[0] in used
    return {play: p for play, p in sorted(playbooks.items()) if applies(play, p)}


def operations(site: Site, site_dir: Path, playbooks: dict[str, dict[str, Any]],
               link: Linker) -> dict[str, Any]:
    """Per converged host its command and the hubs it refreshes; the plays that reach what
    no converge does, an appliance's every play beside it; the playbooks that apply to the
    site by what they do."""
    name = site_dir.name
    unreached = unreachable_targets(site)
    managed = {h for h in site.hosts if converged(site, h) and site.hosts[h].reached}

    def hubs(host: str) -> tuple[list[str], list[str]]:
        kept, left = [], []
        for hub in hubs_of(site, host):
            text = f"{link('host', hub.host)} ({', '.join(hub.reasons)})"
            (kept if hub.host in managed and hub.host not in unreached else left).append(text)
        return kept, left

    rows = []
    for host in sorted(managed, key=lambda h: (TIERS.index(_tier(site, h))
                                               if _tier(site, h) in TIERS else len(TIERS), h)):
        kept, left = hubs(host)
        rows.append({"host": link("host", host), "tier": _tier(site, host),
                     "command": f"`fundament converge --site {name} --limit {host}`",
                     "hubs": ", ".join(kept), "left": ", ".join(left)})
    applying = site_plays(site, playbooks)

    def own_plays(host: str) -> list[dict[str, str]]:
        """The plays besides the converge play whose roles the host carries."""
        return [{"play": p, "what": v["what"], "kind": play_kind(p),
                 "command": f"`fundament play --site {name} {p}"
                 + (f" -e {v['var']}={host}`" if v["var"] else "`")}
                for p, v in applying.items() if p != APPLIANCE_PLAY and runs_on(site, v, host)]

    appliances = [{"host": h, "disposable": site.hosts[h].disposable, "plays": own_plays(h)}
                  for h in sorted(site.hosts)
                  if any(r.role == views.APPLIANCE_ROLE for r in role_list(site, h))]
    carried = [{"target": t, "carrier": c} for c in sorted(managed)
               for t in carried_targets(site, c)]
    guests = [h for h in sorted(site.hosts) if site.hosts[h].reached
              and operator_run(site, site.hosts[h])]
    kinds = [kind for kind, _ in PLAY_KINDS] + [LIFECYCLE]
    plays = [(kind, of_kind) for kind in kinds if (of_kind := [
        {"play": p, "what": v["what"]} for p, v in applying.items() if play_kind(p) == kind])]
    lock = lock_finding(site, site_dir)
    proposed = proposed_finding(site, site_dir)
    return {"site": name, "rows": rows, "appliances": appliances, "carried": carried,
            "unreached": [f.line for h, f in unreached.items() if h in managed],
            "guests": guests, "plays": plays, "release": site.info.release,
            "lock_file": LOCK_FILE, "lock": lock, "proposed": proposed,
            "elsewhere": [link("host", h) for h in sorted(site.hosts) if _tier(site, h)
                          in ("not converged", "parked", "planned")]}


# --- findings ------------------------------------------------------------------------------

FINDINGS_PAGE = "model/findings.md"
# The tree's findings page, whose acknowledged lines show their reasons.
FINDINGS = "findings.md"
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
    "host_key_findings": (("Managed hosts without their host key's half",
                           "host-key-half-missing", None),),
    "tunnel_nat_unconfigured": (("Tunnel source NAT nothing configures",
                                 "tunnel-nat-unconfigured", None),),
    "entitlement_findings": (
        ("Limits on an unprivileged container", "limits-unprivileged-container",
         "brings limits to an"),
        ("Rights or limits that admit nobody", "entitlement-admits-nobody", None)),
    "unheld_entitlements": (("Entitlements no role holds and nobody is known to",
                             "entitlement-nobody-holds", None),),
    "firewall_findings": (
        ("No role writes the firewall", "no-firewall-role", "no role writes its firewall"),
        ("A switched node without its hand check date", "node-hand-check-missing",
         "holds no date"),
        ("Firewall set off", "firewall-off", None)),
    "class_port_surplus": (("Class port surplus", "class-port-surplus", None),),
    "passwordless_grants": (("Grants that ask a key-only person for a password",
                             "grant-asks-key-only-person", None),),
    "approvals_serve_nobody": (("An approval broker that serves nobody",
                                "approvals-serve-nobody", None),),
    "part_findings": (
        ("A service of the site a part lacks", "part-lacks-service", "has no twin and no"),
        ("A travelling machine its site keeps from the part's ssh",
         "travelling-ssh-unadmitted", "travelling machine "),
        ("What a twin leaves in its site", "twin-left-behind", None)),
    "created_targets": (("Datasets a part creates though its pack is to",
                         "part-creates-pack-target", None),),
    "unpulled_findings": (("Hosts the vulnerability scanner does not pull",
                           "inventory-unpulled", None),),
    "unread_slots": (("Secret slots nothing reads", "slot-unread", None),),
    "unkeyed_appliances": (("Delivered appliances without business firmware",
                            "appliance-no-subscription", None),),
    "planned_findings": (
        ("Backup entries whose source is not installed", "planned-backup-waits",
         "backup entries "),
        ("A service only planned hosts provide", "planned-service-waits", None)),
    "mac_backup_findings": (("A Mac's backup waiting for its key", "mac-backup-key", None),),
    "offsite_findings": (("Off-site repositories without their host or host key",
                          "offsite-repository", None),),
    "mac_backup_release_findings": (("A Mac's backup and the pinned pledge",
                                     "mac-backup-release", None),),
    "key_exchange_release_findings": (("The hybrid key exchange and the pinned pledge",
                                       "key-exchange-release", None),),
    "tls_crl_release_findings": (("The revoked host certificates and the pinned pledge",
                                  "tls-crl-release", None),),
    "redundant_findings": (("A stated value the base domain derives", "redundant-value", None),),
    "unprivileged_client_findings": (("An unprivileged container that runs the hosted directory's "
                                      "client", "unprivileged-directory-client", None),),
    "rented_vm_attachment_findings": (("A rented VM that holds an attachment on a public segment",
                                      "rented-vm-attachment", None),),
    "unchecked_fetches": (("An artifact fetched with no checksum", "unchecked-fetch", None),),
    "foreign_relay_findings": (("A mail relay without a login outside the site's networks",
                                "relay-without-login", None),),
}


def _kind(source: str, line: str) -> Kind:
    kinds = SOURCES[source]
    return next((k for k in kinds if k[2] and k[2] in line), kinds[-1])


# The lines `fundament check` prints beside the load's findings: (title, concept page).
LOCK_SOURCE = ("policy.lock and proposed rows", "model/policy.md#policylock")
ROLE_SOURCE = ("The site's own roles", "model/site-roles.md#check-before-merging")
RELEASE_SOURCE = ("The release pin", "converge/index.md#the-release-pin")
LAYOUT_SOURCE = ("The site's hand-written pages", LAYOUT_PAGE)
STALE_SOURCE = (f"{acknowledged.FILE} entries no line matches",
                f"{FINDINGS_PAGE}#acknowledged-findings")
VULNS_PAGE = f"{OPERATE}accept-vulnerability.md"
EXPIRED_SOURCE = (f"{VULNS_FILE} entries past their until", f"{VULNS_PAGE}#when-it-expires")
OTHER = ("Other", "")


def reason_markdown(reason: str) -> str:
    """An acknowledged entry's reason as the findings page renders it, its links to the site's
    pages pointed at their copies (`links.site_markdown`)."""
    return site_markdown(reason, FINDINGS)


def findings(site: Site, site_dir: Path, found: acknowledged.Review) -> list[dict[str, Any]]:
    """`fundament check`'s lines grouped by the kind of line their source yields, each with
    its anchor on the findings page, the new lines before the acknowledged ones with their
    reasons; a line no source claims stays under Other."""
    by_line: dict[str, str] = {}
    for source in FINDING_SOURCES:
        for line in finding_lines(source(site)):
            by_line.setdefault(line, _kind(source.__name__, line)[1])
    for line in (lock_finding(site, site_dir), proposed_finding(site, site_dir)):
        if line:
            by_line.setdefault(line, "lock")
    groups: dict[str, dict[str, list[Any]]] = {}

    def group(line: str) -> dict[str, list[Any]]:
        kind, _, text = line.partition(": ")
        key = kind if kind in ("role", "release", "layout") else \
            "stale" if line.startswith(acknowledged.STALE) else \
            "expired" if text.startswith(f"{VULNS_FILE}: ") else by_line.get(text, "other")
        return groups.setdefault(key, {"lines": [], "acknowledged": []})

    for line in found.new:
        group(line)["lines"].append(line.removeprefix(acknowledged.STALE)
                                    if line.startswith(acknowledged.STALE)
                                    else acknowledged.text(line))
    for line, reason in found.acknowledged:
        group(line)["acknowledged"].append({"text": acknowledged.text(line),
                                            "reason": reason_markdown(reason)})
    order = [(anchor, title, f"{FINDINGS_PAGE}#finding-{anchor}", "")
             for kinds in SOURCES.values() for title, anchor, _ in kinds]
    order += [(key, title, PRINTS if key != "other" else "", more)
              for key, (title, more) in (("lock", LOCK_SOURCE), ("role", ROLE_SOURCE),
                                         ("release", RELEASE_SOURCE),
                                         ("layout", LAYOUT_SOURCE), ("other", OTHER))]
    order.append(("stale", STALE_SOURCE[0], STALE_SOURCE[1], ""))
    order.append(("expired", EXPIRED_SOURCE[0], EXPIRED_SOURCE[1], ""))
    return [{"title": title, "page": page, "more": more, **groups[key]}
            for key, title, page, more in order if key in groups]


def vulnerabilities(site: Site, today: date) -> list[dict[str, Any]]:
    """The vulnerabilities.yml entries that hold today, as the findings page lists them: the
    scanner counts their findings acknowledged until the day after `until`."""
    return [{"id": a.id, "targets": ", ".join(a.targets) or "every target",
             "package": a.package or "", "since": a.since.isoformat(),
             "until": a.until.isoformat(), "reason": reason_markdown(" ".join(a.reason.split()))}
            for a in active_acknowledgements(site, today)]


def product_pages() -> list[str]:
    """Every product page the handbook links, for a caller that wants them all linked."""
    pages = {f"{OPERATE}{p}" for p, _ in TASKS} | {FINDINGS_PAGE, "model/terms.md"}
    pages |= {s[1].partition("#")[0]
              for s in (LOCK_SOURCE, ROLE_SOURCE, RELEASE_SOURCE, LAYOUT_SOURCE)}
    return sorted(pages)

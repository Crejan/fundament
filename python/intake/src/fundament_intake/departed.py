"""What a host that left the model still has on other hosts and what removes each item, as a
read-only plan: `fundament names departed NAME [--from REV]`.

The product knows a departed host only through the model of an earlier revision of the site
(its git history) and the store's refs. The plan loads that revision and the site as it is now,
and lists what the former model derived for other holders and the current one no longer does:
the roles only add, so each such item stays where it is. It reads the model, not the holders:
an item is what the model put there, never a check that it is still there. Nothing is changed,
nothing is contacted.

The two models should differ by the host's removal alone, so name the revision just before it
(the default `HEAD` is right while the removal is uncommitted); any other change between them
shows as a leftover too.
"""

from __future__ import annotations

import io
import subprocess
import tarfile
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from fundament_cli.converge.release import collection_root
from fundament_model import ModelError, load_site
from fundament_model.edge import public_records
from fundament_model.entities import Site
from fundament_model.inventory import inventory
from fundament_model.query import providers
from fundament_model.resolve import host_addresses, site_addresses
from fundament_model.secret_slots import derive

from .errors import MODEL, USAGE, IntakeError

# The items of the reading in doc/operate/replace-host.md, in its order.
APPLIANCE, UFW, DIRECTORY, KNOWN_HOSTS, PUBLIC_DNS, GUEST, CLOUD, MESH, STORE = range(1, 10)
TITLES = {APPLIANCE: "appliance", UFW: "ufw rule", DIRECTORY: "directory",
          KNOWN_HOSTS: "known_hosts line", PUBLIC_DNS: "public DNS record",
          GUEST: "guest on its node", CLOUD: "cloud instance", MESH: "mesh peer",
          STORE: "store ref"}
COMMAND, HAND = "command", "hand"
OPNSENSE_ROLE = "ansible_collections/fundament/network/roles/opnsense_converge/vars/main.yml"
CLUSTER_KNOWN_HOSTS = "/root/.ssh/known_hosts"
SCAN_KNOWN_HOSTS = "/root/.ssh/known_hosts_inventory_pull"


@dataclass(frozen=True)
class Leftover:
    item: int  # 1 to 9, as TITLES
    what: str
    where: str  # the host or provider that holds it
    removes: str  # COMMAND: a product command; HAND: a step by hand, with its command
    how: str
    inherited: str = ""  # items 2 to 4: does a new host that takes the address inherit it


@dataclass(frozen=True)
class Departed:
    host: str
    former: str  # the revision the former model is read from
    went_to: str | None  # names.yml's retired entry, where there is one
    leftovers: tuple[Leftover, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def former_site(site_dir: Path, rev: str) -> Site:
    """The site at `rev` of its repository, extracted to a scratch directory at its path in
    the repository and loaded there; a `.git` marks the top as the converge's snapshot does."""
    def git(*args: str) -> bytes:
        done = subprocess.run(["git", "-C", str(site_dir), *args], capture_output=True,
                              check=False)
        if done.returncode:
            raise IntakeError(USAGE, f"git {' '.join(args)}: "
                              f"{done.stderr.decode(errors='replace').strip()}")
        return done.stdout

    top = Path(git("rev-parse", "--show-toplevel").decode().strip())
    archive = git("archive", "--format=tar", rev)
    with tempfile.TemporaryDirectory(prefix="fundament-departed-") as tmp:
        root = Path(tmp) / top.name
        root.mkdir()
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(root, filter="data")
        (root / ".git").mkdir()
        try:
            return load_site(root / site_dir.resolve().relative_to(top.resolve()))
        except ModelError as exc:
            raise IntakeError(MODEL, f"the site at {rev} does not load",
                              tuple(exc.problems)) from None


def _vars(site: Site) -> dict[str, dict[str, Any]]:
    return inventory(site).hosts


def _held(former: dict[str, dict[str, Any]], current: dict[str, dict[str, Any]], var: str
          ) -> Iterable[tuple[str, Any, Any]]:
    """Each holder of `var` that is in both models: (host, its former value, its current)."""
    for host, values in former.items():
        if var in values and host in current:
            yield host, values[var], current[host].get(var)


def _appliance(former: dict, current: dict) -> list[Leftover]:
    """The items an appliance's derived set held and holds no more, by uuid: the converge
    upserts and never deletes."""
    path = collection_root() / OPNSENSE_ROLE
    endpoints = {e["name"]: e for e in
                 yaml.safe_load(path.read_text(encoding="utf-8"))["opnsense_converge_endpoints"]}
    out = []
    for host, was, now in _held(former, current, "opnsense_converge_items"):
        url = former[host]["opnsense_converge_url"]
        for area, items in sorted(was.items()):
            kept = {i["uuid"] for i in (now or {}).get(area, ())}
            for item in items:
                if item["uuid"] in kept:
                    continue
                end = endpoints.get(area, {})
                if "del_path" in end:
                    how = (f"POST {url}{end['del_path']}/{item['uuid']} with the host's API key, "
                           f"then POST {url}{end['apply_path']}; the role's delete paths are "
                           "not tried on a live appliance yet")
                else:
                    how = (f"delete the item {item['uuid']} in the appliance's web interface; "
                           f"the role has no delete path for {area}")
                fields = item["fields"]
                label = (f"alias {fields['name']} ({fields['type']}: "
                         f"{', '.join(fields['content'])})" if area == "alias"
                         else f"{area}: {item['description']}")
                out.append(Leftover(APPLIANCE, label, host, HAND, how))
    return out


def _ufw_words(row: dict[str, Any], source: str) -> list[str]:
    """The words the role adds a rule with, after `ufw`: `delete` takes the same."""
    proto = row.get("proto", "tcp")
    return ([row.get("rule", "allow")]
            + (["in", "on", row["interface"]] if "interface" in row else [])
            + ([] if proto == "any" else ["proto", proto])
            + ["from", source, "to", "any"]
            + (["port", str(row["port"])] if "port" in row else []))


def _ufw(former: dict, current: dict, addresses: set[str]) -> list[Leftover]:
    out = []
    for host, was, now in _held(former, current, "ufw_base_rules"):
        kept = {tuple(_ufw_words(row, src)) for row in now or () for src in row["from"]}
        for row in was:
            for src in row["from"]:
                words = _ufw_words(row, src)
                if tuple(words) in kept:
                    continue
                mine = src.split("/")[0] in addresses
                out.append(Leftover(
                    UFW, " ".join(words), host, HAND,
                    f"on {host}, as root: ufw delete {' '.join(words)}",
                    "yes: the rule admits the address, whoever holds it" if mine
                    else "no: the source is not the host's address"))
    return out


def _directory(former: dict, current: dict) -> list[Leftover]:
    out = []
    for host, was, now in _held(former, current, "freeipa_server_members"):
        for fqdn in sorted(set(was) - set(now or ())):
            out.append(Leftover(
                DIRECTORY, f"host entry {fqdn}", host, HAND,
                f"on {host}, as the directory's admin: ipa host-del {fqdn}",
                "no: the entry belongs to the name; a host given the same name uses it"))
    for host, was, now in _held(former, current, "freeipa_server_hostgroups"):
        for group, row in sorted(was.items()):
            still = (now or {}).get(group, {}).get("hosts", ())
            for fqdn in sorted(set(row["hosts"]) - set(still)):
                out.append(Leftover(
                    DIRECTORY, f"member {fqdn} of hostgroup {group}", host, HAND,
                    f"on {host}, as the directory's admin: ipa hostgroup-remove-member "
                    f"{group} --hosts={fqdn}",
                    "no: the entry belongs to the name; a host given the same name uses it"))
    return out


def _known_hosts(former: dict, current: dict) -> list[Leftover]:
    pins = ("no: the line pins the departed host's key at that address; a new host there has "
            "another key and gets a line of its own, and the old key stays trusted until the "
            "line goes")
    out = []
    for host, was, now in _held(former, current, "proxmox_cluster_known_hosts"):
        if not isinstance(was, dict):
            continue
        for address in sorted(set(was) - set(now if isinstance(now, dict) else ())):
            out.append(Leftover(
                KNOWN_HOSTS, f"{address} in {CLUSTER_KNOWN_HOSTS}", host, HAND,
                f"on {host}, as root: ssh-keygen -R {address} -f {CLUSTER_KNOWN_HOSTS}", pins))
    for host, was, now in _held(former, current, "vuln_scan_hosts"):
        if not isinstance(was, list):
            continue
        dialled = {h["host"] for h in now or ()}
        for row in was:
            if row["host"] not in dialled:
                out.append(Leftover(
                    KNOWN_HOSTS, f"{row['host']} in {SCAN_KNOWN_HOSTS}", host, HAND,
                    f"on {host}, as root: ssh-keygen -R {row['host']} -f {SCAN_KNOWN_HOSTS}",
                    pins))
    return out


def _public_dns(old: Site, new: Site) -> list[Leftover]:
    was, now = public_records(old), public_records(new)
    if was is None:
        return []
    kept = {(r.name, r.type) for r in (now.records if now else ())}
    provider = next(n for n, p in old.info.providers.items() if p.get("type") == "public-dns")
    out = []
    for rec in sorted({(r.name, r.type) for r in was.records} - kept):
        out.append(Leftover(
            PUBLIC_DNS, f"{rec[1]} record {rec[0]} of zone {was.zone}", provider, COMMAND,
            f"add {{name: {rec[0]}, type: {rec[1]}}} to `remove` in dns-records.yml, set "
            f"`deletes: true` on provider {provider} in site.yml, commit, then run "
            "`fundament play cloud.sync_public_dns`"))
    return out


def _guest(old: Site, name: str) -> list[Leftover]:
    place = old.hosts[name].placement
    if place is None:
        return []
    tool = "pct" if old.hosts[name].kind == "container" else "qm"
    return [Leftover(
        GUEST, f"{old.hosts[name].kind} {place.vmid}", place.parent, HAND,
        f"on {place.parent}, as root: {tool} stop {place.vmid}; "
        f"{tool} destroy {place.vmid} --purge")]


def _cloud(old: Site, name: str) -> list[Leftover]:
    cloud = old.hosts[name].cloud
    if cloud is None:
        return []
    return [Leftover(
        CLOUD, f"instance {cloud.instance_name} of account {cloud.account} in {cloud.location}",
        cloud.provider, HAND,
        "delete it with its volumes at the provider; `fundament play cloud.delete_cloud_vm "
        f"-e host={name}` reads the placement from the model and runs only while the host is "
        "in it, so it is for before the host's file is removed")]


def _mesh(old: Site, name: str) -> list[Leftover]:
    out = []
    for svc in old.services.values():
        if svc.type == "mesh-peer" and name in providers(old, svc.name):
            provider = str(svc.params.get("provider"))
            out.append(Leftover(
                MESH, f"peer {name} of service {svc.name}, with its setup key and groups",
                provider, HAND,
                f"in the mesh's management: delete the peer {name}; `fundament play "
                f"network.mesh_inventory -e mesh_provider={provider}` lists what the account "
                "holds that the model does not derive"))
    return out


def _store(old: Site, new: Site, name: str) -> list[Leftover]:
    refs = {s.ref for s in derive(old)[0]} - {s.ref for s in derive(new)[0]}
    return [Leftover(
        STORE, ref, "store", COMMAND,
        f"fundament secret rm {ref} (asks for the ref typed; `fundament secret check` lists it "
        "as an orphan)") for ref in sorted(refs) if ref.startswith(f"host/{name}/")]


def plan(site_dir: Path, current: Site, name: str, rev: str) -> Departed:
    if name in current.hosts:
        raise IntakeError(USAGE, f"{name} is in the model"
                          + (" (parked)" if current.hosts[name].parked else "")
                          + "; remove its file and attachment rows first")
    old = former_site(site_dir, rev)
    if name not in old.hosts:
        raise IntakeError(USAGE, f"no host {name} in the site at {rev}; name the revision "
                          "just before its removal with --from")
    was, now = _vars(old), _vars(current)
    addresses = {a for rec in host_addresses(site_addresses(old), name)
                 for a in (rec.address, rec.address6) if a}
    found = [*_appliance(was, now), *_ufw(was, now, addresses), *_directory(was, now),
             *_known_hosts(was, now), *_public_dns(old, current), *_guest(old, name),
             *_cloud(old, name), *_mesh(old, name), *_store(old, current, name)]
    return Departed(name, rev, current.names.retired.get(name), tuple(found))


def text(d: Departed) -> str:
    head = f"host {d.host}, in the model at {d.former} and not now"
    if d.went_to:
        head += f"; retired: {d.went_to}"
    if not d.leftovers:
        return head + "\nnothing the model derived for it is left on another holder"
    lines = [head, f"{len(d.leftovers)} left, none removed by a converge:"]
    for n in sorted({x.item for x in d.leftovers}):
        lines.append(f"== {n}. {TITLES[n]}")
        for x in (x for x in d.leftovers if x.item == n):
            lines.append(f"  {x.what}  [{x.where}]")
            lines.append(f"    {x.removes}: {x.how}")
            if x.inherited:
                lines.append(f"    a new host at its address inherits it: {x.inherited}")
    lines.append("read from the model, not from the holders: whether an item is still there is "
                 "not checked")
    return "\n".join(lines)

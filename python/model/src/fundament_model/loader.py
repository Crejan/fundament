"""Read a site directory and the catalogue into a Site, and validate it.

Parsing checks each file's shape; validation checks every reference across
files and runs the derivations once, so a site that loads is a site every
query can answer. All problems are collected and raised as one ModelError.
"""

from __future__ import annotations

import base64
import os
import re
import stat
from dataclasses import replace
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from fundament_secrets.errors import RefError
from fundament_secrets.refs import parse_ref
from fundament_secrets.routes import parse_config
from fundament_secrets.site import public_rel
from fundament_secrets.store import PUBLIC_DIR

from ._check import DOTTED, OS_KEY, SITE_NAME, SITE_NAME_RULE, SITE_NAMES_TAKEN, Check
from ._parse import data_of, named, ref_of, table, tables_of
from .approvals import (
    APPROVAL_CA,
    BROKER_KEY,
    approval_broker,
    approval_jobs,
    as_of_problem,
    check_approval_jobs,
    check_approval_keys,
    check_approvals,
)
from .bindings import REALM_CA
from .ca import check_ca
from .catalogue import (
    CATALOGUE_FILES,
    HARDWARE_DIR,
    extend,
    product_catalogue,
)
from .dns_zone import check_jobs, check_zones, zone_jobs
from .domain import derive_providers, kerberos_realm, portal_sso, redundant_line
from .entities import (
    MIRROR_FAMILIES,
    PROVIDER_TYPES,
    Catalogue,
    Host,
    Job,
    Site,
    SiteInfo,
)
from .entitlements import check_entitlements, entitlement_groups
from .errors import ModelError
from .firewalls import check_cloud_hypervisors
from .guests import check_reach
from .holds import check_held_readers, check_holds, with_held_memberships
from .homes import check_homes
from .hostnet import check_network
from .idp import check_idp
from .inventory import check_findings, check_inventory
from .load_cloud import check_cloud, cloud_of
from .load_edge import check_edge, check_records, records_of
from .load_identity import SSH_KEY, check_identity, identity_of, people_of, persons_of
from .load_names import names_of
from .load_net import (
    host_of,
    rows_of,
    segments_of,
    validate_consoles,
    validate_hosts,
    validate_planned,
    with_default_os,
)
from .load_ops import check_ops, jobs_of, maintenance_of, observability_of, vulnerabilities_of
from .load_people import check_people
from .load_policy import (
    check_rules,
    foreign_of,
    implicit_off_of,
    modes_of,
    policy_of,
    validate_policy,
)
from .load_storage import backups_of, check_storage, storage_of
from .load_svc import check_forwards, services_of, validate_dhcp, validate_services
from .load_virt import check_guests, check_mounts, virt_of
from .machine import check_kernels
from .notes import check_notes
from .part import (
    PARTS_DIR,
    ca_problems,
    class_values,
    compose,
    controller_of,
    device,
    directory_problems,
    home_problems,
    isolation_rows,
    name_problem,
    part_of,
    present,
    segment_rows,
    service_rows,
    settle,
    split_path,
    storage_rows,
    together,
    virt_rows,
    without_deliveries,
)
from .people import backend as backend_of
from .people import converged
from .profile_table import CARRIER_KEY, carried_targets, check_table
from .relations import PROPOSED_FILE
from .resolve import resolve_addresses, resolve_names
from .revocations import REVOKED_FILE
from .revocations import parse as parse_revocations
from .secret_slots import converge_waves, derive
from .servers import check_resolvers, check_servers
from .site_roles import COLLECTIONS, SITE_ROLES, shared_root
from .vpn import check_vpn
from .yamlio import MAX_BYTES, load_budget, read_yaml

# The managed class's slot whose public half the runner's agent and root's key file share.
AUTOMATION_KEY = "site/automation-key"

_REALM = re.compile(r"[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?(\.[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?)+")
# cli-iface: the release pin, the exact release of the product, quoted ("0.7.0").
RELEASE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
# The sha256 of the SHA256SUMS of the published release, which the operator's release run prints,
# and the address a release tag's files are under: where a controller installs the pin from.
RELEASE_SHA256 = re.compile(r"[0-9a-f]{64}")
# No `user:token@`: the address is committed, passed in argv and written to a log header.
RELEASE_SOURCE = re.compile(r"https://[^\s?#@/]+(/[^\s?#]*)?")


def _site_info(c: Check, site_dir: Path) -> SiteInfo | None:
    path = site_dir / "site.yml"
    if not path.is_file():
        raise ModelError([f"site {site_dir}: no site.yml"])
    data = read_yaml(path)
    where = f"site {site_dir.name}"
    if not c.mapping(data, where, ("name", "base_domain", "release"),
                     ("release_sha256", "release_source", "realm", "timezone", "locale",
                      "contact", "mirrors", "providers", "secrets", "shared_slots", "controller",
                      "search", SITE_ROLES, "policy", "default_os")):
        return None
    name = c.text(data, "name", where)
    if name and not SITE_NAME.fullmatch(name):
        c.add(f"{where}: name {name!r} is no site name ({SITE_NAME_RULE})")
        name = None
    if name in SITE_NAMES_TAKEN:
        c.add(f"{where}: no site is named {name}: {SITE_NAMES_TAKEN[name]}")
    if name and name != site_dir.name:
        c.add(f"{where}: name {name} differs from its directory {site_dir.name}")
    providers = data.get("providers") or {}
    if not isinstance(providers, dict):
        c.add(f"{where}: providers is a mapping of provider name to {{type, ...}}")
        providers = {}
    for key, spec in providers.items():
        here = f"{where} provider {key}"
        if not isinstance(spec, dict):
            c.add(f"{here}: a provider is {{type, ...}}")
        elif named(c, key, here):
            c.text(spec, "type", here, choices=PROVIDER_TYPES)
    base_domain = c.text(data, "base_domain", where, pattern=DOTTED) or ""
    providers, redundant = derive_providers(providers, base_domain, where)
    realm = c.text(data, "realm", where, default=None, pattern=_REALM)
    if realm is None:
        realm = kerberos_realm(base_domain)
    elif base_domain and realm == kerberos_realm(base_domain):
        redundant.append(redundant_line(where, "realm", realm, "base_domain"))
    mirrors = data.get("mirrors") or {}
    if not c.mapping(mirrors, f"{where} mirrors", (), tuple(sorted(MIRROR_FAMILIES))):
        mirrors = {}
    for family in mirrors:
        c.text(mirrors, family, f"{where} mirrors")
    shared: dict[str, str] = {}
    for key, ref in table(c, data, "shared_slots", where):
        try:
            parse_ref(f"site/{key}")
            shared[key] = parse_ref(ref)
        except RefError as exc:
            c.add(f"{where} shared_slots {key}: {exc}")
    controller = None
    if data.get("controller") is not None:
        controller = ref_of(c, data["controller"], f"{where} controller", ("group", "segment"))
    secrets = None
    if data.get("secrets") is not None:
        secrets = parse_config(data["secrets"], where, c.problems)
    release = data.get("release")
    if release is not None and not (isinstance(release, str) and RELEASE.fullmatch(release)):
        c.add(f"{where}: release {release!r} is not an exact release; write the release the "
              "site runs on, quoted, as three numbers: release: \"0.7.0\"")
        release = None
    else:
        release = c.text(data, "release", where, pattern=RELEASE)
    # Read by the controller's install scripts before `fundament` exists (they find it in the
    # file); the load only refuses what they would take for a value.
    c.text(data, "release_sha256", where, default=None, pattern=RELEASE_SHA256)
    c.text(data, "release_source", where, default=None, pattern=RELEASE_SOURCE)
    return SiteInfo(
        name=name or site_dir.name,
        base_domain=base_domain, realm=realm, redundant=tuple(redundant),
        timezone=c.text(data, "timezone", where, default="Etc/UTC"),
        # A base locale every family ships, so no host needs a locale package for it.
        locale=c.text(data, "locale", where, default="C.UTF-8"),
        contact=c.text(data, "contact", where, default=None),
        mirrors=dict(mirrors), providers=providers, shared_slots=shared, secrets=secrets,
        release=release or "",
        default_os=c.text(data, "default_os", where, default=None, pattern=OS_KEY),
        controller=controller, search=c.names(data, "search", where, pattern=DOTTED),
        site_roles=c.text(data, SITE_ROLES, where, default=None),
        policy=modes_of(c, data.get("policy"), where))


def _public_text(c: Check, site_dir: Path, rel: str, what: str) -> str | None:
    """The ASCII text of a public file the loader reads under public/: a regular file
    under plain directories; absent is None."""
    path = site_dir / rel
    # Every component below the site: a linked public/ or public/site would hand the
    # loader a file from elsewhere as well as a linked leaf.
    parts = rel.split("/")
    for depth in range(1, len(parts)):
        folder = site_dir.joinpath(*parts[:depth])
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            c.add(f"site {site_dir.name}: {'/'.join(parts[:depth])} is a link or no "
                  f"directory; a site holds the {what} under plain directories")
            return None
    try:
        status = path.lstat()
        mode = status.st_mode
    except FileNotFoundError:
        return None
    except OSError as exc:
        c.add(f"site {site_dir.name}: {rel}: unreadable ({exc.strerror})")
        return None
    if not stat.S_ISREG(mode):
        c.add(f"site {site_dir.name}: {rel} is not a regular file (a link or a directory); "
              f"a site holds the {what} as a file")
        return None
    if status.st_size > MAX_BYTES:  # a key is a line and a CA a few KB; SSH_KEY has no length
        c.add(f"site {site_dir.name}: {rel}: {status.st_size} bytes, over {MAX_BYTES}")
        return None
    try:
        return path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError) as exc:
        c.add(f"site {site_dir.name}: {rel}: not ASCII ({exc})")
        return None


def _automation_public(c: Check, site_dir: Path, key: str = AUTOMATION_KEY,
                       public: str = PUBLIC_DIR) -> str | None:
    """A generated key's public half under `public`: a regular file holding one whole key
    line; absent is None (the store writes it on init, after a first load)."""
    rel = f"{public}/{key}.pub"
    text = _public_text(c, site_dir, rel, "public half")
    if text is None:
        return None
    line = text[:-1] if text.endswith("\n") else text
    if not SSH_KEY.fullmatch(line):
        c.add(f"site {site_dir.name}: {rel} is not one whole SSH public key line")
        return None
    return line


# `wg pubkey` prints 32 bytes as 44 base64 characters, the last one `=`.
WIREGUARD_KEY = re.compile(r"[A-Za-z0-9+/]{43}=")


def _wireguard_public(c: Check, site_dir: Path, site: Site,
                      public: str) -> dict[tuple[str, str], str]:
    """The public halves of the hosts' WireGuard keys, each a regular file holding one key."""
    out: dict[tuple[str, str], str] = {}
    for host in sorted(site.hosts):
        for iface in site.hosts[host].interfaces or ():
            if iface.type != "wireguard":
                continue
            rel = f"{public}/host/{host}/wireguard-{iface.name}.pub"
            text = _public_text(c, site_dir, rel, "public half")
            if text is None:
                continue
            line = text[:-1] if text.endswith("\n") else text
            if WIREGUARD_KEY.fullmatch(line):
                out[(host, iface.name)] = line
            else:
                c.add(f"site {site_dir.name}: {rel} is not one whole WireGuard public key")
    return out


def _account_public(c: Check, site_dir: Path, public: str = PUBLIC_DIR) -> dict[str, str]:
    """The command accounts' public halves, each a regular file holding one key line; an
    account without one has no key line on its hosts yet."""
    out: dict[str, str] = {}
    for path in sorted((site_dir / public / "account").glob("*/ssh-key.pub")):
        rel = f"{public}/account/{path.parent.name}/ssh-key.pub"
        text = _public_text(c, site_dir, rel, "public half")
        if text is None:
            continue
        line = text[:-1] if text.endswith("\n") else text
        if SSH_KEY.fullmatch(line):
            out[path.parent.name] = line
        else:
            c.add(f"site {site_dir.name}: {rel} is not one whole SSH public key line")
    return out


_PEM_WHOLE = re.compile(
    r"(?:\s*-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]*-----END CERTIFICATE-----)+\s*")


def _realm_ca(c: Check, site_dir: Path) -> tuple[str, ...] | None:
    """The realm CA's certificates (REALM_CA), each its DER as one canonical base64 string;
    absent is None, which the bindings that need it refuse. Checked whole: certificate
    blocks and whitespace only (cryptography's reader skips other text), certificates
    cryptography reads, no duplicate. Not checked: expiry, the CA flag, the signature; a
    load does not read the clock, and trust is the operator's commit."""
    where = f"site {site_dir.name}: {REALM_CA}"
    text = _public_text(c, site_dir, REALM_CA, "realm CA")
    if text is None:
        return None
    if not _PEM_WHOLE.fullmatch(text):
        c.add(f"{where}: not certificate blocks alone (-----BEGIN CERTIFICATE----- ... "
              "-----END CERTIFICATE-----, whitespace between)")
        return None
    try:
        certificates = x509.load_pem_x509_certificates(text.encode("ascii"))
    except ValueError as exc:
        c.add(f"{where}: a block is no certificate ({exc})")
        return None
    out: list[str] = []
    for n, cert in enumerate(certificates, start=1):
        # The DER as it was read: the strings bound to roles do not depend on a re-encoding.
        canonical = base64.b64encode(cert.public_bytes(Encoding.DER)).decode("ascii")
        if canonical in out:
            c.add(f"{where}: block {n} repeats block {out.index(canonical) + 1}")
            return None
        out.append(canonical)
    return tuple(out)


# site-ca: the site CA's public halves, as the store writes them (`<ref>.pub`).
SITE_CA_X509 = "site/ca/x509"
SITE_CA_SSH = "site/ca/ssh"
SITE_CA_INTERMEDIATE = "site/ca/intermediate"
# The root of persons' VPN certificates, which the IKEv2 responder alone trusts.
SITE_CA_VPN = "site/ca/vpn"


def _site_ca_cert(c: Check, site_dir: Path, ref: str = SITE_CA_X509,
                  label: str = "site CA certificate") -> str | None:
    """The site CA's certificate the store wrote: one certificate block, read whole as the
    realm CA's file is; absent is None, which the bindings that need it refuse. step-ca:
    the online signer's certificate the same way."""
    rel = f"{PUBLIC_DIR}/{ref}.pub"
    text = _public_text(c, site_dir, rel, label)
    if text is None:
        return None
    try:
        whole = _PEM_WHOLE.fullmatch(text) and len(
            x509.load_pem_x509_certificates(text.encode("ascii"))) == 1
    except ValueError:
        whole = False
    if not whole:
        c.add(f"site {site_dir.name}: {rel} is not one certificate block alone")
        return None
    return text.strip() + "\n"


def _revoked_hosts(c: Check, site_dir: Path) -> tuple[tuple[str, str], ...]:
    """The revoked host certificates the site CA's CRL names; absent is none."""
    text = _public_text(c, site_dir, REVOKED_FILE, "list of revoked host certificates")
    if text is None:
        return ()
    try:
        return parse_revocations(text)
    except ValueError as exc:
        c.add(f"site {site_dir.name}: {REVOKED_FILE}: {exc}; `fundament ca revoke --host` "
              "writes it and nothing else does")
        return ()


def _ssh_ca_public(c: Check, site_dir: Path) -> str | None:
    """The SSH CA's key line out of its public half, the store's `@cert-authority * <key>`
    known_hosts line; absent is None."""
    rel = f"{PUBLIC_DIR}/{SITE_CA_SSH}.pub"
    text = _public_text(c, site_dir, rel, "public half")
    if text is None:
        return None
    marker, _, line = text.rstrip("\n").partition("* ")
    if marker != "@cert-authority " or not SSH_KEY.fullmatch(line):
        c.add(f"site {site_dir.name}: {rel} is not one `@cert-authority * <key>` line")
        return None
    return line


def _part_info(info: SiteInfo, part: str) -> SiteInfo:
    """A part's settings: its site's, under the part's name."""
    return replace(info, name=part, part_of=info.name)


def load_site_info(site_dir: str | Path) -> SiteInfo:
    """site.yml alone, validated: for a reader that needs the site's settings, not its model.
    Of a part (`<site directory>/<part>`), its site's under the part's name."""
    site_dir, part = split_path(Path(site_dir))
    c = Check()
    if links := _links(site_dir):
        raise ModelError(links)
    info = _site_info(c, site_dir)
    if c.problems or info is None:
        raise ModelError(c.problems)
    return info if part is None else _part_info(info, part)


# The files a site directory holds at its top level; any other *.yml there is
# a typo (`backup.yml`) that would otherwise be ignored without a word.
SITE_FILES = ("site.yml", "segments.yml", "services.yml", "policy.yml", "identity.yml",
              "storage.yml", "jobs.yml", "virt.yml", "backups.yml", "persons.yml",
              "maintenance.yml", "observability.yml", "dns-records.yml", "cloud.yml",
              "people.yml", "names.yml", "vulnerabilities.yml")
# The directories of one file per entity. A site's load reads the names in PARTS_DIR, never
# the files: each is a part's, read by that part's load (`part`).
TABLE_DIRS = ("hosts", "attachments", PARTS_DIR)
CATALOGUE_DIR = "catalogue"
# The layout the loader reads: a directory -> (the files it names, or None for one file per
# entity; its subdirectories). Nothing else under a site directory is read. PUBLIC_DIR is
# the secret store's (the public halves it writes): its files are no model files, so the
# layout check passes over them; the halves the load uses are read by name further down.
# The top level's `policy.lock` (`policy_lock.LOCK_FILE`) is `fundament flows`'s: no YAML
# suffix, so the layout check passes it, and the loader never reads it. The same command's
# `policy.proposed.yml` (UNREAD_FILES) is named here so the layout check passes it; it is
# never read either: proposed rows apply only once accepted into policy.yml.
# ACKNOWLEDGED_FILE is `fundament check`'s record of acknowledged findings: never read by the
# load; the check reads it to tell new lines from acknowledged ones.
# COLLECTIONS has its own check (`site_role_problems`), run by the converge, not here.
# DOC_DIR holds the site's hand-written pages (`fundament doc` copies them): named, never read;
# a note's link names one of them (`notes.check_notes`).
DOC_DIR = "doc"
LAYOUT: dict[str, tuple[tuple[str, ...] | None, tuple[str, ...]]] = {
    "": (SITE_FILES, (*TABLE_DIRS, CATALOGUE_DIR, PUBLIC_DIR, COLLECTIONS, DOC_DIR)),
    **{d: (None, ()) for d in TABLE_DIRS},
    CATALOGUE_DIR: (CATALOGUE_FILES, (HARDWARE_DIR,)),
    f"{CATALOGUE_DIR}/{HARDWARE_DIR}": (None, ()),
}
_YAML_SUFFIXES = (".yml", ".yaml")
ACKNOWLEDGED_FILE = "acknowledged.yml"
UNREAD_FILES = (PROPOSED_FILE, ACKNOWLEDGED_FILE)


def _links(site_dir: Path) -> list[str]:
    """Every link among the layout's directories and their entries, before anything is
    read: a committed link passes a clean-tree check (git tracks its text) and would let
    the loader read a file no commit holds (decision 46, ruling 4; the rule of the public
    halves)."""
    where = f"site {site_dir.name}"
    out = []
    for rel in LAYOUT:
        folder = site_dir / rel
        if rel and folder.is_symlink():
            out.append(f"{where}: {rel} is a link; a site holds no links")
            continue
        if not folder.is_dir():
            continue
        out += [f"{where}: {path.relative_to(site_dir).as_posix()} is a link; a site holds "
                "no links" for path in sorted(folder.iterdir()) if path.is_symlink()]
    return out + _tree_links(where, site_dir, site_dir / COLLECTIONS)


def _tree_links(where: str, base: Path, root: Path) -> list[str]:
    """Every link anywhere under `root`, shown relative to `base`."""
    return [f"{where}: {(Path(folder) / name).relative_to(base).as_posix()} is a link; a site "
            "holds no links" for folder, dirs, files in os.walk(root)
            for name in sorted(dirs + files) if (Path(folder) / name).is_symlink()]


# Sites of one repository share their roles.
def _roles_root(c: Check, site_dir: Path, info: SiteInfo | None) -> Path:
    """The directory the site's roles are read from: its own `collections/`, or the one
    `site.yml site_roles` names (`site_roles.shared_root`), never both. A refusal is a
    problem on `c`; the own directory stands in then."""
    own = site_dir / COLLECTIONS
    if info is None or info.site_roles is None:
        return own
    where = f"site {site_dir.name}"
    if os.path.lexists(own):
        c.add(f"{where}: {SITE_ROLES} {info.site_roles} and {COLLECTIONS}/ both; a site has one "
              "roles directory")
        return own
    path, problem = shared_root(site_dir, info.site_roles)
    if path is None:
        c.add(f"{where}: {problem}")
        return own
    return path


def site_roles_root(site_dir: str | Path) -> Path:
    """The directory the site's roles are read from, for the tree check and the converge:
    `<site>/collections`, or the resolved `site_roles` directory; a part's are its site's.
    Raises ModelError as `load_site_info` does and when `site_roles` is refused."""
    site_dir = split_path(Path(site_dir).resolve())[0]
    c = Check()
    info = _site_info(c, site_dir)
    root = _roles_root(c, site_dir, info)
    if c.problems:
        raise ModelError(c.problems)
    return root


def layout_reads(rel: str) -> bool:
    """Whether a reader of the site reads the file at `rel` (relative to the site
    directory, `/`-separated): a named model file, a `*.yml` of a table or hardware
    directory, a public half, any file of the site's collections. The converge refuses such
    a file when git ignores it."""
    folder, _, name = rel.rpartition("/")
    if rel == REALM_CA or rel.startswith(f"{COLLECTIONS}/"):
        return True
    if folder == PUBLIC_DIR or folder.startswith(f"{PUBLIC_DIR}/"):
        return name.endswith(".pub") or rel == REVOKED_FILE
    if folder not in LAYOUT:
        return False
    files = LAYOUT[folder][0]
    return name in files if files is not None else name.endswith(".yml")


def _layout(c: Check, site_dir: Path) -> None:
    """Every file the loader would ignore is refused by name: a YAML suffix in another
    case or spelling, a model file the layout does not name, a directory it does not
    name (nested ones included). Dot files are an editor's or a tool's, never a typo."""
    where = f"site {site_dir.name}"
    for rel, (files, subdirs) in LAYOUT.items():
        folder = site_dir / rel
        if not folder.is_dir():
            continue
        for path in sorted(folder.iterdir()):
            name = path.relative_to(site_dir).as_posix()
            if path.name.startswith("."):
                continue
            if path.is_dir():
                if path.name not in subdirs:
                    c.add(f"{where}: {name} is no directory of the layout "
                          f"({', '.join(subdirs) or 'none here'})")
            elif path.suffix.lower() in _YAML_SUFFIXES and path.suffix != ".yml":
                c.add(f"{where}: {name} is ignored; model files end in .yml")
            elif path.suffix == ".yml" and files is not None and path.name not in files \
                    and not (rel == "" and path.name in UNREAD_FILES):
                c.add(f"{where}: {name} is no model file ({', '.join(files)})")
            elif path.suffix == ".yml" and rel == PARTS_DIR and (problem := name_problem(
                    path.stem, (site_dir.name, *LAYOUT[""][1]))):
                c.add(f"{where}: {name}: {problem}")


def load_site(site_dir: Path | str, *, product: Catalogue | None = None,
              as_of: str | None = None) -> Site:
    """The site under `site_dir`, validated against the product catalogue
    (`product`, for tests; the package's own by default) with the site's
    `catalogue/` merged on top; or the part of a site that `<site directory>/<part>` names
    (`part.split_path`), a load of its own. `as_of` is the converge's, the time of the site
    commit it pins (`Site.as_of`). Raises ModelError naming every problem."""
    site_dir, part = split_path(Path(site_dir).resolve())
    if as_of is not None and (problem := as_of_problem(as_of)):
        raise ModelError([f"site {site_dir.name}: {problem}"])
    with load_budget(site_dir):
        if part is None:
            return _load_site(site_dir, product, as_of)
        return _load_part(site_dir, part, product, as_of)


def _hosts(c: Check, site_dir: Path, part: str | None, elsewhere: dict[str, str] | None = None
           ) -> dict[str, Host]:
    """The host files of one load: a site's are those that name no part, a part's those that
    name it. A part a host names is a file of PARTS_DIR, by name. `elsewhere` takes the
    names a site's load leaves out, each with its part."""
    known = {path.stem for path in (site_dir / PARTS_DIR).glob("*.yml")}
    out = {}
    for name, path in tables_of(site_dir, "hosts").items():
        host = host_of(c, name, path)
        if host is None:
            continue
        if part is None and host.part is not None and host.part not in known:
            c.add(f"host {name}: part {host.part} is no part of the site: no "
                  f"{PARTS_DIR}/{host.part}.yml")
        if host.part == part:
            out[name] = host
        elif host.part is not None and elsewhere is not None:
            elsewhere[name] = host.part
    return out


def _assemble(c: Check, info: SiteInfo | None, catalogue: Catalogue, data, hosts, tables
              ) -> tuple[Site, dict[str, Job]]:
    """The site as its files state it, before any check across them, and its declared jobs.
    `data` gives a site file's content by name, `hosts` the host files, `tables` each
    segment's attachment table: a site's are its files, a part's what `_load_part` derives."""
    segments = segments_of(c, data("segments.yml"))
    if info is not None:
        segments, lines = portal_sso(segments, info.base_domain)
        info = replace(info, redundant=info.redundant + tuple(lines))
    hosts = hosts()
    records = records_of(c, data("dns-records.yml"))
    groups, flows, callers = policy_of(c, data("policy.yml"))
    if info is None:
        raise ModelError(c.problems)
    services = services_of(c, data("services.yml"), catalogue)
    declared_jobs = jobs_of(c, data("jobs.yml"))
    return Site(
        info=info, catalogue=catalogue, segments=segments,
        rows=rows_of(c, tables), hosts=hosts,
        services=services,
        groups=groups, flows=flows, command_callers=callers,
        foreign=foreign_of(c, data("policy.yml")),
        implicit_off=implicit_off_of(c, data("policy.yml")),
        identity=identity_of(c, data("identity.yml")),
        storage=storage_of(c, data("storage.yml")),
        # dns-zone: a zone's sync job beside the declared ones.
        jobs={**zone_jobs(services), **declared_jobs},
        virt=virt_of(c, data("virt.yml")),
        backups=backups_of(c, data("backups.yml")),
        persons=persons_of(c, data("persons.yml")),
        maintenance=maintenance_of(c, data("maintenance.yml")),
        observability=observability_of(c, data("observability.yml")),
        dns_records=records[0], dns_remove=records[1],
        cloud=cloud_of(c, data("cloud.yml")),
        people=people_of(c, data("people.yml")),
        names=names_of(c, data("names.yml")),
        vulnerabilities=vulnerabilities_of(c, data("vulnerabilities.yml"))), declared_jobs


def _load_site(site_dir: Path, product: Catalogue | None, as_of: str | None) -> Site:
    if not site_dir.is_dir():
        raise ModelError([f"site {site_dir}: no such directory"])
    if links := _links(site_dir):
        raise ModelError(links)
    c = Check()
    info = _site_info(c, site_dir)
    roles = _roles_root(c, site_dir, info)
    if roles != site_dir / COLLECTIONS and (links := _tree_links(f"site {site_dir.name}",
                                                                 roles.parent, roles)):
        raise ModelError(c.problems + links)
    try:
        catalogue = extend(product or product_catalogue(), site_dir / CATALOGUE_DIR, roles=roles)
    except ModelError as exc:
        raise ModelError(c.problems + exc.problems) from None
    _layout(c, site_dir)
    if not (site_dir / "segments.yml").is_file():
        c.add(f"site {site_dir.name}: no segments.yml")
    part_hosts: dict[str, str] = {}
    site, declared_jobs = _assemble(
        c, info, catalogue, lambda rel: data_of(site_dir, rel),
        lambda: _hosts(c, site_dir, None, part_hosts),
        {segment: read_yaml(path)
         for segment, path in tables_of(site_dir, "attachments").items()})
    # A part's own host a row of the site names (its address at home) is held as a device
    # with that row would be: the address reserved, the name served, nothing converged.
    kept = {row.owner: device(row.owner) for row in site.rows
            if row.owner in part_hosts and row.owner not in site.hosts}
    site = replace(site, part_hosts=part_hosts, hosts={**site.hosts, **kept})
    return _validated(c, site, site_dir, declared_jobs, as_of)


# The site files a part takes whole from its site: who its people are and how it is run.
# The others it derives from the site by a rule (`part`), states itself, or has none of.
PART_TAKES = ("identity.yml", "persons.yml", "people.yml", "maintenance.yml",
              "observability.yml")


def _load_part(site_dir: Path, part: str, product: Catalogue | None,
               as_of: str | None) -> Site:
    """The part `parts/<part>.yml` of the site at `site_dir` describes. The site loads first,
    as itself; what the part takes of it is composed here, and nothing of the loaded site
    stays on the part but the lines `part.together` keeps."""
    try:
        home = _load_site(site_dir, product, None)
    except ModelError as exc:
        raise ModelError([f"part {part}: its site {site_dir.name} does not load",
                          *exc.problems]) from None
    c = Check()
    stated = read_yaml(site_dir / PARTS_DIR / f"{part}.yml")
    spec = part_of(c, part, home.info.name, stated)
    if spec is None:
        raise ModelError(c.problems)
    own = _hosts(c, site_dir, part)
    names, classes = present(spec, home, own)
    of_site = {rel: data_of(site_dir, rel)
               for rel in ("segments.yml", "services.yml", "storage.yml", "virt.yml")}
    files = {rel: data_of(site_dir, rel) for rel in PART_TAKES}
    files["segments.yml"] = segment_rows(c, spec, of_site["segments.yml"],
                                         stated.get("segments"))
    c.problems += home_problems(spec, home)
    have = set(files["segments.yml"])
    files["services.yml"] = service_rows(c, spec, of_site["services.yml"],
                                         stated.get("services"), names, classes, have)
    files["storage.yml"] = storage_rows(c, spec, of_site["storage.yml"], stated.get("storage"))
    files["virt.yml"] = virt_rows(c, spec, of_site["virt.yml"], stated.get("virt"))
    # Parsed here for their prefixes alone; `_assemble` parses them again and names problems.
    files["policy.yml"] = isolation_rows(
        c, spec, home, segments_of(Check(), files["segments.yml"]), stated.get("policy"))
    catalogue = replace(home.catalogue,
                        part_class_params=class_values(c, spec, home, stated.get("values")))
    tables = stated.get("attachments") or {}
    if not isinstance(tables, dict):
        c.add(f"{PARTS_DIR}/{part}.yml attachments: a mapping of segment to its table")
        tables = {}
    policy = files["policy.yml"]
    groups = set(policy.get("groups") or {}) if isinstance(policy, dict) and isinstance(
        policy.get("groups"), dict) else set()
    info = replace(_part_info(home.info, part),
                   controller=controller_of(c, spec, home, have, groups))
    site, declared_jobs = _assemble(c, info, catalogue, files.get, lambda: own, tables)
    site = compose(c, replace(site, part=spec), home)
    return _validated(c, site, site_dir, declared_jobs, as_of, home)


def _validated(c: Check, site: Site, site_dir: Path, declared_jobs: dict[str, Job],
               as_of: str | None, home: Site | None = None) -> Site:
    """The assembled site checked across its files, with the public halves it reads and its
    findings. `home`: the loaded site of a part, for what the two say together."""
    # An entitlement in force brings its group into the site's groups before anything reads them.
    site = replace(site, identity=replace(site.identity, groups={
        **site.identity.groups, **entitlement_groups(site)}))
    site = with_default_os(c, site)  # before anything reads a host's os
    validate_hosts(c, site)
    validate_consoles(c, site)
    validate_planned(c, site)
    c.problems += check_notes(site, site_dir)
    addresses, problems = resolve_addresses(site)
    c.problems += problems
    c.problems += resolve_names(site, addresses)[1]
    c.problems += check_network(site, addresses)
    c.problems += check_guests(site, addresses)
    c.problems += check_mounts(site)
    c.problems += check_cloud(site, addresses)
    validate_services(c, site, addresses)
    validate_dhcp(c, site, addresses)
    if not c.problems:  # the providers the clash check reads are validated above
        check_forwards(c, site, addresses)
    validate_policy(c, site)
    if not c.problems:  # derived flows read the services and groups validated above
        if site.part is not None:
            site = without_deliveries(site)
        c.problems += check_identity(site, backend_of(site))
        c.problems += check_people(site, backend_of(site))
        c.problems += check_holds(site)
    if not c.problems:
        site = with_held_memberships(site)  # before anything reads who is in a group
        c.problems += check_edge(site, addresses)
        c.problems += check_idp(site)
    if not c.problems:
        # approvals: the directory sync's job beside the declared ones, once the backend and
        # the broker's host are known.
        c.problems += check_approval_jobs(site, declared_jobs)
        site = replace(site, jobs={**site.jobs, **approval_jobs(site)})
        c.problems += check_rules(site, addresses)
        check_ops(c, site)
    if not c.problems:
        c.problems += check_records(site)
        c.problems += check_servers(site)
        c.problems += check_resolvers(site)
        c.problems += check_zones(site) + check_jobs(site, declared_jobs)  # dns-zone
        c.problems += check_ca(site)  # step-ca
        c.problems += check_vpn(site)
        if site.part is not None:
            c.problems += ca_problems(site) + directory_problems(site)
        c.problems += check_approvals(site)
        c.problems += check_entitlements(site)
        c.problems += derive(site)[2]
        c.problems += check_homes(site)
        c.problems += check_table(site)
        c.problems += check_cloud_hypervisors(site)
        c.problems += check_kernels(site)
        c.problems += check_inventory(site)
        c.problems += check_reach(site)
    if not c.problems:  # who reads at converge is read off the table checked above
        c.problems += converge_waves(site)[1] + check_held_readers(site)
    check_storage(c, site)
    if not c.problems and home is not None:
        site = settle(site, home)
    # A part's halves lie under a directory of their own beside the site's: a twin has its
    # original's name and a key of its own.
    public = public_rel(site.part.name if site.part is not None else None)

    def half(key: str) -> str | None:
        return _automation_public(c, site_dir, key, public)

    node_keys = {name: half(f"site/estate/{name}/node-key") for name in site.cloud.estates}
    # A cluster member's root identity toward the cluster, and every managed
    # host's SSH host key, both `public/host/<h>/<key>.pub` the store writes.
    members = sorted({m for cl in site.virt.clusters.values() for m in cl.members
                      if m in site.hosts})
    cluster_keys = {h: key for h in members if (key := half(f"host/{h}/cluster-key"))}
    carrier_keys = {h: key for h in sorted(site.hosts) if carried_targets(site, h)
                    and (key := half(f"host/{h}/{CARRIER_KEY}"))}
    host_key_public = {h: key for h in sorted(site.hosts)
                       if converged(site, h) and (key := half(f"host/{h}/ssh-host-key"))}
    broker = approval_broker(site)
    # A replaced site starts a fresh cache: the bindings memoised above read these halves.
    site = replace(site, as_of=as_of, automation_public=half(AUTOMATION_KEY),
                   account_public=_account_public(c, site_dir, public),
                   cluster_keys=cluster_keys, host_key_public=host_key_public,
                   wireguard_public=_wireguard_public(c, site_dir, site, public),
                   carrier_keys=carrier_keys,
                   # The realm's CA is the directory's, the same for a part's restored copy.
                   realm_ca=_realm_ca(c, site_dir),
                   approval_ca_public=half(APPROVAL_CA),
                   broker_key_public=half(
                       f"service/{broker.name}/{BROKER_KEY}") if broker else None,
                   node_keys={name: key for name, key in node_keys.items() if key})
    if site.part is None:  # a part has no CA: it reads no half of one, its site's neither
        site = replace(site, site_ca_cert=_site_ca_cert(c, site_dir),
                       site_ca_vpn=_site_ca_cert(c, site_dir, SITE_CA_VPN, "VPN CA certificate"),
                       site_ca_intermediate=_site_ca_cert(c, site_dir, SITE_CA_INTERMEDIATE,
                                                          "online signer certificate"),
                       revoked_host_certificates=_revoked_hosts(c, site_dir),
                       ssh_ca_public=_ssh_ca_public(c, site_dir))
    if not c.problems:  # the public halves are read just above
        c.problems += check_approval_keys(site)
        # The bindings again, with the halves they carry: what they bind reaches the
        # inventory whole or is named here.
        c.problems += check_table(site)
    if c.problems:
        raise ModelError(c.problems)
    if home is not None:
        site = together(site, home)
    loaded = replace(site, findings=check_findings(site))
    loaded.cache.update(site.cache)  # the findings change no derived value
    return loaded

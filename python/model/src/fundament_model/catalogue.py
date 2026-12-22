"""The catalogue: service types, host classes, hardware profiles, role parameters, the OS table.

Two layers. The product catalogue ships in this package (`catalogue/`, read
through importlib.resources) and holds the product's types and classes, no
hardware. A site's catalogue is `<site>/catalogue/`, same layout, every file
optional: its own types, classes and the site's hardware profiles. Every role's parameter
declarations come from its argument specs (`rolespecs`), never written by hand: the
product's `roles.yml` by `make catalogue/roles`, a site's roles read at load from
`<site>/collections` (a site holds no `roles.yml`). The layers
merge product first; a site row named like a product row is refused, so a site
extends the product and never redefines it. A site class may imply a product
class. A part of a site (`part`) has no layer: its catalogue is its site's, with the
class values its file states a level of their own, above the site's.
"""

from __future__ import annotations

import re
from dataclasses import replace
from functools import cache
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

from fundament_secrets.errors import RefError
from fundament_secrets.refs import SITE, parse_ref
from fundament_secrets.slots import parse_slot

from . import bindings, rolespecs
from ._check import ANSIBLE_TAGS, LOGIN, NAME, OS_KEY, ROLE, Check
from ._parse import kernel_block, named, table
from .entities import (
    BIOS_KEYS,
    CLASS_SLOT_NS,
    FIRMWARE,
    HOST_KINDS,
    LEAVER_ASKS,
    MANAGED,
    NO_CLIENT,
    OUTBOUND,
    PHASES,
    PRESENCE,
    RATE_CLASSES,
    REVOKE_BY,
    RUNNER_ROLES,
    SHARE_PROTOCOLS,
    TYPE_SLOT_NS,
    TYPE_TIERS,
    Catalogue,
    CatalogueSlot,
    Cpu,
    EndpointSpec,
    HardwareProfile,
    HostClass,
    OnboardNic,
    OsDefinition,
    OsFamily,
    ParamSpec,
    ProfileRow,
    RoleSpec,
    ServiceType,
    memory_reserve_default,
)
from .entitlements import catalogue_entitlements_of
from .errors import ModelError
from .load_identity import accounts_of, command_accounts_of, deliveries_of, grants_of
from .load_ops import contribution_of
from .params import lookup_problem, parse_specs, role_values, spec_defaults
from .query import expand_classes
from .site_roles import COLLECTIONS
from .yamlio import read_yaml

PRODUCT = resources.files(__package__) / "catalogue"
DISK_PASSPHRASE = "disk-passphrase"
TYPE_KEYS = ("units", "monitoring", "exports", "leases", "boot_files", "params", "secrets",
             "restore", "directory", "grants", "command_accounts", "observability", "own_auth",
             "oidc_gate", "trusts_proxy", "tier", "accounts", "persons", "deliveries", "sso",
             "publish_defaults", "clients", "realm_ca", "infopipe_readers", "proxy",
             "resolver", "tls_front", "private_endpoints", "certificate", "agents", "entitlements",
             "client_endpoints", "user_text", "user_rights", "leaver")
CLASS_KEYS = ("kinds", "implies", "guests", "secrets", "grants", "command_accounts",
              "observability", "encrypted", "presence", "realm", "directory_client", "accounts",
              "kernel", "resolver", "entitlements", "shared_slots", "outbound")


# The service name in a call and in the principal `<name>@<host>`: a model slug may start
# with a digit, the approval tools' names may not.
AGENTS_NAME = re.compile(r"[a-z][a-z0-9-]*")


def _slots(c: Check, raw: Any, where: str, allowed: frozenset[str],
           placeable: bool = False) -> tuple[CatalogueSlot, ...]:
    """A `secrets` block: slots as the store's parse_slot reads them, plus the namespace and,
    where `placeable` (a class's), a host slot's `placed`."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where} secrets: a list of slots {{ns, key, kind, gate, ...}}")
        return ()
    out = []
    for n, entry in enumerate(raw):
        here = f"{where} secret {n}"
        if not isinstance(entry, dict) or entry.get("ns") not in allowed:
            c.add(f"{here}: ns is one of {', '.join(sorted(allowed))}")
            continue
        read_by = c.text(entry, "read_by", here, default=None)
        extra = ("ns", "read_by", "placed") if placeable else ("ns", "read_by")
        placed = entry.get("placed") if placeable else None
        if placed is not None and (not isinstance(placed, bool) or entry["ns"] != "host"):
            c.add(f"{here}: placed is true or false, on a host slot")
        body = {k: v for k, v in entry.items() if k not in extra}
        # A per-person key holds `{service}`; the store's grammar sees a slug in its place.
        slot = parse_slot({**body, "key": str(body.get("key", "")).replace("{service}", "x")},
                          here, c.problems)
        if slot is not None:
            if entry["ns"] == "person" and "{service}" not in str(body.get("key")):
                c.add(f"{here}: a person slot's key holds {{service}}, one slot per service")
            out.append(CatalogueSlot(entry["ns"], replace(slot, key=str(body["key"])), read_by,
                                     placed))
    keys = [(s.ns, s.slot.key) for s in out]
    for ns, key in sorted({k for k in keys if keys.count(k) > 1}):
        c.add(f"{where} secrets: {ns} slot {key} declared twice")
    return tuple(out)


def _restore(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    """How a provider's state is dumped and loaded back: what a service backup source reads.
    `restore_point: true` is a type whose load needs its software installed: its own role
    restores it, at one point of its tasks, and the backup role leaves the entry alone."""
    if raw is None:
        return None
    if not c.mapping(raw, f"{where} restore", ("dump",),
                     ("guard", "load", "directory", "restore_point")):
        return None
    return {k: c.flag(raw, k, f"{where} restore") if k in ("directory", "restore_point")
            else c.text(raw, k, f"{where} restore") or "" for k in raw}


def _service_types(c: Check, data: object, where: str) -> dict[str, ServiceType]:
    out: dict[str, ServiceType] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: expected a mapping of type name to type")
        return out
    for name, spec in data.items():
        here = f"{where} {name}"
        if not NAME.fullmatch(str(name)):
            c.add(f"{here}: not a valid type name")
            continue
        if not c.mapping(spec, here, ("description", "endpoints"), TYPE_KEYS):
            continue
        endpoints = []
        if not isinstance(spec["endpoints"], dict):
            c.add(f"{here}: endpoints is a mapping of endpoint name to {{port, proto}}")
            continue
        for ep_name, ep in spec["endpoints"].items():
            ep_here = f"{here} endpoint {ep_name}"
            if not NAME.fullmatch(str(ep_name)):
                c.add(f"{ep_here}: not a valid endpoint name")
            elif c.mapping(ep, ep_here, ("proto",), ("port", "icmp_types")):
                parsed = c.endpoint(ep, ep_here)
                if parsed:
                    endpoints.append(EndpointSpec(str(ep_name), *parsed,
                                                  c.icmp_types(ep, parsed[0], ep_here)))
        monitoring = spec.get("monitoring")
        if monitoring is not None:
            if c.mapping(monitoring, f"{here} monitoring", ("exporter", "endpoint", "path")):
                if monitoring["endpoint"] not in spec["endpoints"]:
                    c.add(f"{here} monitoring: endpoint {monitoring['endpoint']} is not one "
                          "of the type's endpoints")
            else:
                monitoring = None
        boot_files = spec.get("boot_files")
        if boot_files is not None and not (
                isinstance(boot_files, dict) and set(boot_files) <= FIRMWARE
                and all(isinstance(v, str) and v for v in boot_files.values())):
            c.add(f"{here}: boot_files is a mapping of firmware ({', '.join(sorted(FIRMWARE))}) "
                  "to a file name")
            boot_files = None
        units = c.names(spec, "units", here)
        agents = c.flag(spec, "agents", here)
        client_endpoints = c.names(spec, "client_endpoints", here) or None
        for ep_name in client_endpoints or ():
            if ep_name not in spec["endpoints"]:
                c.add(f"{here} client_endpoints: {ep_name} is not one of the type's endpoints")
        if agents and not AGENTS_NAME.fullmatch(str(name)):
            c.add(f"{here}: a type flagged agents is named on the wire: a letter, then "
                  "lowercase letters, digits or -")
        resolver = c.flag(spec, "resolver", here)
        if resolver and not {("udp", 53), ("tcp", 53)} <= {
                (e.proto, e.ports.first) for e in endpoints if e.ports is not None}:
            c.add(f"{here}: a type flagged resolver offers port 53 on udp and on tcp")
        params = parse_specs(c, spec.get("params"), here, role_only=True)
        out[str(name)] = ServiceType(
            name=str(name), description=str(spec["description"]), endpoints=tuple(endpoints),
            units=units, monitoring=monitoring,
            exports=c.text(spec, "exports", here, default=None, choices=SHARE_PROTOCOLS),
            leases=c.flag(spec, "leases", here), boot_files=boot_files, params=params,
            secrets=_slots(c, spec.get("secrets"), here, TYPE_SLOT_NS),
            restore=_restore(c, spec.get("restore"), here),
            directory=_directory(c, spec.get("directory"), here),
            grants=grants_of(c, spec.get("grants"), here, origin=here),
            command_accounts=command_accounts_of(c, spec.get("command_accounts"), here, here),
            accounts=accounts_of(c, spec.get("accounts"), here, origin=here),
            entitlements=catalogue_entitlements_of(c, spec.get("entitlements"), here, here),
            deliveries=deliveries_of(c, spec.get("deliveries"), here),
            observability=contribution_of(c, spec.get("observability"), here),
            persons=c.flag(spec, "persons", here),
            own_auth=c.flag(spec, "own_auth", here),
            oidc_gate=c.flag(spec, "oidc_gate", here),
            trusts_proxy=c.flag(spec, "trusts_proxy", here),
            tier=c.text(spec, "tier", here, default=None, choices=TYPE_TIERS),
            sso=_sso(c, spec.get("sso"), here),
            clients=_clients(c, spec.get("clients"), here),
            publish_defaults=_publish_defaults(c, spec.get("publish_defaults"), here),
            realm_ca=_realm_ca(c, spec.get("realm_ca"), here, units),
            infopipe_readers=c.names(spec, "infopipe_readers", here, pattern=LOGIN),
            proxy=c.flag(spec, "proxy", here),
            resolver=resolver,
            tls_front=c.flag(spec, "tls_front", here),
            private_endpoints=c.names(spec, "private_endpoints", here),
            certificate=_certificate(c, spec.get("certificate"), here), agents=agents,
            client_endpoints=client_endpoints,
            user_text=c.text(spec, "user_text", here, default=None),
            user_rights=_user_rights(c, spec.get("user_rights"), here, params),
            leaver=_leaver(c, spec, here))
    return out


# The blocks with which a provider keeps users of its own.
KEEPS_USERS = ("sso", "own_auth", "persons", "directory")


def _leaver(c: Check, spec: dict[str, Any], where: str) -> dict[str, str] | None:
    """`leaver`: how a leaver's access at a provider is found and ended. `{by, ask}`: a task
    file of the identity collection asks the provider, read-only, by the person's login or
    mail. `{do}`: nobody can ask it, and this is the step a hand does. A type that keeps
    users states one, so `fundament person status` never passes a holder over."""
    raw, here = spec.get("leaver"), f"{where} leaver"
    if raw is None:
        if keeps := [key for key in KEEPS_USERS if spec.get(key)]:
            c.add(f"{where}: keeps users ({', '.join(keeps)}) and does not say how a leaver's "
                  "access there is ended; add the line `leaver: {do: <the step a hand does>}`, "
                  "or `leaver: {by: login|mail, ask: <task file>}` where a task file of the "
                  f"product asks it ({', '.join(sorted(LEAVER_ASKS))})")
        return None
    if not isinstance(raw, dict) or set(raw) not in ({"do"}, {"by", "ask"}):
        c.add(f"{here}: either {{by: login|mail, ask: <task file>}} or {{do: <hand step>}}")
        return None
    if "do" in raw:
        do = c.text(raw, "do", here)
        return {"do": do} if do else None
    by = c.text(raw, "by", here, choices=REVOKE_BY)
    ask = c.text(raw, "ask", here, choices=LEAVER_ASKS)
    return {"by": by, "ask": ask} if by and ask else None


def _user_rights(c: Check, raw: Any, where: str, params: dict[str, ParamSpec]
                 ) -> dict[str, str]:
    """`user_rights: {<param>: <sentence>}`: a param of the type that names identity groups (a
    str or a list), and what a member may do, in the user guide's words."""
    here = f"{where} user_rights"
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        c.add(f"{here}: a mapping of param to the sentence a member reads")
        return {}
    out = {}
    for param, text in raw.items():
        spec = params.get(param)
        if spec is None or spec.type not in ("str", "list"):
            c.add(f"{here}: {param} is no str or list param of the type")
        elif not isinstance(text, str) or not text.strip():
            c.add(f"{here}: {param} needs a sentence")
        else:
            out[str(param)] = text
    return out


# A unit a type restarts: a site catalogue may declare types, and the name reaches a
# systemd call on the host.
UNIT = re.compile(r"[A-Za-z0-9@._-]+\.(service|socket|timer)")


def _realm_ca(c: Check, raw: Any, where: str, units: tuple[str, ...]
              ) -> tuple[str, ...] | None:
    """`realm_ca: {restart: [unit]}`: a provider trusts the realm CA (ca_trust) and these
    units, each one of the type's own `units`, restart when the trust changes: ca_trust
    restarts by name, and a unit the type does not run (systemd-poweroff.service is listed
    too) is no restart of the type's."""
    if raw is None:
        return None
    here = f"{where} realm_ca"
    if not c.mapping(raw, here, ("restart",)):
        return None
    restart = c.names(raw, "restart", here, pattern=UNIT)
    foreign = [u for u in restart if u not in units]
    if foreign:
        c.add(f"{here}: restart {', '.join(foreign)} is not among the type's units "
              f"({', '.join(units) or 'none'})")
        return None
    return restart


def _certificate(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    """`certificate: {key, chain, reload}`: where a provider's server reads its key and its
    certificate chain, and the units reloaded when they change (cert_receive)."""
    here = f"{where} certificate"
    if raw is None or not c.mapping(raw, here, ("key", "chain", "reload")):
        return None
    paths = {k: c.text(raw, k, here) or "" for k in ("key", "chain")}
    for key, path in paths.items():
        if not path.startswith("/") or any(ch < " " for ch in path):
            c.add(f"{here}: {key} {path!r} is not an absolute path")
    return {**paths, "reload": c.names(raw, "reload", here, pattern=UNIT)}


def _directory(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    """`directory: {users, groups, roles?}`: the user and group containers under the base
    DN, and the role scaffolds a bind account's `rbac_role` names."""
    here = f"{where} directory"
    if raw is None or not c.mapping(raw, here, ("users", "groups"), ("roles",)):
        return None
    out: dict[str, Any] = {k: c.text(raw, k, here) or "" for k in ("users", "groups")}
    out["roles"] = c.names(raw, "roles", here, pattern=NAME)
    return out


def _clients(c: Check, raw: Any, where: str) -> dict[str, tuple[str, ...]] | None:
    """`clients: {reserved, service_account_roles}`: the IdP engine's built-in client ids
    and the roles an sso service account may hold."""
    here = f"{where} clients"
    if raw is None or not c.mapping(raw, here, ("reserved", "service_account_roles")):
        return None
    return {k: c.names(raw, k, here) for k in ("reserved", "service_account_roles")}


SSO_KEYS = ("logout_return", "groups", "group_params", "public", "service_account",
            "wildcard_redirect", "session_revoke",
            # google-sso: where the type receives the answer through its google provider
            "google_callback",
            # step-ca: a native client answers on the person's own loopback, no publication
            "loopback",
            # the type's program speaks the product's IdP alone: no external issuer
            "own_idp_only")


def _sso(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    """`sso`: how a provider of the type is an OIDC client of the IdP (K7)."""
    if raw is None:
        return None
    here = f"{where} sso"
    if not c.mapping(raw, here, ("protocol", "callback", "backchannel_logout"), SSO_KEYS):
        return None
    c.text(raw, "protocol", here, choices={"oidc"})
    callback = c.text(raw, "callback", here) or ""
    google_callback = c.text(raw, "google_callback", here, default=None)
    for path in (callback, google_callback or "/"):
        if path and not path.startswith("/"):
            c.add(f"{here}: callback {path} is a path")
    backchannel = c.flag(raw, "backchannel_logout", here)
    revoke = raw.get("session_revoke")
    if revoke is not None:
        if c.mapping(revoke, f"{here} session_revoke", ("by",)):
            revoke = {"by": c.text(revoke, "by", f"{here} session_revoke", choices=REVOKE_BY)}
        else:
            revoke = None
    if (revoke is None) != backchannel:
        # The offboard ends a person's sessions by one of the two (K7).
        c.add(f"{here}: session_revoke {{by: mail|login}} is stated exactly where "
              "backchannel_logout is false")
    account = raw.get("service_account")
    if account is not None:
        account = ({"roles": c.names(account, "roles", f"{here} service_account")}
                   if c.mapping(account, f"{here} service_account", ("roles",)) else None)
        if c.flag(raw, "public", here):  # a service account authenticates with a secret
            c.add(f"{here}: a service_account needs a confidential client; drop public")
    return {"protocol": "oidc", "callback": callback, "google_callback": google_callback,
            "logout_return": c.text(raw, "logout_return", here, default=None),
            "groups": c.flag(raw, "groups", here),
            "group_params": c.names(raw, "group_params", here),
            "public": c.flag(raw, "public", here), "service_account": account,
            "wildcard_redirect": c.flag(raw, "wildcard_redirect", here),
            "loopback": c.text(raw, "loopback", here, default=None),
            "own_idp_only": c.flag(raw, "own_idp_only", here),
            "backchannel_logout": backchannel, "session_revoke": revoke}


def _publish_defaults(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    """What every publication of the type gets unless the publication says otherwise."""
    if raw is None:
        return None
    here = f"{where} publish_defaults"
    if not c.mapping(raw, here, (), ("locations", "rate_limit", "root_redirect",
                                      "listen_only")):
        return None
    locations = []
    for n, loc in enumerate(raw.get("locations") or []):
        if c.mapping(loc, f"{here} location {n}", ("path", "return")):
            locations.append(dict(loc))
    rate = raw.get("rate_limit")
    if rate is not None:
        if c.mapping(rate, f"{here} rate_limit", ("paths", "class")):
            rate = {"paths": c.names(rate, "paths", f"{here} rate_limit"),
                    "class": c.text(rate, "class", f"{here} rate_limit",
                                    choices=RATE_CLASSES)}
        else:
            rate = None
    return {"locations": tuple(locations), "rate_limit": rate,
            "root_redirect": c.text(raw, "root_redirect", here, default=None),
            "listen_only": c.names(raw, "listen_only", here)}


def _classes(c: Check, data: object, where: str) -> dict[str, HostClass]:
    out: dict[str, HostClass] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: expected a mapping of class name to class")
        return out
    for name, spec in data.items():
        here = f"{where} {name}"
        if not NAME.fullmatch(str(name)):
            c.add(f"{here}: not a valid class name")
            continue
        if not c.mapping(spec, here, ("description",), ("profiles", *CLASS_KEYS)):
            continue
        kinds = c.names(spec, "kinds", here) if "kinds" in spec else None
        for kind in kinds or ():
            if kind not in HOST_KINDS:
                c.add(f"{here}: kind {kind} is not one of {', '.join(sorted(HOST_KINDS))}")
        raw_profiles = spec.get("profiles")
        by_family = raw_profiles if isinstance(raw_profiles, dict) else {}
        out[str(name)] = HostClass(
            name=str(name), description=str(spec["description"]), kinds=kinds,
            implies=c.names(spec, "implies", here), guests=c.flag(spec, "guests", here),
            profiles=() if by_family else c.names(spec, "profiles", here, pattern=NAME),
            os_profiles={str(family): c.names(by_family, family, f"{here} profiles", pattern=NAME)
                         for family in by_family},
            secrets=_slots(c, spec.get("secrets"), here, CLASS_SLOT_NS, placeable=True),
            grants=grants_of(c, spec.get("grants"), here, origin=here),
            command_accounts=command_accounts_of(c, spec.get("command_accounts"), here, here),
            accounts=accounts_of(c, spec.get("accounts"), here, origin=here),
            entitlements=catalogue_entitlements_of(c, spec.get("entitlements"), here, here),
            observability=contribution_of(c, spec.get("observability"), here),
            encrypted=c.flag(spec, "encrypted", here),
            presence=c.text(spec, "presence", here, default=None, choices=PRESENCE),
            realm=c.flag(spec, "realm", here),
            directory_client=c.text(spec, "directory_client", here, default=None,
                                    choices=(NO_CLIENT,)),
            shared_slots=_class_pointers(c, spec, here),
            kernel=kernel_block(c, spec.get("kernel"), here, ("flavour", "cmdline")),
            resolver=c.text(spec, "resolver", here, default=None, pattern=NAME),
            outbound=c.text(spec, "outbound", here, default=None, choices=OUTBOUND))
    return out


def _class_pointers(c: Check, spec: dict, where: str) -> dict[str, str]:
    """A class's `shared_slots`: slot key -> a `site/` ref, as site.yml states them for
    every host."""
    out: dict[str, str] = {}
    for key, ref in table(c, spec, "shared_slots", where):
        here = f"{where} shared_slots {key}"
        try:
            parse_ref(f"site/{key}")
            owner = parse_ref(ref)
        except RefError as exc:
            c.add(f"{here}: {exc}")
            continue
        if owner.namespace != SITE:
            c.add(f"{here}: {owner} is no site/ ref; a class shares a value of the site")
            continue
        out[str(key)] = owner
    return out


HARDWARE_KEYS = ("bmc", "memory", "memory_reserve", "cores", "wol", "consoles", "bios",
                 "params", "cpu", "gpu", "modules", "kernel", "onboard_nics")


def _onboard_nics(c: Check, raw: Any, where: str) -> tuple[OnboardNic, ...]:
    """intake: `onboard_nics: [{offset, name, description?, uplink?}]`, each offset and name
    once, at most one uplink."""
    if raw is None:
        return ()
    here = f"{where} onboard_nics"
    if not isinstance(raw, list):
        c.add(f"{here}: a list of {{offset, name, description?, uplink?}}")
        return ()
    out: list[OnboardNic] = []
    for entry in raw:
        if not c.mapping(entry, here, ("offset", "name"), ("description", "uplink")):
            continue
        offset = entry["offset"]
        if not isinstance(offset, int) or isinstance(offset, bool) or offset == 0:
            c.add(f"{here}: offset {offset!r} is a non-zero integer, the port's MAC minus "
                  "the BMC's")
            continue
        name = c.text(entry, "name", here, pattern=NAME)
        if name is None:
            continue
        description = c.text(entry, "description", here, default=None)
        out.append(OnboardNic(offset, name, description, c.flag(entry, "uplink", here)))
    for what, values in (("offset", [n.offset for n in out]), ("name", [n.name for n in out])):
        if len(set(values)) != len(values):
            c.add(f"{here}: an {what} appears twice")
    if sum(n.uplink for n in out) > 1:
        c.add(f"{here}: more than one uplink")
    return tuple(out)


def _hardware(c: Check, name: str, data: Any) -> HardwareProfile | None:
    where = f"hardware {name}"
    if not NAME.fullmatch(name):
        c.add(f"{where}: not a valid profile name")
        return None
    if not c.mapping(data, where, ("manufacturer", "model", "description", "firmware", "tpm"),
                     HARDWARE_KEYS):
        return None
    bmc = data.get("bmc")
    if bmc is not None:
        if c.mapping(bmc, f"{where} bmc", ("protocol",), ("sensors", "serial_field")):
            # PSU telemetry worth loading the BMC's sensor modules for; off by default.
            # intake: serial_field, the path under a Chassis's Oem block where the vendor
            # reports the board's serial (`<key>/<field>`).
            bmc = {"protocol": str(bmc["protocol"]),
                   "sensors": c.flag(bmc, "sensors", f"{where} bmc"),
                   "serial_field": c.text(bmc, "serial_field", f"{where} bmc", default=None)}
        else:
            bmc = None
    gpu = data.get("gpu")
    if gpu is not None:
        gpu = ({k: c.text(gpu, k, f"{where} gpu") or "" for k in ("vendor", "driver")}
               if c.mapping(gpu, f"{where} gpu", ("vendor", "driver")) else None)
    bios = data.get("bios")
    if bios is not None and not c.mapping(bios, f"{where} bios", (), tuple(sorted(BIOS_KEYS))):
        bios = None
    memory = c.integer(data, "memory", where, default=None, low=1)
    reserve = c.integer(data, "memory_reserve", where, default=None, low=0)
    if memory is None and reserve is not None:
        c.add(f"{where}: memory_reserve without memory; declare both or neither")
    elif memory is not None and reserve is not None and reserve >= memory:
        c.add(f"{where}: memory_reserve {reserve} is not below memory {memory}")
    elif memory is not None and reserve is None:
        reserve = memory_reserve_default(memory)  # The budget has an answer
    return HardwareProfile(
        name=name, manufacturer=c.text(data, "manufacturer", where) or "",
        model=c.text(data, "model", where) or "", description=str(data["description"]),
        firmware=c.text(data, "firmware", where, choices=FIRMWARE),
        tpm=c.flag(data, "tpm", where), bmc=bmc,
        memory=memory, memory_reserve=reserve,
        cores=c.integer(data, "cores", where, default=None, low=1),
        wol=c.flag(data, "wol", where), consoles=c.names(data, "consoles", where),
        bios=dict(bios or {}), params=data.get("params") or {},
        cpu=c.text(data, "cpu", where, default=None, pattern=NAME), gpu=gpu,
        modules=c.names(data, "modules", where),
        kernel=kernel_block(c, data.get("kernel"), where, ("cmdline",)),
        onboard_nics=_onboard_nics(c, data.get("onboard_nics"), where))


def _cpus(c: Check, data: Any) -> dict[str, Cpu]:
    out: dict[str, Cpu] = {}
    if not isinstance(data, dict):
        c.add("cpus.yml: a mapping of cpu name to {model, cores, base_mhz, params?}")
        return out
    for name, spec in data.items():
        where = f"cpu {name}"
        if not NAME.fullmatch(str(name)) or not c.mapping(
                spec, where, ("model", "cores", "base_mhz"), ("params", "kernel")):
            if not NAME.fullmatch(str(name)):
                c.add(f"{where}: not a valid cpu name")
            continue
        out[str(name)] = Cpu(str(name), c.text(spec, "model", where) or "",
                             c.integer(spec, "cores", where, low=1) or 0,
                             c.integer(spec, "base_mhz", where, low=1) or 0,
                             spec.get("params") or {},
                             kernel_block(c, spec.get("kernel"), where,
                                          ("isolated_cpus", "cmdline")))
    return out


ROW_KEYS = ("tags", "when", "after", "why", "bind", "os", "action")
# A binding's name is the rest of a Python function name bind_<name>, like a role's.
BINDING = re.compile(r"[a-z][a-z0-9_]*")


def _profiles(c: Check, data: Any, product: bool
              ) -> tuple[tuple[str, ...], dict, dict, dict[str, str]]:
    """profiles.yml: (phases, profile -> rows, class -> values, profile -> description) of one
    layer. A profile is `{description, rows}`; a site's may omit the description, or be its
    rows alone."""
    where = "profiles.yml"
    if not c.mapping(data, where, (), ("phases", "profiles", "classes")):
        return (), {}, {}, {}
    phases: tuple[str, ...] = ()
    if product:
        phases = c.names(data, "phases", where)
        if phases != PHASES:
            c.add(f"{where}: phases are the product's, in order: {', '.join(PHASES)}")
    elif "phases" in data:
        c.add(f"{where}: phases are the product's; a site adds profiles only")
    profiles: dict[str, tuple[ProfileRow, ...]] = {}
    descriptions: dict[str, str] = {}
    position = 0
    for name, rows in (data.get("profiles") or {}).items():
        here = f"profile {name}"
        if not NAME.fullmatch(str(name)):
            c.add(f"{here}: not a valid profile name")
            continue
        if isinstance(rows, dict) or product:
            # The reference lists every product profile by what it is for.
            if not c.mapping(rows, here, ("description", "rows") if product else ("rows",),
                             ("description",)):
                continue
            text = c.text(rows, "description", here, default=None)
            if text:
                descriptions[str(name)] = text
            rows = rows["rows"]
        if not isinstance(rows, list):
            c.add(f"{here}: a list of rows {{role, phase, tags?, when?, after?, why?, bind?}}")
            continue
        out = []
        for n, row in enumerate(rows):
            at = f"{here} row {n}"
            if not c.mapping(row, at, ("role", "phase"), ROW_KEYS):
                continue
            after = c.names(row, "after", at, pattern=ROLE)
            why = c.text(row, "why", at, default=None)
            tags = c.names(row, "tags", at, pattern=NAME)
            for tag in tags:
                if tag in ANSIBLE_TAGS:
                    c.add(f"{at}: tag {tag} is one of Ansible's special tags "
                          f"({', '.join(ANSIBLE_TAGS)}), which change what a run selects")
            # One binding as text, or a list of them.
            if isinstance(row.get("bind"), str):
                bind = (c.text(row, "bind", at, pattern=BINDING) or "",)
            else:
                bind = c.names(row, "bind", at, pattern=BINDING)
            if bool(after) != (why is not None):
                c.add(f"{at}: after names the roles it follows and why the reason, both or "
                      "neither")
            out.append(ProfileRow(
                profile=str(name), role=c.text(row, "role", at, pattern=ROLE) or "",
                phase=c.text(row, "phase", at) or "",
                tags=tuple(t for t in tags if t not in ANSIBLE_TAGS),
                when=c.text(row, "when", at, default=None),
                after=after, why=why, bind=tuple(b for b in bind if b),
                position=position, os=c.names(row, "os", at, pattern=NAME),
                action=c.flag(row, "action", at)))
            position += 1
        profiles[str(name)] = tuple(out)
    classes: dict[str, dict[str, Any]] = {}
    for cls, spec in (data.get("classes") or {}).items():
        if c.mapping(spec, f"{where} class {cls}", ("params",)):
            classes[str(cls)] = spec["params"] if isinstance(spec["params"], dict) else {}
            if not isinstance(spec["params"], dict):
                c.add(f"{where} class {cls}: params is a mapping of <role>.<option> to value")
    return phases, profiles, classes, descriptions


def _roles(c: Check, data: Any, where: str) -> dict[str, RoleSpec]:
    """roles.yml: role -> {params, bound?, secrets?, unstated?}, in the declaration form."""
    out: dict[str, RoleSpec] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: a mapping of role name to {{params, bound?, secrets?, unstated?}}")
        return out
    for name, spec in data.items():
        here = f"{where} role {name}"
        if not isinstance(name, str) or not ROLE.fullmatch(name):
            c.add(f"{here}: not a collection role name <namespace>.<collection>.<role>")
            continue
        if not c.mapping(spec, here, ("params",), ("bound", "secrets", "unstated")):
            continue
        params = parse_specs(c, spec["params"], here)
        for option in params:
            problem = rolespecs.option_problem(str(name), option)
            if problem is not None:
                c.add(problem)
        bound = c.names(spec, "bound", here)
        for option in bound:
            if option not in params:
                c.add(f"{here}: bound names {option}, which the role does not declare")
        out[str(name)] = RoleSpec(str(name), params, frozenset(bound),
                                  secrets=dict(spec.get("secrets") or {}),
                                  unstated=dict(spec.get("unstated") or {}))
    return out


def source_checkout() -> Path | None:
    """The repository the package runs from, when it runs from a source checkout: the
    package sits at python/model/src/fundament_model beside collections/."""
    package = Path(__file__).resolve().parent
    root = package.parents[3] if len(package.parents) > 3 else None
    if root is not None and (root / "collections" / "ansible_collections").is_dir() and (
            root / "python" / "model" / "src" / "fundament_model") == package:
        return root
    return None


def _product_roles(c: Check, root: Path | Traversable) -> Any:
    """The product's role declarations. In a source checkout `collections/` is the source
    and the file is never read, so an argument spec edited without a rebuild is never
    loaded stale; an installed package reads the roles.yml its build checked. The surface check
    over the role files is the build's and the landing's (`make catalogue/roles`,
    test_the_product_passes_the_check), not every cold start's: it lexes every task file, about
    two seconds that each `ansible-playbook` process of a test run paid again."""
    checkout = source_checkout()
    if checkout is not None:
        try:
            return rolespecs.read_roles(checkout / "collections", skip_vendored=True)
        except ModelError as exc:
            c.problems += exc.problems
            return None
    path = root / ROLES_FILE
    if not path.is_file():
        c.add(f"catalogue {root}: no roles.yml in the installed package; install the "
              "fundament-model wheel `make wheels` builds")
        return None
    return read_yaml(path)


def _site_role_specs(c: Check, collections: Path) -> Any:
    """A site's role declarations, argument specs alone: the surface and the tree check read
    site-written code and belong to the runner (`site_roles`, decision 43's reason)."""
    if not collections.is_dir():
        return None
    try:
        return rolespecs.read_roles(collections)
    except ModelError as exc:
        c.problems += exc.problems
        return None


TYPES_FILE, CLASSES_FILE, HARDWARE_DIR = "service-types.yml", "classes.yml", "hardware"
ROLES_FILE, PROFILES_FILE, CPUS_FILE = "roles.yml", "profiles.yml", "cpus.yml"
OS_FILE = "os.yml"
# The files a catalogue layer reads.
CATALOGUE_FILES = (TYPES_FILE, CLASSES_FILE, ROLES_FILE, PROFILES_FILE, CPUS_FILE, OS_FILE)
# A site writes these and the controller renders them in the gate's message: no brace, percent
# or hash, so no Jinja whatever a later reader does. `distributions` fits all of Ansible's names.
OS_DISTRIBUTION = re.compile(r"[A-Za-z0-9][A-Za-z0-9 !_./+-]*")
OS_RELEASE = re.compile(r"[A-Za-z0-9._-]+")


def _os(c: Check, data: Any, product: bool
        ) -> tuple[dict[str, OsFamily], dict[str, OsDefinition]]:
    """os.yml of one layer. A product family states its collection, if any; a site's family
    never does, and may say `like` and `also_runs`. `_merge` and `_validate` do the rest."""
    families: dict[str, OsFamily] = {}
    definitions: dict[str, OsDefinition] = {}
    if not c.mapping(data, OS_FILE, (), ("families", "definitions")):
        return families, definitions
    for name, raw in table(c, data, "families", OS_FILE):
        where = f"{OS_FILE} family {name}"
        keys = ((("distributions",), ("collection",)) if product
                else ((), ("distributions", "like", "also_runs")))
        if named(c, name, where) and c.mapping(raw, where, *keys):
            families[name] = OsFamily(
                name=name, collection=c.text(raw, "collection", where, default=None),
                distributions=c.names(raw, "distributions", where, pattern=OS_DISTRIBUTION),
                like=c.text(raw, "like", where, default=None, pattern=NAME),
                also_runs=c.names(raw, "also_runs", where, pattern=ROLE))
    for name, raw in table(c, data, "definitions", OS_FILE):
        where = f"{OS_FILE} definition {name}"
        if not OS_KEY.fullmatch(str(name)):
            c.add(f"{where}: not a valid key")
        elif c.mapping(raw, where, ("family", "release"), ("variant", "ike_ml_kem")):
            definitions[name] = OsDefinition(
                name=name, family=c.text(raw, "family", where, pattern=NAME) or "",
                release=c.text(raw, "release", where, pattern=OS_RELEASE) or "",
                variant=c.text(raw, "variant", where, default=None, pattern=NAME),
                ike_ml_kem=c.flag(raw, "ike_ml_kem", where))
    return families, definitions


def _layer(c: Check, root: Path | Traversable, required: bool,
           roles_dir: Path | None = None) -> Catalogue:
    """One catalogue directory as it stands, before merging; a site layer's roles come from
    `roles_dir`, by default the `collections/` beside the catalogue."""
    def data(rel: str) -> Any:
        path = root / rel
        if not path.is_file():
            if required:
                c.add(f"catalogue {root}: no {rel}")
            return None
        return read_yaml(path)

    types = data(TYPES_FILE)
    classes = data(CLASSES_FILE)
    if required:
        roles = _product_roles(c, root)
    else:
        roles = _site_role_specs(c, roles_dir if roles_dir is not None
                                 else Path(str(root)).parent / COLLECTIONS)
    cpus = data(CPUS_FILE) if (root / CPUS_FILE).is_file() else None
    table = data(PROFILES_FILE)
    phases, profiles, class_values, descriptions = (
        _profiles(c, table, required) if table is not None else ((), {}, {}, {}))
    os_data = data(OS_FILE)
    families, definitions = _os(c, os_data, required) if os_data is not None else ({}, {})
    hardware = {}
    folder = root / HARDWARE_DIR
    if folder.is_dir():
        for path in sorted(folder.iterdir(), key=lambda p: p.name):
            if path.name.endswith(".yml"):
                profile = _hardware(c, path.name[:-len(".yml")], read_yaml(path))
                if profile is not None:
                    hardware[profile.name] = profile
    return Catalogue(
        service_types=_service_types(c, types, "service type") if types is not None else {},
        classes=_classes(c, classes, "class") if classes is not None else {},
        hardware=hardware, roles=_roles(c, roles, "roles.yml") if roles is not None else {},
        cpus=_cpus(c, cpus) if cpus is not None else {}, phases=phases, profiles=profiles,
        profile_descriptions=descriptions, class_params=class_values if required else {},
        site_class_params={} if required else class_values,
        os_families=families, os_definitions=definitions)


def _validate(c: Check, cat: Catalogue) -> None:
    for cls in cat.classes.values():
        if cls.encrypted and not any(
                s.ns == "host" and s.slot.key == DISK_PASSPHRASE and s.slot.generator == "password"
                for s in cls.secrets):
            # One passphrase per host (decision 26); shared_slots may make it fleet-wide.
            c.add(f"class {cls.name}: encrypted, so it declares the host slot "
                  f"{DISK_PASSPHRASE} with generator password")
        for implied in cls.implies:
            if implied not in cat.classes:
                c.add(f"class {cls.name}: implies {implied}, which is no class")
    models: dict[tuple[str, str, str | None], str] = {}
    for profile in cat.hardware.values():
        # manufacturer + model + CPU is what a BMC reports and adopt matches on: a board ships
        # in CPU variants, and the CPU row is what tells them apart.
        other = models.setdefault((profile.manufacturer, profile.model, profile.cpu),
                                  profile.name)
        if other != profile.name:
            with_cpu = f" with cpu {profile.cpu}" if profile.cpu else " without a cpu"
            c.add(f"hardware {profile.name}: {profile.manufacturer} {profile.model}{with_cpu} "
                  f"is hardware {other}'s already")
        role_values(c, cat.roles, profile.params, f"hardware {profile.name}")
    owners: dict[str, str] = {}
    for role in cat.roles.values():
        if role.secrets and not role.site:
            c.add(f"role {role.name}: secrets is a site role's; a product role's slot reaches it "
                  "through its binding")
        for option in role.params:
            # A host variable carries the option's name: two roles may not share one.
            other = owners.setdefault(option, role.name)
            if other != role.name:
                c.add(f"role {role.name}: option {option} is role {other}'s already")
    for cpu in cat.cpus.values():
        role_values(c, cat.roles, cpu.params, f"cpu {cpu.name}")
    for profile in cat.hardware.values():
        if profile.cpu is not None and profile.cpu not in cat.cpus:
            c.add(f"hardware {profile.name}: cpu {profile.cpu} is no row of cpus.yml")
    entries = [(f"service type {n}", t) for n, t in cat.service_types.items()]
    entries += [(f"class {n}", k) for n, k in cat.classes.items()]
    contributed: dict[str, str] = {}
    for entry, spec in entries:
        for name in spec.entitlements:  # its group, ent-<name>, is one per name
            other = contributed.setdefault(name, entry)
            if other != entry:
                c.add(f"entitlement {name}: contributed by {other} and {entry}")
            anchor = spec.entitlements[name].at
            rows = [r for table in cat.profiles.values() for r in table if r.role == anchor]
            if anchor is not None and (not rows or any(r.when == "group_limits" for r in rows)):
                c.add(f"entitlement {name}: at {anchor} is no profile row, or one the "
                      "entitlements' own predicate selects")
    _validate_table(c, cat)
    _validate_os(c, cat)


def _validate_os(c: Check, cat: Catalogue) -> None:
    """The merged table: what a family names exists and says what it claims to."""
    families = cat.os_families
    managed = cat.classes.get(MANAGED)
    rows = [r for table_rows in cat.profiles.values() for r in table_rows]
    for family in families.values():
        where = f"{OS_FILE} family {family.name}"
        if family.like is not None:
            target = families.get(family.like)
            if target is None or target.site or target.collection is None:
                c.add(f"{where}: like {family.like} is no product family with a collection; "
                      "without like the family gets what the site's classes name")
        if family.collection is not None and managed is not None and (
                family.name not in managed.os_profiles):
            c.add(f"{where}: no base profile: class {MANAGED} has no key for it")
        for role in family.also_runs:
            mine = [r for r in rows if r.role == role]
            if role not in cat.roles:
                c.add(f"{where}: also_runs {role}: no such role in the catalogue")
            elif not any(r.os and family.name not in r.os and family.like not in r.os
                         for r in mine):
                c.add(f"{where}: also_runs {role}: no row of it excludes the family; delete "
                      "the entry")
    stated: dict[tuple[str, str, str | None], str] = {}
    for definition in cat.os_definitions.values():
        where = f"{OS_FILE} definition {definition.name}"
        if definition.family not in families:
            c.add(f"{where}: family {definition.family} is in no os.yml")
        triple = (definition.family, definition.release, definition.variant)
        other = stated.setdefault(triple, definition.name)
        if other != definition.name:
            c.add(f"{where}: states what {other} states; delete what the product now ships")


def row_key(cat: Catalogue, row: ProfileRow) -> tuple[int, int]:
    """Where a row sorts: its phase, then its place in the merged table."""
    return (cat.phases.index(row.phase) if row.phase in cat.phases else len(cat.phases),
            row.position)


def _validate_table(c: Check, cat: Catalogue) -> None:
    """Rows name known roles, phases, predicates and bindings; every `after` holds in the
    sort on any host; classes name profiles that exist; class values fit their roles."""
    # The predicates' one home is profile_table, which reads this module's row order.
    from .profile_table import PREDICATES as predicates

    rows = [r for table in cat.profiles.values() for r in table]
    by_role: dict[str, list[ProfileRow]] = {}
    for row in rows:
        by_role.setdefault(row.role, []).append(row)
    for role, mine in by_role.items():
        # One writer per bound option: every row of a role names the same binding, and a
        # role with bound options names one (design note base-roles 1.1).
        binds = {r.bind for r in mine}
        spec = cat.roles.get(role)
        if len(binds) > 1:
            c.add(f"role {role}: its rows name different bindings "
                  f"({'; '.join(sorted(' '.join(b) or 'none' for b in binds))}); one role, "
                  "one bind list")
        elif spec is not None and spec.bound and binds == {()}:
            c.add(f"role {role}: declares bound options ({', '.join(sorted(spec.bound))}) "
                  "and no row names a binding")
    for row in rows:
        at = f"profile {row.profile} role {row.role}"
        if row.role not in cat.roles:
            c.add(f"{at}: no role {row.role} in the catalogue")
        if row.role in RUNNER_ROLES:
            c.add(f"{at}: the runner alone starts {row.role}; no profile names it")
        if row.phase not in cat.phases:
            c.add(f"{at}: phase {row.phase} is not one of {', '.join(cat.phases)}")
        if row.when is not None and row.when not in predicates:
            c.add(f"{at}: when {row.when} is not one of {', '.join(sorted(predicates))}")
        for name in row.bind:
            if not callable(getattr(bindings, f"bind_{name}", None)):
                c.add(f"{at}: bind {name}: no binding bind_{name} in fundament_model.bindings")
        for before in row.after:
            if before not in cat.roles:
                c.add(f"{at}: after {before}: no such role in the catalogue")
                continue
            # A host may get either role from any row that names it, and a role runs at its
            # earliest row: every row of `before` must sort ahead of every row of this role.
            if before == row.role or (before in by_role and max(
                    row_key(cat, r) for r in by_role[before]) >= min(
                    row_key(cat, r) for r in by_role[row.role])):
                c.add(f"{at}: after {before} ({row.why}), but the phases and table order run "
                      f"{before} later; move one of the rows")
        for word in row.os:
            if word not in cat.os_families:
                c.add(f"{at}: os {word} is no family of os.yml")
    for cls in cat.classes.values():
        for profile in (*cls.profiles, *(p for ps in cls.os_profiles.values() for p in ps)):
            if profile not in cat.profiles:
                c.add(f"class {cls.name}: profile {profile} is in no profiles.yml")
        for word in cls.os_profiles:
            if word not in cat.os_families:
                c.add(f"class {cls.name}: profiles: {word} is no family of os.yml")
        if cls.os_profiles and MANAGED not in expand_classes(cat, (cls.name,)):
            c.add(f"class {cls.name}: profiles by family on a class that does not imply "
                  f"{MANAGED}: the mapping can never apply, no other host states an OS it reads")
    for level, layer in (("product", cat.class_params), ("site", cat.site_class_params)):
        for cls, values in layer.items():
            where = f"profiles.yml {level} class {cls}"
            if cls not in cat.classes:
                c.add(f"{where}: no class {cls}")
            role_values(c, cat.roles, values, where)


def _merge(c: Check, base: Catalogue, layer: Catalogue, where: str) -> Catalogue:
    for kind, attr in (("service type", "service_types"), ("class", "classes"),
                       ("hardware", "hardware"), ("role", "roles"), ("cpu", "cpus"),
                       ("profile", "profiles")):
        for name in sorted(set(getattr(layer, attr)) & set(getattr(base, attr))):
            c.add(f"{where}: {kind} {name} is a product row; a site adds rows under its own "
                  "names and never redefines one")
    other_layer = "another site layer"
    offset = sum(len(rows) for rows in base.profiles.values())
    profiles = {name: tuple(replace(r, position=r.position + offset) for r in rows)
                for name, rows in layer.profiles.items()}
    site_values = {cls: dict(values) for cls, values in base.site_class_params.items()}
    for cls, values in layer.site_class_params.items():
        for key in sorted(set(site_values.get(cls, {})) & set(values)):
            c.add(f"{where}: class {cls} value {key} is set by another site layer already")
        site_values.setdefault(cls, {}).update(values)
    families = dict(base.os_families)
    for name, family in layer.os_families.items():
        other = families.get(name)
        if other is None:
            if not family.distributions:
                c.add(f"{where}: os family {name}: missing distributions, what a host of it "
                      "may report")
            families[name] = replace(family, site=True)
        elif other.site or other.also_runs:
            c.add(f"{where}: os family {name} is stated by {other_layer} already")
        elif family.like is not None or family.distributions:
            c.add(f"{where}: os family {name} is the product's; a site adds also_runs here, "
                  "and definitions beside it")
        else:
            families[name] = replace(other, also_runs=family.also_runs)
    definitions = dict(base.os_definitions)
    for name, definition in layer.os_definitions.items():
        other = definitions.get(name)
        if other is not None:
            c.add(f"{where}: os definition {name} is stated by {other_layer} already"
                  if other.site else
                  f"{where}: os definition {name} is a product row; delete what the product "
                  "now ships")
        definitions[name] = replace(definition, site=True)
    return replace(base, service_types={**base.service_types, **layer.service_types},
                   classes={**base.classes,
                            **{n: replace(k, site=True) for n, k in layer.classes.items()}},
                   hardware={**base.hardware, **layer.hardware},
                   roles={**base.roles,
                          **{n: replace(r, site=True) for n, r in layer.roles.items()}},
                   cpus={**base.cpus, **layer.cpus},
                   profiles={**base.profiles, **profiles},
                   profile_descriptions={**base.profile_descriptions,
                                         **layer.profile_descriptions},
                   site_class_params=site_values,
                   os_families=families, os_definitions=definitions)


@cache
def product_catalogue() -> Catalogue:
    """The product's own catalogue, shipped in this package."""
    c = Check()
    cat = _layer(c, PRODUCT, required=True)
    _validate(c, cat)
    if c.problems:
        raise ModelError(c.problems)
    return cat


def extend(base: Catalogue, *dirs: Path | str, roles: Path | None = None) -> Catalogue:
    """`base` with each site catalogue directory merged on top, in order; `roles` is the
    directory the site's roles are read from (`loader.site_roles_root`), by default the
    `collections/` beside each catalogue."""
    c = Check()
    out = base
    for directory in dirs:
        root = Path(directory)
        if root.is_dir():
            if (root / ROLES_FILE).is_file():
                c.add(f"site catalogue {root}: {ROLES_FILE}: a site's role declarations are "
                      f"read from its {COLLECTIONS}/ (or site_roles) at load; remove the file")
            layer = _layer(c, root, required=False, roles_dir=roles)
            for role in layer.roles.values():  # a default lands as a host variable too
                for option, spec in role.params.items():
                    lookup_problem(c, spec_defaults(spec),
                                   f"site catalogue {root} role {role.name} {option} default")
            _site_rules(c, out, layer, root)
            out = _merge(c, out, layer, f"site catalogue {root}")
    if c.problems:
        raise ModelError(c.problems)
    _validate(c, out)
    if c.problems:
        raise ModelError(c.problems)
    return out


# Besides the namespaces of the product's roles: Ansible's own, and the rest of what a release
# may ship (community.proxmox, freeipa.ansible_freeipa; `legacy` as in ansible.legacy), current
# roles or not.
RESERVED_NAMESPACES = frozenset({"ansible", "community", "freeipa", "fundament", "legacy"})


def _site_rules(c: Check, base: Catalogue, layer: Catalogue, root: Path) -> None:
    """A site role never passes for product content or lands on a product role's variables
    (decision 69): its namespace and short name are its own, and no option lies in a product
    role's prefix (an undeclared internal default of that role would be overridden)."""
    product = [r for r in base.roles.values() if not r.site]
    spaces = {r.name.split(".")[0] for r in product} | RESERVED_NAMESPACES
    shorts = {r.name.rpartition(".")[2]: r.name for r in product}
    where = f"site catalogue {root}"
    for name, role in sorted(layer.roles.items()):
        namespace, short = name.split(".")[0], name.rpartition(".")[2]
        if namespace in spaces:
            c.add(f"{where}: role {name} lies in the product's namespace {namespace}; a site "
                  "role takes the site's own namespace")
        if short in shorts:
            c.add(f"{where}: role {name} has the short name of the product role {shorts[short]}")
        for option in sorted(role.params):
            for other, full in shorts.items():
                if option.startswith(f"{other}_"):
                    c.add(f"{where}: role {name} option {option} lies in the prefix of the "
                          f"product role {full}; rename the option or the role")


def load_catalogue(*dirs: Path | str) -> Catalogue:
    """The product catalogue with the site catalogue directories `dirs` merged on top.
    Raises ModelError naming every problem."""
    return extend(product_catalogue(), *dirs)

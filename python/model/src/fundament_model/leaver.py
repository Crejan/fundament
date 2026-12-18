"""What still holds a person: every holder a site has, how each is asked, and the report
`fundament person status` prints.

A holder keeps something of a person beside or behind the account: the account system, a key
file, the IdP, a certificate authority, an application with users of its own, a store slot. A
service type states its own in the catalogue (`leaver`); the holders that are no type are
listed here and nowhere else. Every holder the site has is in the list whatever the person's
profile says: a profile says what a person should get, not what they have.

A holder is asked by a task file of the identity collection (`ask`, a name of
`entities.LEAVER_ASKS`), by the store, or by nobody: then the model says why and names the
step a hand does. One row each, `{holder, host, state, detail, do}`, in one of four states:
`nothing` (asked, and it holds nothing), `held` (what), `lapses` (nobody can end it; until
when) and `not asked` (why). A holder that was to be asked and gave no answer is `not asked`,
never `nothing`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ._check import LOGIN, ref_entity
from .approvals import SETUP_CODE
from .ca import signer
from .datasets import scratch_shares_on
from .entities import LEAVER_ASKS, Person, Site
from .errors import ModelError
from .holds import holds_said
from .hosted import (
    HOSTED_LDAP,
    external_issuer,
    group_mail,
    hosted_ldap,
    legacy_address,
    primary_mail,
)
from .idp import gate_services, has_issuer, idp_clients
from .mac_backup import BLOCK, account_of, path_of
from .people import (
    active_accounts,
    backend,
    converged,
    directory_services,
    person_profile,
    realm,
    recovery_group,
    without_directory_client,
)
from .profile_table import role_list
from .query import providers
from .vpn import appliances, peer_identities

NOTHING, HELD, LAPSES, NOT_ASKED = STATES = ("nothing", "held", "lapses", "not asked")
NO_ANSWER = "no answer"
# Answered from the store's listing by the command itself, not by a task file.
STORE = "store"
CONTROLLER = "localhost"
SLOTS, INVITATION = "slots", "invitation"
# The row of memberships beyond the profile, read from the answers of the holders that list the
# person's groups (`groups` in their answer), not asked again.
GROUPS = "groups"
GROUP_ASKS = ("hosted_directory", "directory")
# The directory's own group of every user: no right hangs on it.
DIRECTORY_DEFAULT_GROUPS = ("ipausers",)
VPN_TYPES = ("ikev2", "wireguard")
HYPERVISOR_ROLE = "fundament.virt.proxmox"
OFFBOARD_PAGE = "doc/operate/offboard-person.md"
# A host without the directory client: no row of the report asks about these, and none ends them.
HAND_KEYS = "root keys placed by hand"

# What ends what a task file finds, by task file.
ENDS = {
    "account": "fundament converge --limit {host}: local_accounts locks the account and "
               "removes its key file",
    "approval_broker": "fundament person offboard {login}: blocks the person at the broker "
                       "(`page block`, on its host)",
    "key_files": "fundament converge --limit {host}: the key files are written exactly",
    "directory": "fundament person offboard {login}: disables the entry, takes it out of "
                 "its groups, clears its SSH keys",
    "directory_certificate": "fundament person offboard {login}: revokes the certificates "
                             "the directory's CA holds for them",
    "hosted_directory": "fundament person offboard {login}",
    "idp": "fundament person offboard {login}: the user cache, the local user, its "
           "passkeys, sessions and grants",
    "ca": "fundament person offboard {login}",
    "vpn": "fundament person offboard {login}: the signer's revocation list onto the "
           "responder (the appliance or the Linux host), their live tunnels ended",
    "dashboards": "fundament person offboard {login}: ends the sessions, disables the "
                  "user through its admin API",
    "scratch": "fundament converge --limit {host}: nfs_scratch removes the directory of a "
               "person who is not enabled",
}
assert set(ENDS) == LEAVER_ASKS
# The order the offboarding ends the holders in: the approval broker, whose block refuses requests
# that wait (its place is no contract); then the identity system (no new sign-in) and its CA, the
# IdP's own (passkeys, sessions) after the directory it asks, then the signer's certificates and,
# once those are revoked, the appliance's tunnels, then the applications. The account, key
# files and scratch are a converge's: nothing here ends them.
END_ORDER = ("approval_broker", "hosted_directory", "directory", "directory_certificate",
             "idp", "ca", "vpn", "dashboards")


@dataclass(frozen=True)
class Holder:
    """One holder of the site, for one person."""
    holder: str  # its name in the report
    host: str = ""  # where it is asked or lives; none: the controller, a provider, nobody
    ask: str | None = None  # the task file that asks it, or STORE; None: nobody asks
    by: str = ""  # what it is asked by: the login or a mail address
    state: str = NOT_ASKED  # what the model says where nobody asks: not asked, or lapses
    detail: str = ""  # why not, or until when
    do: str = ""  # what ends it
    inputs: Mapping[str, Any] = field(default_factory=dict)  # what the task file reads beside


def _mail(site: Site, person: Person | None, login: str) -> str | None:
    """The address the person is known by at the site's services: on a hosted directory their
    one address, None where the row is gone (the names it derives from went with it);
    elsewhere the row's `mail` or `<login>@<base domain>`."""
    if hosted_ldap(site) is not None:
        return primary_mail(site, login) if person is not None else None
    return (person.mail if person and person.mail else f"{login}@{site.info.base_domain}")


def _blob(line: str) -> str:
    """A key line's type and blob, without its comment: what a key file holds of it whatever
    it is named there."""
    return " ".join(line.split()[:2])


def person_of(site: Site, login: str) -> Person | None:
    """The person's row, or None for a login that left for good or that only a hosted
    directory knows. Anyone else is refused: a mistyped login would read as nothing held."""
    if not LOGIN.fullmatch(login):
        raise ModelError([f"{login!r}: not a login name"])
    if login in site.persons:
        return site.persons[login]
    if any(r.login == login for r in site.people.retired_uids) or backend(site) == HOSTED_LDAP:
        return None
    raise ModelError([f"{login}: neither a person of persons.yml nor a retired login of "
                      "people.yml"])


def _hosts(site: Site, login: str, person: Person | None) -> list[Holder]:
    """The account and the key files of each converged host; an appliance's root is seeded
    once and no converge rewrites it."""
    local = backend(site) == "local"
    keys = sorted({_blob(k) for k in person.keys}) if person else []
    out = []
    for name in sorted(site.hosts):
        host = site.hosts[name]
        if host.planned:
            continue  # nothing of the person is there until a converge installs the host
        if host.kind == "appliance":
            out.append(Holder("root key", name, detail="an appliance's root keys are seeded "
                              "once; no converge rewrites them",
                              do="remove the person's key from the appliance's root by hand"))
        if not converged(site, name):
            continue
        if without_directory_client(site, name):
            out.append(Holder(
                HAND_KEYS, name, detail="the host runs without the directory client: status "
                "and offboard do not reach the root keys its administrator places there, and "
                "the product keeps no list of them",
                do=f"on {name}: remove the person's key from /root/.ssh/authorized_keys, and "
                   "from wherever else it was placed by hand"))
        if host.parked:
            out.append(Holder("account and key files", name, detail="the host is parked",
                              do=f"fundament converge --limit {name} once it is back"))
            continue
        if local:
            uid = person.uid if person else next(
                r.uid for r in site.people.retired_uids if r.login == login)
            said = [line for role, line in holds_said(site).items()
                    if person is not None and role in (person.groups or ())]
            out.append(_asked("account", name, "account", login, login,
                              {"uid": uid} | ({"holds": said} if said else {})))
        if keys:
            out.append(_asked("key files", name, "key_files", login, login, {"keys": keys}))
        else:
            out.append(Holder("key files", name,
                              detail="persons.yml holds no key of the person to look for",
                              do=ENDS["key_files"].format(host=name, login=login)))
    return out


def _asked(holder: str, host: str, ask: str, by: str, login: str,
           inputs: Mapping[str, Any] | None = None) -> Holder:
    return Holder(holder, host, ask, by, do=ENDS[ask].format(host=host, login=login),
                  inputs={"login": login, **(inputs or {})})


def _entries(site: Site, directory: Mapping[str, Any]) -> dict[str, str]:
    """Where a directory's persons have their live entries, as its server reads them over
    ldapi: the realm names the socket, `users` is the base."""
    info = realm(site)
    base = ",".join(f"dc={label}" for label in info.domain.split("."))
    return {"realm": info.name, "users": f"{directory['users']},{base}"}


def _identity(site: Site, login: str, person: Person | None) -> list[Holder]:
    """What stands beside the account system: the directory's and the provider's own."""
    kind = backend(site)
    out = []
    if kind == HOSTED_LDAP and person is None:
        # The provider knows the person by an address that derives from their names, and the
        # names went with the row: no address of `<login>@<base domain>` stands in for it.
        out.append(Holder("hosted directory", detail="the person's row is gone, and with it the "
                          "names their address derives from; the model cannot name the user",
                          do="suspend the user at the provider by hand, or give the row back "
                          "(enabled: false, left) and run again"))
    elif kind == HOSTED_LDAP:
        out.append(_asked("hosted directory", "", "hosted_directory",
                          primary_mail(site, login), login))
    if kind == HOSTED_LDAP:
        out.append(Holder("cached logins", state=LAPSES, detail="a machine that is offline "
                          "keeps the login it cached until its client's cache limit"))
    if kind == "directory":
        info = realm(site)
        servers = ", ".join(info.servers)
        # One CA for the realm: asked on one server.
        service = directory_services(site)[0]
        directory = site.catalogue.service_types[site.services[service].type].directory
        out.append(_asked("directory certificate", info.servers[0], "directory_certificate",
                          login, login, {"service": service, **_entries(site, directory)}))
        if any(a.pubkeys_from_group for a in active_accounts(site).values()):
            out.append(Holder(
                "shared logins' keys", servers,
                detail="an account whose keys are its group's keeps a member's key until "
                       "ipa_group_pubkeys runs again",
                do=f"fundament converge {' '.join(f'--limit {s}' for s in info.servers)}, "
                   "once the entry is disabled"))
        life = f"its life is {info.max_life}" if info.max_life else "the directory's default"
        out.append(Holder("tickets and cached logins", state=LAPSES,
                          detail=f"a Kerberos ticket runs to its end ({life}); a machine that "
                                 "is offline keeps the login it cached, with no limit set"))
    if kind != HOSTED_LDAP and (issuer := external_issuer(site)) is not None:
        out.append(Holder(f"issuer {issuer.name}", detail="the issuer is outside the site",
                          do="suspend the person and sign them out at the issuer"))
    return out


def _types(site: Site, login: str, person: Person | None) -> list[Holder]:
    """Each service of a type with a `leaver` block, on each of its providers."""
    out = []
    mail = _mail(site, person, login)
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        stype = site.catalogue.service_types.get(svc.type)
        if stype is None or stype.leaver is None:
            continue
        for host in providers(site, svc.name):
            name = f"{svc.type} {svc.name}"
            if "do" in stype.leaver:
                out.append(Holder(name, host, detail="by hand", do=stype.leaver["do"]))
                continue
            if mail is None and stype.leaver["by"] != "login":
                out.append(Holder(name, host, detail="the person's row is gone, and with it the "
                                  "names their address derives from",
                                  do=ENDS[stype.leaver["ask"]].format(host=host, login=login)))
                continue
            inputs: dict[str, Any] = {"service": svc.name, "mail": mail or ""}
            if hosted_ldap(site) is not None:
                # A user the service made before the rename carries the address of the login.
                inputs["legacy_mail"] = legacy_address(site, login)
            if svc.endpoints and svc.endpoints[0].ports is not None:
                inputs["port"] = svc.endpoints[0].ports.first
            if stype.leaver["ask"] == "idp":
                inputs["idp_realm"] = svc.params["realm"]
            if stype.directory:
                inputs |= {"recovery_group": recovery_group(site) or "",
                           "default_groups": list(DIRECTORY_DEFAULT_GROUPS),
                           **_entries(site, stype.directory)}
                # The directory shows the role alone, never what it holds.
                if said := holds_said(site):
                    inputs["holds"] = said
            by = login if stype.leaver["by"] == "login" else str(mail)
            out.append(_asked(name, host, stype.leaver["ask"], by, login, inputs))
    return out


def _network(site: Site, login: str) -> list[Holder]:
    """VPN, mesh and the sessions an issuer's clients keep that no type declares."""
    out = []
    vpn = sorted(s.name for s in site.services.values()
                 if s.type in VPN_TYPES and providers(site, s.name))
    taking = {a["host"]: a for a in appliances(site)}
    if taking and signer(site) is None:
        out.append(Holder(
            "VPN certificate", state=LAPSES,
            detail="a certificate the controller signed (network.vpn_client_cert) is on no "
                   "record and cannot be revoked: it ends by itself, after 60 days unless "
                   "issued otherwise",
            do="until then end their tunnels at the appliance as they come; sooner only a new "
               "VPN CA, which ends everyone's (doc/operate/rotate-secret.md)"))
    for host, found in taking.items():
        if found["managed"]:
            out.append(_asked("VPN tunnels", host, "vpn", login, login,
                              {"identities": peer_identities(site, login),
                               "engine": found["engine"]}))
        else:
            out.append(Holder(
                "VPN tunnels", host, detail="the appliance keeps its own IPsec: its "
                "revocation list and its live tunnels are by hand",
                do="on the appliance: import the signer's revocation list and end the "
                   "person's tunnels"))
    for name in vpn:
        for host in providers(site, name):
            if site.services[name].type == "ikev2" and host in taking:
                continue
            out.append(Holder(
                f"VPN {name}", host, detail="the appliance's identity list and its live "
                "tunnels are by hand; a tunnel rekeys unseen",
                do="on the appliance: remove the person's identity or peer, end their tunnel"))
    for name, spec in sorted(site.info.providers.items()):
        if spec.get("type") == "mesh":
            out.append(Holder(
                f"mesh {name}", detail="the mesh inventory keeps no user",
                do="in the mesh's management: remove the person's user and devices "
                   "(fundament play network.mesh_inventory lists the peers)"))
    for name in gate_services(site):
        out.append(Holder(
            f"gate {name}", state=LAPSES,
            detail="the gate's cookie ends by itself (docs_portal_cookie_expire, 8h unless "
                   "the site set another)",
            do=f"sooner: a new service/{name}/cookie-secret, which ends everyone's "
               "(doc/operate/rotate-secret.md)"))
    if has_issuer(site):
        for client in idp_clients(site):
            if client.kind == "portal":
                out.append(Holder(f"portal {client.id}", detail="the session is the appliance's",
                                  do="end the person's portal session on the appliance"))
            elif client.kind == "relying-party":
                out.append(Holder(f"relying party {client.id}",
                                  detail="the session is the party's",
                                  do="end the person's session at the relying party"))
    for name in sorted(site.hosts):
        if site.hosts[name].reached and converged(site, name) and any(
                e.role == HYPERVISOR_ROLE for e in role_list(site, name)):
            out.append(Holder("hypervisor GUI", name, detail="its web interface has logins of "
                              "its own realm, which no role writes",
                              do="remove the person's login in the hypervisor's interface"))
    return out


def _mac_account(name: str, spec: dict, block: dict, person: Person | None,
                 login: str) -> Holder:
    """The holder of a leaver's Mac backup account at the provider, which no product step
    reaches: the bound key goes first, so that the Mac deletes nothing more."""
    key = f" (its authorized key: {person.mac_backup.key})" if (
        person and person.mac_backup and person.mac_backup.key) else ""
    account = account_of(spec, person, login)
    box = spec["kind"] == "sftp-box"
    # An sftp-box names the account itself: with the row gone, nothing derives it.
    whose = (f"the account {account}" if account else "the person's sub-account (find it in the "
             "provider's list or the history of persons.yml, the row is gone)")
    where = (f"the .ssh/authorized_keys of the directory of {whose}" if box
             else f"the authorized keys of {whose}")
    # A read-only directory keeps a copy of the key that is still about from deleting anything.
    then = "then set that directory read-only; " if box else ""
    return Holder(
        f"off-site account {name}", detail="no product step reaches the provider: the Mac's "
        f"backup account {account or 'at the provider'} and its key are closed by hand",
        do=f"at the provider{', as the main account' if box else ''}: remove the bound "
           f"key{key} from {where} first; {then}closing the account takes its repository "
           f"{path_of(block, login)} with it, which waits for the retention of the person's "
           "data (doc/operate/offboard-person.md)")


def _data(site: Site, login: str, person: Person | None) -> list[Holder]:
    """What a converge or a hand takes away, and what only a hand knows of."""
    out = []
    for name in sorted(site.hosts):
        if not site.hosts[name].reached or not converged(site, name):
            continue
        if exports := sorted(s.export for s in scratch_shares_on(site, name)):
            out.append(_asked("scratch", name, "scratch", login, login, {"exports": exports}))
    for name, spec in sorted(site.info.providers.items()):
        if spec.get("type") != "offsite-backup":
            continue
        if block := spec.get(BLOCK):
            out.append(_mac_account(name, spec, block, person, login))
        else:
            out.append(Holder(
                f"off-site account {name}", detail="no product step makes or closes a "
                "person's account at the provider",
                do="at the provider: close the person's account or remove their key, if they "
                   "had one"))
    known = sorted((a.name, a.known_by) for a in active_accounts(site).values() if a.known_by)
    if person is not None and person.groups is not None:
        known = [(a, g) for a, g in known if g in person.groups]
    if known:
        whom = "; ".join(f"{account} (group {group} knows it)" for account, group in known)
        out.append(Holder(
            "shared passwords", detail=f"no record says whether a password was changed since "
            f"the person knew it: {whom}",
            do="change each (doc/operate/rotate-secret.md), where the person was in its group"))
    out.append(Holder(SLOTS, ask=STORE, by=login,
                      do="fundament secret rm, once for each ref the store lists under "
                         f"{slot_prefix(login)}; `fundament secret check` lists them as "
                         "orphans once the person is not enabled"))
    out.append(Holder(INVITATION, ask=STORE, by=login,
                      do=f"fundament secret rm {slot_prefix(login)}{SETUP_CODE}; it ends "
                         "by its expires otherwise"))
    out.append(Holder(
        "administrator's own", detail="by hand, where the person administered the site",
        do="the store's recipients, the site's repositories, the consoles, the BMCs and the "
           "appliance's accounts"))
    return out


def holders(site: Site, login: str) -> list[Holder]:
    """Every holder the site has for the person, in the report's order: the account system,
    what stands beside it, the services, the network, then data and what a hand knows."""
    person = person_of(site, login)
    return [*_hosts(site, login, person), *_identity(site, login, person),
            *_types(site, login, person), *_network(site, login), *_data(site, login, person)]


def asks(site: Site, login: str) -> list[dict[str, Any]]:
    """What the play asks: per holder its row's name and host, the inventory host that is
    asked (`target`, the controller where the holder has none), the task file, the key and the
    task file's inputs."""
    return [{"holder": h.holder, "host": h.host, "target": h.host or CONTROLLER,
             "file": h.ask, "by": h.by, **h.inputs}
            for h in holders(site, login) if h.ask in LEAVER_ASKS]


def ends(site: Site, login: str) -> list[dict[str, Any]]:
    """What the offboarding ends, in the order it ends it: the asks of the holders a task file
    ends, each with its `rank`, the place of its task file in `END_ORDER`. A person whose row
    is enabled is refused: the next converge would undo what was ended."""
    person = person_of(site, login)
    if person is not None and person.enabled:
        again = ("" if hosted_ldap(site) is not None else
                 " (or delete the row and retire the login)")
        raise ModelError([f"{login}: enabled in persons.yml; set `enabled: false` and `left`"
                          f"{again} and commit, so the next converge cannot undo the "
                          "offboarding"])
    out = [{**a, "rank": END_ORDER.index(a["file"])} for a in asks(site, login)
           if a["file"] in END_ORDER]
    return sorted(out, key=lambda a: a["rank"])


def slot_prefix(login: str) -> str:
    return f"person/{ref_entity(login)}/"


def slots_of(login: str, refs: Iterable[str]) -> list[str]:
    """The person's slots among the store's refs; the setup code of an invitation is its own
    row."""
    prefix = slot_prefix(login)
    return sorted(r for r in refs if r.startswith(prefix) and r != f"{prefix}{SETUP_CODE}")


def slot_answers(login: str, refs: Iterable[str]) -> list[dict[str, str]]:
    """The store's two rows from its listing: the person's slots, and the setup code of an
    invitation that is still open."""
    refs = list(refs)
    code = f"{slot_prefix(login)}{SETUP_CODE}"
    slots = slots_of(login, refs)
    return [
        {"holder": SLOTS, "host": "", "state": HELD if slots else NOTHING,
         "detail": ", ".join(slots)},
        {"holder": INVITATION, "host": "", "state": HELD if code in refs else NOTHING,
         "detail": f"an open invitation ({code})" if code in refs else ""}]


def report(plan: Iterable[Holder], answers: Iterable[Any],
           unreached: Iterable[str] = ()) -> list[dict[str, str]]:
    """One row per holder. A holder nobody asks says what the model says; one that is asked
    says what it answered, and without an answer in one of the four states it is `not asked`:
    silence is never `nothing`. `unreached` names the hosts the run did not reach."""
    given: dict[tuple[str, str], Mapping[str, Any]] = {}
    for answer in answers:
        if isinstance(answer, Mapping) and answer.get("state") in STATES:
            given[str(answer.get("holder")), str(answer.get("host") or "")] = answer
    lost = set(unreached)
    rows = []
    for h in plan:
        row = {"holder": h.holder, "host": h.host, "state": h.state, "detail": h.detail,
               "do": h.do}
        if h.ask is not None:
            answer = given.pop((h.holder, h.host), None)
            if answer is None:
                where = ": the host was not reached" if (h.host or CONTROLLER) in lost else ""
                row |= {"state": NOT_ASKED, "detail": f"{NO_ANSWER}{where}"}
            else:
                row |= {"state": answer["state"], "detail": str(answer.get("detail") or "")}
                if answer["state"] == NOTHING:
                    row["do"] = ""
        rows.append(row)
    # An answer for a holder the plan lacks is shown, never dropped.
    rows += [{"holder": holder, "host": host, "state": a["state"],
              "detail": str(a.get("detail") or ""), "do": ""}
             for (holder, host), a in given.items()]
    return rows


def add_groups_row(site: Site, login: str, plan: list[Holder], answers: Iterable[Any],
                   rows: list[dict[str, str]]) -> None:
    """Put into `rows` (the report's, in the plan's order) the memberships the person holds at
    the directory beyond those their profile gives, after the last holder that lists groups.
    Read only: nothing removes one, so a role change leaves the old role's group where it was.
    Not added where no holder lists groups (a local site's groups are its persons.yml row).
    Where a holder gave no list the row is `not asked` with its cause, never `nothing`."""
    at = [i for i, h in enumerate(plan) if h.ask in GROUP_ASKS]
    if at:
        rows.insert(at[-1] + 1, _groups_row(site, login, [(plan[i], rows[i]) for i in at],
                                            answers))


def _groups_row(site: Site, login: str, asked: list[tuple[Holder, dict[str, str]]],
                answers: Iterable[Any]) -> dict[str, str]:
    given = {(str(a.get("holder")), str(a.get("host") or "")): a
             for a in answers if isinstance(a, Mapping)}
    # The provider lists addresses, the directory names: both come out as identity groups.
    names = {group_mail(site, g).lower(): g for g in site.identity.groups}
    held: set[str] = set()
    for h, row in asked:
        listed = given.get((h.holder, h.host), {}).get("groups")
        if row["state"] == NOT_ASKED or not isinstance(listed, list):
            return {"holder": GROUPS, "host": h.host, "state": NOT_ASKED, "do": "",
                    "detail": f"the memberships were not read at {h.holder}: "
                              f"{row['detail'] or NO_ANSWER}"}
        held |= {names.get(str(g).lower(), str(g)) for g in listed}
    person = person_of(site, login)
    profile = person_profile(site, login) if person is not None else None
    beyond = sorted(held - set(profile.groups if profile else ()))
    if not beyond:
        return {"holder": GROUPS, "host": "", "state": NOTHING, "do": "",
                "detail": "only the groups of the profile "
                          + (profile.profile if profile else "(the person has no row)")}
    return {"holder": GROUPS, "host": "", "state": HELD, "detail": ", ".join(beyond),
            "do": "decide for each whether it stays; nothing here removes it, and the "
                  "onboarding never does: `ipa group-remove-member` on a directory, the "
                  f"provider's console on a hosted one ({OFFBOARD_PAGE}, \"The groups row\")"}

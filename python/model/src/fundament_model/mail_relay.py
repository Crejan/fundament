"""The site's one mail relay: a `site.yml` provider of type `smtp-relay`. Every sender of the
product (the alert manager, the chat server) sends through it; without one none sends mail."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from typing import Any

from .entities import Site
from .query import providers

SMTP_RELAY = "smtp-relay"
TLS_MODES = ("starttls", "implicit", "none")
IMPLICIT_PORT = 465
# A relay's login is a mail address or a plain account name: no space, no quote, no control
# character, so it reaches a settings file and a YAML file as it stands.
_USER = re.compile(r"[A-Za-z0-9._%+@-]+")
_LABEL = r"[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(\.{_LABEL})*")


@dataclass(frozen=True)
class MailRelay:
    name: str  # the provider's name in site.yml
    host: str
    port: int
    tls: str  # starttls, implicit or none
    user: str | None  # None: the relay takes no login

    @property
    def password_ref(self) -> str | None:
        """The slot of the login's password; imported, never generated."""
        return f"site/provider/{self.name}/password" if self.user else None

    @property
    def smarthost(self) -> str:
        return f"{self.host}:{self.port}"


def mail_relay(site: Site) -> MailRelay | None:
    """The site's relay, if it states one (the load allows one)."""
    found = [(n, p) for n, p in site.info.providers.items() if p.get("type") == SMTP_RELAY]
    if not found:
        return None
    name, spec = found[0]
    return MailRelay(name, str(spec["host"]), int(spec["port"]), str(spec["tls"]),
                     spec.get("user") or None)


def alerting_mails(site: Site) -> bool:
    """Whether the alert manager the site states sends mail: a digest receiver with a person
    who has an address, or the per-person home warning (the node pack's `home_mount_regex`)
    with a person who has one. Chat receivers send none."""
    from .operations import observability_contributions

    obs = site.observability
    digest = obs.receivers.get((obs.digest or {}).get("receiver", ""))
    addressed = {p for p, person in site.persons.items() if person.enabled and person.mail}
    per_person = observability_contributions(site).rules.get("node", {}).get("home_mount_regex")
    return any(s.type == "alerting" for s in site.services.values()) and (
        bool(digest and addressed.intersection(digest.persons)) or (bool(per_person) and
                                                                    bool(addressed)))


def mail_senders(site: Site) -> list[str]:
    """The hosts that send mail and are not parked: those that provide a chat server, and
    those that provide the alerting service where it has a mail to send."""
    types = ("zulip", "alerting") if alerting_mails(site) else ("zulip",)
    return list(dict.fromkeys(h for s in site.services.values() if s.type in types
                              for h in providers(site, s.name) if not site.hosts[h].parked))


def is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def relay_problems(site: Site) -> list[str]:
    """What the load refuses about the relay rows: a second one, a field that is no value, a
    login on a connection without TLS, and the earlier `alerting.relay`."""
    problems: list[str] = []
    rows = [(n, p) for n, p in site.info.providers.items() if p.get("type") == SMTP_RELAY]
    if len(rows) > 1:
        problems.append(f"site {site.info.name}: providers {', '.join(n for n, _ in rows)} are "
                        f"all {SMTP_RELAY}; a site states one mail relay")
    alerter_sends = bool(rows) and alerting_mails(site)
    for name, spec in rows:
        where = f"site {site.info.name} provider {name}"
        host, port, tls, user = (spec.get(k) for k in ("host", "port", "tls", "user"))
        if not (isinstance(host, str) and (_HOST.fullmatch(host) or is_address(host))):
            problems.append(f"{where}: host {host!r} is a DNS name or an IP address")
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            problems.append(f"{where}: port {port!r} is an integer from 1 to 65535")
        if tls not in TLS_MODES:
            problems.append(f"{where}: tls {tls!r} is one of {', '.join(TLS_MODES)}")
        if user is not None and not (isinstance(user, str) and _USER.fullmatch(user)):
            problems.append(f"{where}: user {user!r} is a mail address or an account name")
        elif user is not None and tls == "none":
            problems.append(f"{where}: user with tls none would send the login in the clear; "
                            "state tls starttls or implicit, or no user")
        # The alert manager takes port 465 for implicit TLS and every other port for plain TCP
        # then STARTTLS: a row that says otherwise would send in the clear or never connect.
        # Only where it sends mail: the chat server takes its setting, not the port.
        if tls == "implicit" and port != IMPLICIT_PORT and alerter_sends:
            problems.append(f"{where}: tls implicit is port {IMPLICIT_PORT}; the alert manager "
                            "reaches any other port in the clear before STARTTLS")
        if tls in ("starttls", "none") and port == IMPLICIT_PORT and alerter_sends:
            problems.append(f"{where}: port {IMPLICIT_PORT} is implicit TLS for the alert "
                            f"manager; state tls implicit, or another port for {tls}")
    return problems


def foreign_relay_findings(site: Site) -> list[str]:
    """A relay with no login that is not the site's own: its host is a name, or an address
    outside every segment of the site. Only the site's own relay, reached by an address inside
    a segment, is trusted by its address; a relay elsewhere is reached with a login over TLS.
    Listed only: no site's load breaks at a repin."""
    relay = mail_relay(site)
    if relay is None or relay.user:
        return []
    if is_address(relay.host):
        address = ipaddress.ip_address(relay.host)
        nets = [net for seg in site.segments.values() for net in (seg.prefix, seg.prefix6) if net]
        if any(address.version == net.version and address in net for net in nets):
            return []
    return [f"site {site.info.name} provider {relay.name}: a relay without a login outside the "
            f"site's networks ({relay.host}); state a `user` over TLS, or an address of a "
            "segment of the site (the ADR "
            "a-site-states-its-one-mail-relay-and-every-mail-sender-of-the-product-uses-it)"]


def moved_relay_problem(relay: Any) -> str:
    """The one line for `alerting.relay` of observability.yml, which the provider row replaced."""
    host, _, port = str(relay).rpartition(":")
    row = f"{{type: {SMTP_RELAY}, host: {host or relay}, port: {port or 25}, tls: none}}"
    return (f"alerting relay {relay!r} moved: state the relay once in site.yml providers, "
            f"for example `mail-relay: {row}`, and drop it here")
